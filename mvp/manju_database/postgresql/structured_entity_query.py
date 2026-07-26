"""PostgreSQL adapter for bounded queries over generated SQL Topic tables."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from psycopg import sql

from manju_backend.ports.definition_model import (
    PropertyDefinition,
    PropertyKind,
    TopicTemplateSpec,
)
from manju_backend.ports.domain_model import PropertyScalar, PropertyValue
from manju_backend.ports.structured_entity_query import (
    EntityPropertyPage,
    EntityPropertyRead,
    EntityPropertySnapshot,
    PropertyFilter,
    PropertyFilterOperator,
    PropertyOrder,
    SortDirection,
    StructuredEntityQuery,
    TopicEntityQuery,
)
from manju_backend.ports.types import ResourceId
from manju_database.postgresql.domain_model import (
    _decode_physical_columns,
    _property_value_matches,
    _require_physical_table,
    _stored_topic_template,
)
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction
from manju_database.postgresql.schema import TOPIC_DATA_SCHEMA

_CURSOR_PREFIX: Final = "v2."

_GET_ENTITY_CONTEXTS = """
SELECT resource.resource_id,
       resource.source_version,
       entity.owning_topic_resource_id,
       storage.namespace,
       storage.configuration,
       definition.spec
FROM manju.resources AS resource
JOIN manju.entities AS entity
  ON entity.resource_id = resource.resource_id
JOIN manju.topics AS topic
  ON topic.resource_id = entity.owning_topic_resource_id
JOIN manju.topic_storage_bindings AS storage
  ON storage.topic_resource_id = topic.resource_id
JOIN manju.definition_versions AS definition
  ON definition.resource_id = topic.topic_template_resource_id
 AND definition.version = topic.topic_template_version
WHERE resource.resource_id = ANY(%(resource_ids)s::text[])
ORDER BY array_position(%(resource_ids)s::text[], resource.resource_id)
"""

_GET_TOPIC_CONTEXT = """
SELECT topic.resource_id AS topic_resource_id,
       storage.namespace,
       storage.configuration,
       definition.spec
FROM manju.topics AS topic
JOIN manju.topic_storage_bindings AS storage
  ON storage.topic_resource_id = topic.resource_id
JOIN manju.definition_versions AS definition
  ON definition.resource_id = topic.topic_template_resource_id
 AND definition.version = topic.topic_template_version
WHERE topic.resource_id = %(topic_resource_id)s
  AND storage.storage_kind = 'sql'
"""


@dataclass(frozen=True, slots=True)
class _EntityContext:
    resource_id: ResourceId
    source_version: int
    topic_resource_id: ResourceId
    table_name: str
    template: TopicTemplateSpec
    columns: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class _KeysetCursor:
    order_values: tuple[PropertyScalar, ...]
    resource_id: ResourceId


class PostgresqlStructuredEntityQuery(StructuredEntityQuery):
    """Translate typed Property filters into safe, bounded SQL."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def read_entities(
        self,
        request: EntityPropertyRead,
    ) -> tuple[EntityPropertySnapshot, ...]:
        if not isinstance(request, EntityPropertyRead):
            raise ValueError("request must be an EntityPropertyRead")

        async def read(
            transaction: PostgresqlTransaction,
        ) -> tuple[EntityPropertySnapshot, ...]:
            records = await transaction.fetch_all(
                _GET_ENTITY_CONTEXTS,
                {"resource_ids": [str(value) for value in request.resource_ids]},
            )
            contexts = tuple(_entity_context(record) for record in records)
            grouped: dict[tuple[ResourceId, str], list[_EntityContext]] = defaultdict(list)
            for context in contexts:
                grouped[(context.topic_resource_id, context.table_name)].append(context)

            property_rows: dict[ResourceId, Mapping[str, Any]] = {}
            selected_by_topic: dict[ResourceId, tuple[str, ...]] = {}
            for (topic_resource_id, table_name), group in grouped.items():
                first = group[0]
                selected_keys = _selected_keys(first.template, request.property_keys)
                selected_by_topic[topic_resource_id] = selected_keys
                rows = await _read_property_rows(
                    transaction,
                    table_name=table_name,
                    columns=first.columns,
                    resource_ids=tuple(item.resource_id for item in group),
                    selected_keys=selected_keys,
                )
                property_rows.update({ResourceId(str(row["resource_id"])): row for row in rows})

            result: list[EntityPropertySnapshot] = []
            for context in contexts:
                row = property_rows.get(context.resource_id)
                if row is None:
                    raise RuntimeError(
                        f"Entity {context.resource_id!r} is missing its SQL Property row"
                    )
                result.append(
                    _property_snapshot(
                        context,
                        row,
                        selected_by_topic[context.topic_resource_id],
                    )
                )
            return tuple(result)

        return await self._runtime.run_read(read)

    async def query_topic(self, request: TopicEntityQuery) -> EntityPropertyPage:
        if not isinstance(request, TopicEntityQuery):
            raise ValueError("request must be a TopicEntityQuery")

        async def query(transaction: PostgresqlTransaction) -> EntityPropertyPage:
            record = await transaction.fetch_one(
                _GET_TOPIC_CONTEXT,
                {"topic_resource_id": str(request.topic_resource_id)},
            )
            if record is None:
                return EntityPropertyPage(items=())
            template = _stored_topic_template(record["spec"])
            table_name = _require_physical_table(record["namespace"])
            columns = _decode_physical_columns(record["configuration"], template)
            selected_keys = _selected_keys(template, request.property_keys)
            definitions = {item.key: item for item in template.properties}
            _validate_filters_and_order(request, definitions)

            cursor = (
                None
                if request.cursor is None
                else _decode_cursor(request.cursor, request=request, definitions=definitions)
            )
            rows = await _query_property_rows(
                transaction,
                table_name=table_name,
                columns=columns,
                definitions=definitions,
                request=request,
                selected_keys=selected_keys,
                cursor=cursor,
            )
            has_more = len(rows) > request.limit
            page_rows = rows[: request.limit]
            items = tuple(
                EntityPropertySnapshot(
                    entity_resource_id=ResourceId(str(row["resource_id"])),
                    topic_resource_id=request.topic_resource_id,
                    source_version=int(row["source_version"]),
                    property_values=tuple(
                        PropertyValue(key=key, value=row[columns[key]]) for key in selected_keys
                    ),
                )
                for row in page_rows
            )
            return EntityPropertyPage(
                items=items,
                next_cursor=(
                    _encode_cursor(
                        page_rows[-1],
                        request=request,
                        definitions=definitions,
                        columns=columns,
                    )
                    if has_more and page_rows
                    else None
                ),
            )

        return await self._runtime.run_read(query)


def _entity_context(record: Mapping[str, Any]) -> _EntityContext:
    template = _stored_topic_template(record["spec"])
    return _EntityContext(
        resource_id=ResourceId(str(record["resource_id"])),
        source_version=int(record["source_version"]),
        topic_resource_id=ResourceId(str(record["owning_topic_resource_id"])),
        table_name=_require_physical_table(record["namespace"]),
        template=template,
        columns=_decode_physical_columns(record["configuration"], template),
    )


async def _read_property_rows(
    transaction: PostgresqlTransaction,
    *,
    table_name: str,
    columns: Mapping[str, str],
    resource_ids: tuple[ResourceId, ...],
    selected_keys: tuple[str, ...],
) -> tuple[dict[str, Any], ...]:
    selected = [sql.Identifier("resource_id")]
    selected.extend(sql.Identifier(columns[key]) for key in selected_keys)
    query = sql.SQL(
        "SELECT {} FROM {}.{} WHERE resource_id = ANY(%(resource_ids)s::text[])"
    ).format(
        sql.SQL(", ").join(selected),
        sql.Identifier(TOPIC_DATA_SCHEMA),
        sql.Identifier(table_name),
    )
    return await transaction.fetch_all(
        query,
        {"resource_ids": [str(value) for value in resource_ids]},
    )


async def _query_property_rows(
    transaction: PostgresqlTransaction,
    *,
    table_name: str,
    columns: Mapping[str, str],
    definitions: Mapping[str, PropertyDefinition],
    request: TopicEntityQuery,
    selected_keys: tuple[str, ...],
    cursor: _KeysetCursor | None,
) -> tuple[dict[str, Any], ...]:
    selected: list[sql.Composable] = [
        sql.SQL("data.{} AS resource_id").format(sql.Identifier("resource_id")),
        sql.SQL("resource.{} AS source_version").format(sql.Identifier("source_version")),
    ]
    # Order values are part of the opaque keyset cursor even when callers do not
    # request those Properties in the page payload.
    read_keys = selected_keys + tuple(
        item.property_key for item in request.order_by if item.property_key not in selected_keys
    )
    selected.extend(sql.SQL("data.{}").format(sql.Identifier(columns[key])) for key in read_keys)

    parameters: list[Any] = []
    predicates = [
        _filter_sql(item, definitions[item.property_key], columns, parameters)
        for item in request.filters
    ]
    if cursor is not None:
        predicates.append(
            _keyset_predicate_sql(
                request=request,
                columns=columns,
                cursor=cursor,
                parameters=parameters,
            )
        )

    where = sql.SQL("")
    if predicates:
        where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(predicates)

    ordering: list[sql.Composable] = [
        sql.SQL("data.{} {} NULLS LAST").format(
            sql.Identifier(columns[item.property_key]),
            sql.SQL("ASC" if item.direction is SortDirection.ASC else "DESC"),
        )
        for item in request.order_by
    ]
    ordering.append(sql.SQL("data.{} ASC").format(sql.Identifier("resource_id")))

    parameters.append(request.limit + 1)
    query = (
        sql.SQL("SELECT {} FROM {}.{} AS data ").format(
            sql.SQL(", ").join(selected),
            sql.Identifier(TOPIC_DATA_SCHEMA),
            sql.Identifier(table_name),
        )
        + sql.SQL("JOIN manju.resources AS resource ON resource.resource_id = data.resource_id")
        + where
        + sql.SQL(" ORDER BY ")
        + sql.SQL(", ").join(ordering)
        + sql.SQL(" LIMIT {}").format(sql.Placeholder())
    )
    return await transaction.fetch_all(query, parameters)


def _keyset_predicate_sql(
    *,
    request: TopicEntityQuery,
    columns: Mapping[str, str],
    cursor: _KeysetCursor,
    parameters: list[Any],
) -> sql.Composable:
    """Build a mixed-direction lexicographic seek with NULLS LAST semantics."""

    branches: list[sql.Composable] = []
    order_pairs = tuple(zip(request.order_by, cursor.order_values, strict=True))
    for index, (current_order, current_value) in enumerate(order_pairs):
        # NULL is already the last value for either direction.  Rows tied on NULL
        # can still advance through a later key (or the Resource ID tie-breaker),
        # but there is no strictly later value at this key.
        if current_value is None:
            continue
        parts = [
            _keyset_equal_sql(item, value, columns, parameters)
            for item, value in order_pairs[:index]
        ]
        column = sql.SQL("data.{}").format(sql.Identifier(columns[current_order.property_key]))
        operator = ">" if current_order.direction is SortDirection.ASC else "<"
        parameters.append(current_value)
        parts.append(
            sql.SQL("({} {} {} OR {} IS NULL)").format(
                column,
                sql.SQL(operator),
                sql.Placeholder(),
                column,
            )
        )
        branches.append(sql.SQL("(") + sql.SQL(" AND ").join(parts) + sql.SQL(")"))

    final_parts = [
        _keyset_equal_sql(item, value, columns, parameters) for item, value in order_pairs
    ]
    parameters.append(str(cursor.resource_id))
    final_parts.append(
        sql.SQL("data.{} > {}").format(
            sql.Identifier("resource_id"),
            sql.Placeholder(),
        )
    )
    branches.append(sql.SQL("(") + sql.SQL(" AND ").join(final_parts) + sql.SQL(")"))
    return sql.SQL("(") + sql.SQL(" OR ").join(branches) + sql.SQL(")")


def _keyset_equal_sql(
    item: PropertyOrder,
    value: PropertyScalar,
    columns: Mapping[str, str],
    parameters: list[Any],
) -> sql.Composable:
    column = sql.SQL("data.{}").format(sql.Identifier(columns[item.property_key]))
    if value is None:
        return column + sql.SQL(" IS NULL")
    parameters.append(value)
    return column + sql.SQL(" = ") + sql.Placeholder()


def _filter_sql(
    item: PropertyFilter,
    definition: PropertyDefinition,
    columns: Mapping[str, str],
    parameters: list[Any],
) -> sql.Composable:
    column = sql.SQL("data.{}").format(sql.Identifier(columns[item.property_key]))
    if item.operator is PropertyFilterOperator.IN:
        assert isinstance(item.value, tuple)  # guaranteed by the Port DTO
        non_null = tuple(value for value in item.value if value is not None)
        has_null = len(non_null) != len(item.value)
        expressions: list[sql.Composable] = []
        if non_null:
            placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in non_null)
            expressions.append(column + sql.SQL(" IN (") + placeholders + sql.SQL(")"))
            parameters.extend(non_null)
        if has_null:
            expressions.append(column + sql.SQL(" IS NULL"))
        return sql.SQL("(") + sql.SQL(" OR ").join(expressions) + sql.SQL(")")

    if item.value is None:
        if item.operator is PropertyFilterOperator.EQ:
            return column + sql.SQL(" IS NULL")
        if item.operator is PropertyFilterOperator.NE:
            return column + sql.SQL(" IS NOT NULL")
        raise ValueError(f"{item.operator} cannot compare a Property with null")

    operators = {
        PropertyFilterOperator.EQ: "=",
        PropertyFilterOperator.NE: "IS DISTINCT FROM",
        PropertyFilterOperator.GT: ">",
        PropertyFilterOperator.GTE: ">=",
        PropertyFilterOperator.LT: "<",
        PropertyFilterOperator.LTE: "<=",
    }
    parameters.append(item.value)
    return column + sql.SQL(f" {operators[item.operator]} ") + sql.Placeholder()


def _validate_filters_and_order(
    request: TopicEntityQuery,
    definitions: Mapping[str, PropertyDefinition],
) -> None:
    requested_keys = set(request.property_keys)
    filter_keys = {item.property_key for item in request.filters}
    order_keys = {item.property_key for item in request.order_by}
    unknown = (requested_keys | filter_keys | order_keys) - definitions.keys()
    if unknown:
        raise ValueError("query contains Properties outside the TopicTemplate")
    order_keys_in_sequence = [item.property_key for item in request.order_by]
    if len(order_keys_in_sequence) != len(set(order_keys_in_sequence)):
        raise ValueError("query must not order by the same Property more than once")
    for item in request.filters:
        values: Sequence[PropertyScalar]
        if item.operator is PropertyFilterOperator.IN:
            assert isinstance(item.value, tuple)
            values = item.value
        else:
            assert not isinstance(item.value, tuple)
            values = (item.value,)
        if any(
            value is not None and not _property_value_matches(definitions[item.property_key], value)
            for value in values
        ):
            raise ValueError("query Property value does not match the TopicTemplate")


def _selected_keys(
    template: TopicTemplateSpec,
    requested: tuple[str, ...],
) -> tuple[str, ...]:
    available = {item.key for item in template.properties}
    if requested:
        if not set(requested).issubset(available):
            raise ValueError("requested Properties are outside the TopicTemplate")
        return requested
    return tuple(item.key for item in template.properties)


def _property_snapshot(
    context: _EntityContext,
    row: Mapping[str, Any],
    selected_keys: tuple[str, ...],
) -> EntityPropertySnapshot:
    return EntityPropertySnapshot(
        entity_resource_id=context.resource_id,
        topic_resource_id=context.topic_resource_id,
        source_version=context.source_version,
        property_values=tuple(
            PropertyValue(key=key, value=row[context.columns[key]]) for key in selected_keys
        ),
    )


def _encode_cursor(
    row: Mapping[str, Any],
    *,
    request: TopicEntityQuery,
    definitions: Mapping[str, PropertyDefinition],
    columns: Mapping[str, str],
) -> str:
    payload = {
        "query": _cursor_query_hash(request, definitions),
        "order_values": [
            _encode_cursor_value(
                row[columns[item.property_key]],
                definitions[item.property_key],
            )
            for item in request.order_by
        ],
        "resource_id": str(row["resource_id"]),
    }
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    encoded = base64.urlsafe_b64encode(serialized.encode("utf-8")).decode("ascii")
    return f"{_CURSOR_PREFIX}{encoded.rstrip('=')}"


def _decode_cursor(
    cursor: str,
    *,
    request: TopicEntityQuery,
    definitions: Mapping[str, PropertyDefinition],
) -> _KeysetCursor:
    if not cursor.startswith(_CURSOR_PREFIX):
        raise ValueError("cursor is invalid")
    encoded = cursor[len(_CURSOR_PREFIX) :]
    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        decoded = base64.b64decode(
            padded.encode("ascii"),
            altchars=b"-_",
            validate=True,
        ).decode("utf-8")
        payload = json.loads(decoded)
    except (UnicodeError, ValueError, binascii.Error, json.JSONDecodeError) as error:
        raise ValueError("cursor is invalid") from error
    if not isinstance(payload, dict) or set(payload) != {
        "query",
        "order_values",
        "resource_id",
    }:
        raise ValueError("cursor is invalid")
    if payload["query"] != _cursor_query_hash(request, definitions):
        raise ValueError("cursor does not belong to this Topic query")
    raw_values = payload["order_values"]
    if not isinstance(raw_values, list) or len(raw_values) != len(request.order_by):
        raise ValueError("cursor is invalid")
    resource_id = payload["resource_id"]
    if not isinstance(resource_id, str) or not resource_id.strip():
        raise ValueError("cursor is invalid")
    try:
        order_values = tuple(
            _decode_cursor_value(value, definitions[item.property_key])
            for item, value in zip(request.order_by, raw_values, strict=True)
        )
    except (TypeError, ValueError, InvalidOperation) as error:
        raise ValueError("cursor is invalid") from error
    return _KeysetCursor(
        order_values=order_values,
        resource_id=ResourceId(resource_id),
    )


def _cursor_query_hash(
    request: TopicEntityQuery,
    definitions: Mapping[str, PropertyDefinition],
) -> str:
    relevant_keys = sorted(
        {item.property_key for item in request.filters}
        | {item.property_key for item in request.order_by}
    )
    payload = {
        "topic_resource_id": str(request.topic_resource_id),
        "filters": [
            [
                item.property_key,
                str(item.operator),
                _canonical_filter_value(item.value),
            ]
            for item in request.filters
        ],
        "order_by": [[item.property_key, str(item.direction)] for item in request.order_by],
        "property_kinds": [[key, str(definitions[key].kind)] for key in relevant_keys],
    }
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _canonical_filter_value(value: Any) -> Any:
    if isinstance(value, tuple):
        return ["tuple", [_canonical_scalar(item) for item in value]]
    return _canonical_scalar(value)


def _canonical_scalar(value: PropertyScalar) -> list[Any]:
    if value is None:
        return ["null", None]
    if isinstance(value, bool):
        return ["boolean", value]
    if isinstance(value, int):
        return ["integer", str(value)]
    if isinstance(value, float):
        return ["decimal", repr(value)]
    if isinstance(value, Decimal):
        return ["decimal", str(value)]
    if isinstance(value, datetime):
        return ["datetime", value.isoformat()]
    if isinstance(value, date):
        return ["date", value.isoformat()]
    return ["text", value]


def _encode_cursor_value(value: Any, definition: PropertyDefinition) -> Any:
    if not _property_value_matches(definition, value):
        raise RuntimeError("PostgreSQL returned an invalid cursor Property value")
    if value is None:
        return None
    if definition.kind is PropertyKind.DECIMAL:
        if not isinstance(value, int | float | Decimal) or isinstance(value, bool):
            raise RuntimeError("PostgreSQL returned an invalid cursor Property value")
        return str(value)
    if definition.kind in (PropertyKind.DATE, PropertyKind.DATETIME):
        if not isinstance(value, date):
            raise RuntimeError("PostgreSQL returned an invalid cursor Property value")
        return value.isoformat()
    return value


def _decode_cursor_value(value: Any, definition: PropertyDefinition) -> PropertyScalar:
    if value is None:
        decoded: PropertyScalar = None
    elif definition.kind is PropertyKind.TEXT:
        if not isinstance(value, str):
            raise ValueError("cursor is invalid")
        decoded = value
    elif definition.kind is PropertyKind.INTEGER:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("cursor is invalid")
        decoded = value
    elif definition.kind is PropertyKind.DECIMAL:
        if not isinstance(value, str):
            raise ValueError("cursor is invalid")
        decoded = Decimal(value)
    elif definition.kind is PropertyKind.BOOLEAN:
        if not isinstance(value, bool):
            raise ValueError("cursor is invalid")
        decoded = value
    elif definition.kind is PropertyKind.DATE:
        if not isinstance(value, str):
            raise ValueError("cursor is invalid")
        decoded = date.fromisoformat(value)
    elif definition.kind is PropertyKind.DATETIME:
        if not isinstance(value, str):
            raise ValueError("cursor is invalid")
        decoded = datetime.fromisoformat(value)
    else:  # pragma: no cover - exhaustive for the current PropertyKind enum
        raise ValueError("cursor is invalid")
    if not _property_value_matches(definition, decoded):
        raise ValueError("cursor is invalid")
    return decoded
