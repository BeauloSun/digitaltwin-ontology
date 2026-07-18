"""PostgreSQL adapters for authoritative SQL-backed Domains."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final
from uuid import uuid4

from psycopg import sql

from manju_backend.ports.definition_model import (
    DefinitionRef,
    PropertyDefinition,
    PropertyKind,
    StorageKind,
    TopicTemplateSpec,
)
from manju_backend.ports.domain_model import (
    CreateEntity,
    CreateProject,
    CreateSqlTopic,
    DomainCatalog,
    DomainCommands,
    DomainSnapshot,
    DomainWriteOutcome,
    DomainWriteStatus,
    EntitySnapshot,
    ProjectSnapshot,
    PropertyScalar,
    PropertyValue,
    SqlStorageBinding,
    TopicSnapshot,
    UpdateEntityProperties,
)
from manju_backend.ports.resource_registry import validate_resource_id_batch
from manju_backend.ports.types import (
    DOMAIN_RESOURCE_TYPES,
    ResourceId,
    ResourceType,
)
from manju_database.postgresql.definition_model import _decode_spec
from manju_database.postgresql.resource_registry import _resource_snapshot
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction
from manju_database.postgresql.schema import CORE_SCHEMA, TOPIC_DATA_SCHEMA

_PROJECT = ResourceType("project")
_TOPIC = ResourceType("topic")
_ENTITY = ResourceType("entity")
_TOPIC_TEMPLATE = ResourceType("topic_template")

_PHYSICAL_TABLE = re.compile(r"topic_[0-9a-f]{32}\Z")
_PHYSICAL_COLUMN = re.compile(r"p_[0-9]{4}\Z")
# PostgreSQL tables have a hard limit of 1,600 columns. Generated Topic
# tables reserve one column for ``resource_id``.
_MAX_TOPIC_PROPERTIES: Final = 1599
_MIN_BIGINT: Final = -(2**63)
_MAX_BIGINT: Final = 2**63 - 1

_GET_DOMAINS = """
SELECT resource.resource_id,
       resource.resource_type,
       resource.name,
       resource.description,
       resource.status,
       resource.source_version,
       project.parent_project_resource_id,
       topic.parent_topic_resource_id,
       topic.topic_template_resource_id,
       topic.topic_template_version,
       storage.connection_role,
       entity.owning_topic_resource_id
FROM manju.resources AS resource
LEFT JOIN manju.projects AS project
  ON project.resource_id = resource.resource_id
LEFT JOIN manju.topics AS topic
  ON topic.resource_id = resource.resource_id
LEFT JOIN manju.topic_storage_bindings AS storage
  ON storage.topic_resource_id = topic.resource_id
LEFT JOIN manju.entities AS entity
  ON entity.resource_id = resource.resource_id
WHERE resource.resource_id = ANY(%(resource_ids)s::text[])
  AND resource.resource_type = ANY(%(domain_types)s::text[])
ORDER BY array_position(%(resource_ids)s::text[], resource.resource_id)
"""

_GET_DOMAIN = """
SELECT resource.resource_id,
       resource.resource_type,
       resource.name,
       resource.description,
       resource.status,
       resource.source_version,
       project.parent_project_resource_id,
       topic.parent_topic_resource_id,
       topic.topic_template_resource_id,
       topic.topic_template_version,
       storage.connection_role,
       entity.owning_topic_resource_id
FROM manju.resources AS resource
LEFT JOIN manju.projects AS project
  ON project.resource_id = resource.resource_id
LEFT JOIN manju.topics AS topic
  ON topic.resource_id = resource.resource_id
LEFT JOIN manju.topic_storage_bindings AS storage
  ON storage.topic_resource_id = topic.resource_id
LEFT JOIN manju.entities AS entity
  ON entity.resource_id = resource.resource_id
WHERE resource.resource_id = %(resource_id)s
  AND resource.resource_type = ANY(%(domain_types)s::text[])
"""

_INSERT_RESOURCE = """
INSERT INTO manju.resources (
    resource_id,
    resource_type,
    name,
    description,
    status,
    source_version
)
VALUES (
    %(resource_id)s,
    %(resource_type)s,
    %(name)s,
    %(description)s,
    %(status)s,
    1
)
ON CONFLICT (resource_id) DO NOTHING
RETURNING resource_id,
          resource_type,
          name,
          description,
          status,
          source_version
"""

_INSERT_PROJECT = """
INSERT INTO manju.projects (resource_id, parent_project_resource_id)
VALUES (%(resource_id)s, %(parent_project_resource_id)s)
"""

_INSERT_TOPIC = """
INSERT INTO manju.topics (
    resource_id,
    parent_topic_resource_id,
    topic_template_resource_id,
    topic_template_version
)
VALUES (
    %(resource_id)s,
    %(parent_topic_resource_id)s,
    %(topic_template_resource_id)s,
    %(topic_template_version)s
)
"""

_INSERT_STORAGE_BINDING = """
INSERT INTO manju.topic_storage_bindings (
    topic_resource_id,
    storage_kind,
    connection_role,
    namespace,
    configuration
)
VALUES (
    %(topic_resource_id)s,
    'sql',
    %(connection_role)s,
    %(namespace)s,
    %(configuration_json)s::jsonb
)
"""

_INSERT_ENTITY = """
INSERT INTO manju.entities (resource_id, owning_topic_resource_id)
VALUES (%(resource_id)s, %(owning_topic_resource_id)s)
"""

_GET_TEMPLATE = """
SELECT resource.resource_type,
       definition.spec
FROM manju.definition_versions AS definition
JOIN manju.resources AS resource
  ON resource.resource_id = definition.resource_id
WHERE definition.resource_id = %(resource_id)s
  AND definition.version = %(version)s
"""

_DOMAIN_EXISTS = """
SELECT 1 AS found
FROM manju.resources
WHERE resource_id = %(resource_id)s
  AND resource_type = %(resource_type)s
"""

_GET_TOPIC_CONTEXT = """
SELECT topic.resource_id AS topic_resource_id,
       topic.topic_template_resource_id,
       topic.topic_template_version,
       storage.storage_kind,
       storage.connection_role,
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
"""

_LOCK_ENTITY_CONTEXT = """
SELECT resource.resource_id,
       resource.resource_type,
       resource.name,
       resource.description,
       resource.status,
       resource.source_version,
       entity.owning_topic_resource_id,
       storage.storage_kind,
       storage.connection_role,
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
WHERE resource.resource_id = %(resource_id)s
FOR UPDATE OF resource
"""

_UPDATE_RESOURCE_VERSION = """
UPDATE manju.resources
SET source_version = %(next_version)s,
    updated_at = CURRENT_TIMESTAMP
WHERE resource_id = %(resource_id)s
  AND source_version = %(expected_source_version)s
RETURNING resource_id,
          resource_type,
          name,
          description,
          status,
          source_version
"""

_INSERT_OUTBOX = """
INSERT INTO manju.resource_projection_outbox (
    resource_id,
    source_version,
    event_type,
    payload
)
VALUES (
    %(resource_id)s,
    %(source_version)s,
    %(event_type)s,
    %(payload_json)s::jsonb
)
"""

_DOMAIN_TYPES: Final = sorted(str(value) for value in DOMAIN_RESOURCE_TYPES)
_SQL_TYPE: Final = {
    PropertyKind.TEXT: sql.SQL("text"),
    PropertyKind.INTEGER: sql.SQL("bigint"),
    PropertyKind.DECIMAL: sql.SQL("numeric"),
    PropertyKind.BOOLEAN: sql.SQL("boolean"),
    PropertyKind.DATE: sql.SQL("date"),
    PropertyKind.DATETIME: sql.SQL("timestamptz"),
}


class PostgresqlDomainCatalog(DomainCatalog):
    """Read type-specific Domain routing metadata in bounded batches."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def get_domains(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[DomainSnapshot, ...]:
        validate_resource_id_batch(resource_ids)
        records = await self._runtime.execute_read(
            _GET_DOMAINS,
            {
                "resource_ids": [str(resource_id) for resource_id in resource_ids],
                "domain_types": _DOMAIN_TYPES,
            },
        )
        return tuple(_domain_snapshot(record) for record in records)


class PostgresqlDomainCommands(DomainCommands):
    """Create Domains and SQL Property rows through fixed, typed commands."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def create_project(self, command: CreateProject) -> DomainWriteOutcome:
        if not isinstance(command, CreateProject):
            raise ValueError("command must be a CreateProject")

        async def operation(transaction: PostgresqlTransaction) -> DomainWriteOutcome:
            if command.parent_project_resource_id is not None and not await _domain_exists(
                transaction,
                command.parent_project_resource_id,
                _PROJECT,
            ):
                return DomainWriteOutcome(
                    resource_id=command.resource_id,
                    status=DomainWriteStatus.NOT_FOUND,
                )

            created = await _insert_resource(transaction, command, _PROJECT)
            if created is None:
                return await _already_exists(transaction, command.resource_id)
            await transaction.execute(
                _INSERT_PROJECT,
                {
                    "resource_id": str(command.resource_id),
                    "parent_project_resource_id": _optional_resource_id(
                        command.parent_project_resource_id
                    ),
                },
            )
            await _enqueue_projection(
                transaction,
                created,
                reason="domain_created",
                extra={
                    "parent_project_resource_id": _optional_resource_id(
                        command.parent_project_resource_id
                    )
                },
            )
            return DomainWriteOutcome(
                resource_id=command.resource_id,
                status=DomainWriteStatus.CREATED,
                snapshot=ProjectSnapshot(
                    resource=_resource_snapshot(created),
                    parent_project_resource_id=command.parent_project_resource_id,
                ),
            )

        return await self._runtime.run_write(operation)

    async def create_sql_topic(self, command: CreateSqlTopic) -> DomainWriteOutcome:
        if not isinstance(command, CreateSqlTopic):
            raise ValueError("command must be a CreateSqlTopic")
        table_name = f"topic_{uuid4().hex}"

        async def operation(transaction: PostgresqlTransaction) -> DomainWriteOutcome:
            template = await _load_topic_template(transaction, command.template_ref)
            if template is None:
                return DomainWriteOutcome(
                    resource_id=command.resource_id,
                    status=DomainWriteStatus.TEMPLATE_NOT_FOUND,
                )
            if len(template.properties) > _MAX_TOPIC_PROPERTIES:
                return DomainWriteOutcome(
                    resource_id=command.resource_id,
                    status=DomainWriteStatus.INVALID_PROPERTIES,
                )
            if command.parent_topic_resource_id is not None and not await _domain_exists(
                transaction,
                command.parent_topic_resource_id,
                _TOPIC,
            ):
                return DomainWriteOutcome(
                    resource_id=command.resource_id,
                    status=DomainWriteStatus.NOT_FOUND,
                )

            created = await _insert_resource(transaction, command, _TOPIC)
            if created is None:
                return await _already_exists(transaction, command.resource_id)

            columns = _physical_columns(template)
            configuration_json = _configuration_json(columns)
            await transaction.execute(
                _INSERT_TOPIC,
                {
                    "resource_id": str(command.resource_id),
                    "parent_topic_resource_id": _optional_resource_id(
                        command.parent_topic_resource_id
                    ),
                    "topic_template_resource_id": str(command.template_ref.resource_id),
                    "topic_template_version": command.template_ref.version,
                },
            )
            await transaction.execute(
                _INSERT_STORAGE_BINDING,
                {
                    "topic_resource_id": str(command.resource_id),
                    "connection_role": command.storage_role,
                    "namespace": table_name,
                    "configuration_json": configuration_json,
                },
            )
            await transaction.execute(_create_topic_table_query(table_name, columns))
            await _enqueue_projection(
                transaction,
                created,
                reason="domain_created",
                extra={
                    "topic_template_resource_id": str(command.template_ref.resource_id),
                    "topic_template_version": command.template_ref.version,
                },
            )
            return DomainWriteOutcome(
                resource_id=command.resource_id,
                status=DomainWriteStatus.CREATED,
                snapshot=TopicSnapshot(
                    resource=_resource_snapshot(created),
                    template_ref=command.template_ref,
                    storage=SqlStorageBinding(command.storage_role),
                    parent_topic_resource_id=command.parent_topic_resource_id,
                ),
            )

        return await self._runtime.run_write(operation)

    async def create_entity(self, command: CreateEntity) -> DomainWriteOutcome:
        if not isinstance(command, CreateEntity):
            raise ValueError("command must be a CreateEntity")

        async def operation(transaction: PostgresqlTransaction) -> DomainWriteOutcome:
            context = await transaction.fetch_one(
                _GET_TOPIC_CONTEXT,
                {"topic_resource_id": str(command.topic_resource_id)},
            )
            if context is None or str(context["storage_kind"]) != str(StorageKind.SQL):
                return DomainWriteOutcome(
                    resource_id=command.resource_id,
                    status=DomainWriteStatus.NOT_FOUND,
                )
            template = _stored_topic_template(context["spec"])
            values = _validate_entity_values(template, command.property_values, creating=True)
            if values is None:
                return DomainWriteOutcome(
                    resource_id=command.resource_id,
                    status=DomainWriteStatus.INVALID_PROPERTIES,
                )

            created = await _insert_resource(transaction, command, _ENTITY)
            if created is None:
                return await _already_exists(transaction, command.resource_id)
            await transaction.execute(
                _INSERT_ENTITY,
                {
                    "resource_id": str(command.resource_id),
                    "owning_topic_resource_id": str(command.topic_resource_id),
                },
            )
            columns = _decode_physical_columns(context["configuration"], template)
            await _insert_entity_row(
                transaction,
                table_name=_require_physical_table(context["namespace"]),
                resource_id=command.resource_id,
                columns=columns,
                values=values,
            )
            await _enqueue_projection(
                transaction,
                created,
                reason="domain_created",
                extra={"owning_topic_resource_id": str(command.topic_resource_id)},
            )
            return DomainWriteOutcome(
                resource_id=command.resource_id,
                status=DomainWriteStatus.CREATED,
                snapshot=EntitySnapshot(
                    resource=_resource_snapshot(created),
                    owning_topic_resource_id=command.topic_resource_id,
                ),
            )

        return await self._runtime.run_write(operation)

    async def update_entity_properties(
        self,
        command: UpdateEntityProperties,
    ) -> DomainWriteOutcome:
        if not isinstance(command, UpdateEntityProperties):
            raise ValueError("command must be an UpdateEntityProperties")

        async def operation(transaction: PostgresqlTransaction) -> DomainWriteOutcome:
            current = await transaction.fetch_one(
                _LOCK_ENTITY_CONTEXT,
                {"resource_id": str(command.entity_resource_id)},
            )
            if current is None:
                return DomainWriteOutcome(
                    resource_id=command.entity_resource_id,
                    status=DomainWriteStatus.NOT_FOUND,
                )
            current_snapshot = EntitySnapshot(
                resource=_resource_snapshot(current),
                owning_topic_resource_id=ResourceId(str(current["owning_topic_resource_id"])),
            )
            if int(current["source_version"]) != command.expected_source_version:
                return DomainWriteOutcome(
                    resource_id=command.entity_resource_id,
                    status=DomainWriteStatus.VERSION_CONFLICT,
                    snapshot=current_snapshot,
                )

            template = _stored_topic_template(current["spec"])
            set_values = _validate_entity_values(template, command.set_values, creating=False)
            definitions = {item.key: item for item in template.properties}
            if (
                set_values is None
                or any(key not in definitions for key in command.unset_property_keys)
                or any(definitions[key].required for key in command.unset_property_keys)
            ):
                return DomainWriteOutcome(
                    resource_id=command.entity_resource_id,
                    status=DomainWriteStatus.INVALID_PROPERTIES,
                    snapshot=current_snapshot,
                )

            columns = _decode_physical_columns(current["configuration"], template)
            changes: dict[str, PropertyScalar] = dict(set_values)
            changes.update(dict.fromkeys(command.unset_property_keys))
            await _update_entity_row(
                transaction,
                table_name=_require_physical_table(current["namespace"]),
                resource_id=command.entity_resource_id,
                columns=columns,
                changes=changes,
            )

            next_version = command.expected_source_version + 1
            updated = await transaction.fetch_one(
                _UPDATE_RESOURCE_VERSION,
                {
                    "resource_id": str(command.entity_resource_id),
                    "expected_source_version": command.expected_source_version,
                    "next_version": next_version,
                },
            )
            if updated is None:
                raise RuntimeError("Entity update lost its version guard")
            await _enqueue_projection(
                transaction,
                updated,
                reason="domain_updated",
                extra={"owning_topic_resource_id": str(current["owning_topic_resource_id"])},
            )
            return DomainWriteOutcome(
                resource_id=command.entity_resource_id,
                status=DomainWriteStatus.UPDATED,
                snapshot=EntitySnapshot(
                    resource=_resource_snapshot(updated),
                    owning_topic_resource_id=ResourceId(str(current["owning_topic_resource_id"])),
                ),
            )

        return await self._runtime.run_write(operation)


def _domain_snapshot(record: Mapping[str, Any]) -> DomainSnapshot:
    resource = _resource_snapshot(dict(record))
    if resource.resource_type == _PROJECT:
        parent = record.get("parent_project_resource_id")
        return ProjectSnapshot(
            resource=resource,
            parent_project_resource_id=(None if parent is None else ResourceId(str(parent))),
        )
    if resource.resource_type == _TOPIC:
        template_resource_id = record.get("topic_template_resource_id")
        template_version = record.get("topic_template_version")
        connection_role = record.get("connection_role")
        if template_resource_id is None or template_version is None or connection_role is None:
            raise RuntimeError("stored Topic is missing its template or storage binding")
        parent = record.get("parent_topic_resource_id")
        return TopicSnapshot(
            resource=resource,
            template_ref=DefinitionRef(
                resource_id=ResourceId(str(template_resource_id)),
                version=int(template_version),
            ),
            storage=SqlStorageBinding(str(connection_role)),
            parent_topic_resource_id=(None if parent is None else ResourceId(str(parent))),
        )
    if resource.resource_type == _ENTITY:
        owning_topic = record.get("owning_topic_resource_id")
        if owning_topic is None:
            raise RuntimeError("stored Entity is missing its owning Topic")
        return EntitySnapshot(
            resource=resource,
            owning_topic_resource_id=ResourceId(str(owning_topic)),
        )
    raise RuntimeError(f"unsupported stored Domain type: {resource.resource_type}")


async def _insert_resource(
    transaction: PostgresqlTransaction,
    command: CreateProject | CreateSqlTopic | CreateEntity,
    resource_type: ResourceType,
) -> dict[str, Any] | None:
    return await transaction.fetch_one(
        _INSERT_RESOURCE,
        {
            "resource_id": str(command.resource_id),
            "resource_type": str(resource_type),
            "name": command.name,
            "description": command.description,
            "status": str(command.status),
        },
    )


async def _already_exists(
    transaction: PostgresqlTransaction,
    resource_id: ResourceId,
) -> DomainWriteOutcome:
    current = await transaction.fetch_one(
        _GET_DOMAIN,
        {"resource_id": str(resource_id), "domain_types": _DOMAIN_TYPES},
    )
    return DomainWriteOutcome(
        resource_id=resource_id,
        status=DomainWriteStatus.ALREADY_EXISTS,
        snapshot=None if current is None else _domain_snapshot(current),
    )


async def _domain_exists(
    transaction: PostgresqlTransaction,
    resource_id: ResourceId,
    resource_type: ResourceType,
) -> bool:
    return (
        await transaction.fetch_one(
            _DOMAIN_EXISTS,
            {"resource_id": str(resource_id), "resource_type": str(resource_type)},
        )
        is not None
    )


async def _load_topic_template(
    transaction: PostgresqlTransaction,
    ref: DefinitionRef,
) -> TopicTemplateSpec | None:
    record = await transaction.fetch_one(
        _GET_TEMPLATE,
        {"resource_id": str(ref.resource_id), "version": ref.version},
    )
    if record is None or ResourceType(str(record["resource_type"])) != _TOPIC_TEMPLATE:
        return None
    return _stored_topic_template(record["spec"])


def _stored_topic_template(raw: object) -> TopicTemplateSpec:
    spec = _decode_spec(_TOPIC_TEMPLATE, raw)
    if not isinstance(spec, TopicTemplateSpec) or spec.storage_kind is not StorageKind.SQL:
        raise RuntimeError("stored TopicTemplate is not an SQL template")
    return spec


def _physical_columns(
    template: TopicTemplateSpec,
) -> tuple[tuple[PropertyDefinition, str], ...]:
    return tuple(
        (definition, f"p_{index:04d}")
        for index, definition in enumerate(template.properties, start=1)
    )


def _configuration_json(
    columns: tuple[tuple[PropertyDefinition, str], ...],
) -> str:
    return json.dumps(
        {
            "property_columns": [
                {
                    "property_key": definition.key,
                    "column_name": column_name,
                    "kind": str(definition.kind),
                    "required": definition.required,
                }
                for definition, column_name in columns
            ]
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _create_topic_table_query(
    table_name: str,
    columns: tuple[tuple[PropertyDefinition, str], ...],
) -> sql.Composed:
    _require_physical_table(table_name)
    definitions: list[sql.Composable] = [
        sql.SQL("{} text PRIMARY KEY REFERENCES {}.{} ({}) ON DELETE CASCADE").format(
            sql.Identifier("resource_id"),
            sql.Identifier(CORE_SCHEMA),
            sql.Identifier("resources"),
            sql.Identifier("resource_id"),
        )
    ]
    for definition, column_name in columns:
        _require_physical_column(column_name)
        column = sql.SQL("{} {}").format(
            sql.Identifier(column_name),
            _SQL_TYPE[definition.kind],
        )
        if definition.required:
            column += sql.SQL(" NOT NULL")
        definitions.append(column)
    return sql.SQL("CREATE TABLE {}.{} ({})").format(
        sql.Identifier(TOPIC_DATA_SCHEMA),
        sql.Identifier(table_name),
        sql.SQL(", ").join(definitions),
    )


def _decode_physical_columns(
    raw: object,
    template: TopicTemplateSpec,
) -> dict[str, str]:
    configuration = json.loads(raw) if isinstance(raw, str | bytes | bytearray) else raw
    if not isinstance(configuration, Mapping):
        raise RuntimeError("Topic storage configuration must be a JSON object")
    items = configuration.get("property_columns")
    if not isinstance(items, list) or any(not isinstance(item, Mapping) for item in items):
        raise RuntimeError("Topic storage Property mapping is invalid")

    result: dict[str, str] = {}
    for item in items:
        property_key = str(item["property_key"])
        column_name = _require_physical_column(item["column_name"])
        if property_key in result:
            raise RuntimeError("Topic storage Property mapping contains duplicates")
        result[property_key] = column_name
    if set(result) != {definition.key for definition in template.properties}:
        raise RuntimeError("Topic storage Property mapping does not match its template")
    return result


def _validate_entity_values(
    template: TopicTemplateSpec,
    supplied: tuple[PropertyValue, ...],
    *,
    creating: bool,
) -> dict[str, PropertyScalar] | None:
    definitions = {definition.key: definition for definition in template.properties}
    values = {item.key: item.value for item in supplied}
    if not set(values).issubset(definitions):
        return None
    if creating and any(
        definition.required and (definition.key not in values or values[definition.key] is None)
        for definition in template.properties
    ):
        return None
    if any(not _property_value_matches(definitions[key], value) for key, value in values.items()):
        return None
    return values


def _property_value_matches(
    definition: PropertyDefinition,
    value: PropertyScalar,
) -> bool:
    if value is None:
        return not definition.required
    if definition.kind is PropertyKind.TEXT:
        return isinstance(value, str)
    if definition.kind is PropertyKind.INTEGER:
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
            and _MIN_BIGINT <= value <= _MAX_BIGINT
        )
    if definition.kind is PropertyKind.DECIMAL:
        return isinstance(value, int | float | Decimal) and not isinstance(value, bool)
    if definition.kind is PropertyKind.BOOLEAN:
        return isinstance(value, bool)
    if definition.kind is PropertyKind.DATE:
        return isinstance(value, date) and not isinstance(value, datetime)
    if definition.kind is PropertyKind.DATETIME:
        return (
            isinstance(value, datetime)
            and value.tzinfo is not None
            and value.utcoffset() is not None
        )
    return False


async def _insert_entity_row(
    transaction: PostgresqlTransaction,
    *,
    table_name: str,
    resource_id: ResourceId,
    columns: Mapping[str, str],
    values: Mapping[str, PropertyScalar],
) -> None:
    ordered_keys = [key for key in columns if key in values]
    identifiers = [sql.Identifier("resource_id")]
    identifiers.extend(sql.Identifier(columns[key]) for key in ordered_keys)
    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in identifiers)
    query = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({})").format(
        sql.Identifier(TOPIC_DATA_SCHEMA),
        sql.Identifier(table_name),
        sql.SQL(", ").join(identifiers),
        placeholders,
    )
    parameters: list[PropertyScalar | str] = [str(resource_id)]
    parameters.extend(values[key] for key in ordered_keys)
    if await transaction.execute(query, parameters) != 1:
        raise RuntimeError("Entity Property row was not created")


async def _update_entity_row(
    transaction: PostgresqlTransaction,
    *,
    table_name: str,
    resource_id: ResourceId,
    columns: Mapping[str, str],
    changes: Mapping[str, PropertyScalar],
) -> None:
    assignments = [
        sql.SQL("{} = {}").format(
            sql.Identifier(columns[key]),
            sql.Placeholder(),
        )
        for key in changes
    ]
    query = sql.SQL("UPDATE {}.{} SET {} WHERE {} = {}").format(
        sql.Identifier(TOPIC_DATA_SCHEMA),
        sql.Identifier(table_name),
        sql.SQL(", ").join(assignments),
        sql.Identifier("resource_id"),
        sql.Placeholder(),
    )
    parameters: list[PropertyScalar | str] = list(changes.values())
    parameters.append(str(resource_id))
    if await transaction.execute(query, parameters) != 1:
        raise RuntimeError("Entity Property row is missing")


def _require_physical_table(value: object) -> str:
    table_name = str(value)
    if _PHYSICAL_TABLE.fullmatch(table_name) is None:
        raise RuntimeError("Topic storage contains an invalid physical table name")
    return table_name


def _require_physical_column(value: object) -> str:
    column_name = str(value)
    if _PHYSICAL_COLUMN.fullmatch(column_name) is None:
        raise RuntimeError("Topic storage contains an invalid physical column name")
    return column_name


def _optional_resource_id(value: ResourceId | None) -> str | None:
    return None if value is None else str(value)


async def _enqueue_projection(
    transaction: PostgresqlTransaction,
    resource: Mapping[str, Any],
    *,
    reason: str,
    extra: Mapping[str, Any],
) -> None:
    payload = {
        "resource_type": str(resource["resource_type"]),
        "name": str(resource["name"]),
        "description": str(resource["description"]),
        "status": str(resource["status"]),
        "reason": reason,
        **extra,
    }
    await transaction.execute(
        _INSERT_OUTBOX,
        {
            "resource_id": str(resource["resource_id"]),
            "source_version": int(resource["source_version"]),
            "event_type": "upsert",
            "payload_json": json.dumps(
                payload,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ),
        },
    )
