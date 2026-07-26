"""PostgreSQL adapters for authoritative, immutable Definition versions."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, Final

from manju_backend.ports.definition_model import (
    ConnectionDirectionality,
    ConnectionTypeSpec,
    CreateConnectionType,
    CreateTopicTemplate,
    CreateView,
    DefinitionCatalog,
    DefinitionCommands,
    DefinitionRef,
    DefinitionSnapshot,
    DefinitionSpec,
    DefinitionVersionSnapshot,
    DefinitionWriteOutcome,
    DefinitionWriteStatus,
    PropertyDefinition,
    PropertyKind,
    ReviseDefinition,
    StorageKind,
    TopicTemplateSpec,
    ViewField,
    ViewLayout,
    ViewSpec,
    ViewSurface,
    validate_definition_refs,
)
from manju_backend.ports.resource_registry import validate_resource_id_batch
from manju_backend.ports.types import (
    DEFINITION_RESOURCE_TYPES,
    ResourceId,
    ResourceType,
)
from manju_database.postgresql.resource_registry import _resource_snapshot
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

_TOPIC_TEMPLATE = ResourceType("topic_template")
_CONNECTION_TYPE = ResourceType("connection_type")
_VIEW = ResourceType("view")

_GET_DEFINITIONS = """
SELECT resource.resource_id,
       resource.resource_type,
       resource.name,
       resource.description,
       resource.status,
       resource.source_version
FROM manju.resources AS resource
JOIN manju.definition_versions AS definition
  ON definition.resource_id = resource.resource_id
 AND definition.version = resource.source_version
WHERE resource.resource_id = ANY(%(resource_ids)s::text[])
  AND resource.resource_type = ANY(%(definition_types)s::text[])
ORDER BY array_position(%(resource_ids)s::text[], resource.resource_id)
"""

_GET_DEFINITION_VERSIONS = """
WITH requested AS (
    SELECT resource_id, version, ordinal
    FROM unnest(
        %(resource_ids)s::text[],
        %(versions)s::bigint[]
    ) WITH ORDINALITY AS item(resource_id, version, ordinal)
)
SELECT requested.resource_id,
       requested.version,
       resource.resource_type,
       definition.spec,
       definition.content_hash
FROM requested
JOIN manju.definition_versions AS definition
  ON definition.resource_id = requested.resource_id
 AND definition.version = requested.version
JOIN manju.resources AS resource
  ON resource.resource_id = definition.resource_id
ORDER BY requested.ordinal
"""

_LOCK_RESOURCE = """
SELECT resource_id,
       resource_type,
       name,
       description,
       status,
       source_version
FROM manju.resources
WHERE resource_id = %(resource_id)s
FOR UPDATE
"""

_LOCK_CONNECTION_TYPE_NAME = """
SELECT resource_id,
       resource_type,
       name,
       description,
       status,
       source_version
FROM manju.resources
WHERE resource_type = 'connection_type'
  AND lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))) =
      lower(btrim(regexp_replace(%(name)s, '[[:space:]]+', ' ', 'g')))
FOR UPDATE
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
ON CONFLICT DO NOTHING
RETURNING resource_id,
          resource_type,
          name,
          description,
          status,
          source_version
"""

_INSERT_DEFINITION_VERSION = """
INSERT INTO manju.definition_versions (
    resource_id,
    version,
    spec,
    content_hash
)
VALUES (
    %(resource_id)s,
    %(version)s,
    %(spec_json)s::jsonb,
    %(content_hash)s
)
"""

_REVISE_RESOURCE = """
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

_DEFINITION_TYPES: Final = sorted(str(value) for value in DEFINITION_RESOURCE_TYPES)


class PostgresqlDefinitionCatalog(DefinitionCatalog):
    """Read current and historical Definition snapshots in bounded batches."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def get_definitions(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[DefinitionSnapshot, ...]:
        validate_resource_id_batch(resource_ids)
        records = await self._runtime.execute_read(
            _GET_DEFINITIONS,
            {
                "resource_ids": [str(resource_id) for resource_id in resource_ids],
                "definition_types": _DEFINITION_TYPES,
            },
        )
        return tuple(_definition_snapshot(record) for record in records)

    async def get_definition_versions(
        self,
        refs: tuple[DefinitionRef, ...],
    ) -> tuple[DefinitionVersionSnapshot, ...]:
        validate_definition_refs(refs)
        records = await self._runtime.execute_read(
            _GET_DEFINITION_VERSIONS,
            {
                "resource_ids": [str(ref.resource_id) for ref in refs],
                "versions": [ref.version for ref in refs],
            },
        )
        return tuple(_definition_version_snapshot(record) for record in records)


class PostgresqlDefinitionCommands(DefinitionCommands):
    """Create typed Definitions and append immutable revisions atomically."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def create_topic_template(
        self,
        command: CreateTopicTemplate,
    ) -> DefinitionWriteOutcome:
        if not isinstance(command, CreateTopicTemplate):
            raise ValueError("command must be a CreateTopicTemplate")
        return await self._create(command, _TOPIC_TEMPLATE)

    async def create_connection_type(
        self,
        command: CreateConnectionType,
    ) -> DefinitionWriteOutcome:
        if not isinstance(command, CreateConnectionType):
            raise ValueError("command must be a CreateConnectionType")
        return await self._create(command, _CONNECTION_TYPE)

    async def create_view(self, command: CreateView) -> DefinitionWriteOutcome:
        if not isinstance(command, CreateView):
            raise ValueError("command must be a CreateView")
        return await self._create(command, _VIEW)

    async def revise_definition(
        self,
        command: ReviseDefinition,
    ) -> DefinitionWriteOutcome:
        if not isinstance(command, ReviseDefinition):
            raise ValueError("command must be a ReviseDefinition")

        expected_resource_type = _resource_type_for_spec(command.spec)

        async def operation(
            transaction: PostgresqlTransaction,
        ) -> DefinitionWriteOutcome:
            current = await transaction.fetch_one(
                _LOCK_RESOURCE,
                {"resource_id": str(command.resource_id)},
            )
            if current is None:
                return DefinitionWriteOutcome(
                    resource_id=command.resource_id,
                    status=DefinitionWriteStatus.NOT_FOUND,
                )
            if ResourceType(str(current["resource_type"])) != expected_resource_type:
                return DefinitionWriteOutcome(
                    resource_id=command.resource_id,
                    status=DefinitionWriteStatus.TYPE_MISMATCH,
                )
            if int(current["source_version"]) != command.expected_source_version:
                return DefinitionWriteOutcome(
                    resource_id=command.resource_id,
                    status=DefinitionWriteStatus.VERSION_CONFLICT,
                    snapshot=_definition_snapshot(current),
                )

            next_version = command.expected_source_version + 1
            spec_json = _canonical_spec_json(command.spec)
            revised = await transaction.fetch_one(
                _REVISE_RESOURCE,
                {
                    "resource_id": str(command.resource_id),
                    "expected_source_version": command.expected_source_version,
                    "next_version": next_version,
                },
            )
            if revised is None:
                # The row is locked, so this can only indicate unexpected external
                # mutation or a broken transaction boundary.
                raise RuntimeError("Definition revision lost its version guard")

            await transaction.execute(
                _INSERT_DEFINITION_VERSION,
                {
                    "resource_id": str(command.resource_id),
                    "version": next_version,
                    "spec_json": spec_json,
                    "content_hash": _content_hash(spec_json),
                },
            )
            await _enqueue_projection(
                transaction,
                revised,
                reason="definition_revised",
            )
            return DefinitionWriteOutcome(
                resource_id=command.resource_id,
                status=DefinitionWriteStatus.REVISED,
                snapshot=_definition_snapshot(revised),
            )

        return await self._runtime.run_write(operation)

    async def _create(
        self,
        command: CreateTopicTemplate | CreateConnectionType | CreateView,
        resource_type: ResourceType,
    ) -> DefinitionWriteOutcome:
        spec_json = _canonical_spec_json(command.spec)

        async def operation(
            transaction: PostgresqlTransaction,
        ) -> DefinitionWriteOutcome:
            created = await transaction.fetch_one(
                _INSERT_RESOURCE,
                {
                    "resource_id": str(command.resource_id),
                    "resource_type": str(resource_type),
                    "name": command.name,
                    "description": command.description,
                    "status": str(command.status),
                },
            )
            if created is None:
                current = await transaction.fetch_one(
                    _LOCK_RESOURCE,
                    {"resource_id": str(command.resource_id)},
                )
                if current is not None:
                    snapshot = (
                        _definition_snapshot(current)
                        if ResourceType(str(current["resource_type"])) in DEFINITION_RESOURCE_TYPES
                        else None
                    )
                    return DefinitionWriteOutcome(
                        resource_id=command.resource_id,
                        status=DefinitionWriteStatus.ALREADY_EXISTS,
                        snapshot=snapshot,
                    )
                if resource_type == _CONNECTION_TYPE:
                    name_conflict = await transaction.fetch_one(
                        _LOCK_CONNECTION_TYPE_NAME,
                        {"name": command.name},
                    )
                    if name_conflict is not None:
                        return DefinitionWriteOutcome(
                            resource_id=command.resource_id,
                            status=DefinitionWriteStatus.NAME_CONFLICT,
                            existing_resource_id=ResourceId(str(name_conflict["resource_id"])),
                        )
                raise RuntimeError("Resource insert reported an unclassified conflict")

            await transaction.execute(
                _INSERT_DEFINITION_VERSION,
                {
                    "resource_id": str(command.resource_id),
                    "version": 1,
                    "spec_json": spec_json,
                    "content_hash": _content_hash(spec_json),
                },
            )
            await _enqueue_projection(
                transaction,
                created,
                reason="definition_created",
            )
            return DefinitionWriteOutcome(
                resource_id=command.resource_id,
                status=DefinitionWriteStatus.CREATED,
                snapshot=_definition_snapshot(created),
            )

        return await self._runtime.run_write(operation)


def _definition_snapshot(record: Mapping[str, Any]) -> DefinitionSnapshot:
    resource = _resource_snapshot(dict(record))
    return DefinitionSnapshot(
        resource=resource,
        current_ref=DefinitionRef(
            resource_id=resource.resource_id,
            version=resource.source_version,
        ),
    )


def _definition_version_snapshot(record: Mapping[str, Any]) -> DefinitionVersionSnapshot:
    resource_type = ResourceType(str(record["resource_type"]))
    spec = _decode_spec(resource_type, record["spec"])
    actual_hash = _content_hash(_canonical_spec_json(spec))
    if actual_hash != str(record["content_hash"]):
        raise RuntimeError("stored Definition spec does not match its content hash")
    return DefinitionVersionSnapshot(
        ref=DefinitionRef(
            resource_id=ResourceId(str(record["resource_id"])),
            version=int(record["version"]),
        ),
        resource_type=resource_type,
        spec=spec,
    )


def _resource_type_for_spec(spec: DefinitionSpec) -> ResourceType:
    if isinstance(spec, TopicTemplateSpec):
        return _TOPIC_TEMPLATE
    if isinstance(spec, ConnectionTypeSpec):
        return _CONNECTION_TYPE
    if isinstance(spec, ViewSpec):
        return _VIEW
    raise ValueError("spec must be a supported Definition spec")


def _canonical_spec_json(spec: DefinitionSpec) -> str:
    if isinstance(spec, TopicTemplateSpec):
        value: dict[str, Any] = {
            "storage_kind": str(spec.storage_kind),
            "properties": [
                {
                    "key": item.key,
                    "label": item.label,
                    "kind": str(item.kind),
                    "required": item.required,
                }
                for item in spec.properties
            ],
        }
    elif isinstance(spec, ConnectionTypeSpec):
        value = {
            "directionality": str(spec.directionality),
            "allowed_source_types": sorted(str(item) for item in spec.allowed_source_types),
            "allowed_target_types": sorted(str(item) for item in spec.allowed_target_types),
        }
    elif isinstance(spec, ViewSpec):
        value = {
            "surface": str(spec.surface),
            "layout": str(spec.layout),
            "fields": [
                {"property_key": item.property_key, "label": item.label} for item in spec.fields
            ],
        }
    else:
        raise ValueError("spec must be a supported Definition spec")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _decode_spec(resource_type: ResourceType, raw: object) -> DefinitionSpec:
    value = json.loads(raw) if isinstance(raw, str | bytes | bytearray) else raw
    if not isinstance(value, Mapping):
        raise RuntimeError("stored Definition spec must be a JSON object")

    try:
        if resource_type == _TOPIC_TEMPLATE:
            properties = value.get("properties")
            if not isinstance(properties, list) or any(
                not isinstance(item, Mapping) for item in properties
            ):
                raise ValueError("properties must contain only objects")
            return TopicTemplateSpec(
                storage_kind=StorageKind(str(value["storage_kind"])),
                properties=tuple(
                    PropertyDefinition(
                        key=str(item["key"]),
                        label=str(item["label"]),
                        kind=PropertyKind(str(item["kind"])),
                        required=item["required"],
                    )
                    for item in properties
                ),
            )
        if resource_type == _CONNECTION_TYPE:
            return ConnectionTypeSpec(
                directionality=ConnectionDirectionality(str(value["directionality"])),
                allowed_source_types=frozenset(
                    ResourceType(str(item)) for item in value["allowed_source_types"]
                ),
                allowed_target_types=frozenset(
                    ResourceType(str(item)) for item in value["allowed_target_types"]
                ),
            )
        if resource_type == _VIEW:
            fields = value.get("fields", [])
            if not isinstance(fields, list) or any(
                not isinstance(item, Mapping) for item in fields
            ):
                raise ValueError("fields must contain only objects")
            return ViewSpec(
                surface=ViewSurface(str(value["surface"])),
                layout=ViewLayout(str(value["layout"])),
                fields=tuple(
                    ViewField(
                        property_key=str(item["property_key"]),
                        label=(None if item.get("label") is None else str(item["label"])),
                    )
                    for item in fields
                ),
            )
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"stored {resource_type} spec is invalid") from error
    raise RuntimeError(f"unsupported stored Definition type: {resource_type}")


def _content_hash(spec_json: str) -> str:
    return hashlib.sha256(spec_json.encode("utf-8")).hexdigest()


async def _enqueue_projection(
    transaction: PostgresqlTransaction,
    resource: Mapping[str, Any],
    *,
    reason: str,
) -> None:
    payload = {
        "resource_type": str(resource["resource_type"]),
        "name": str(resource["name"]),
        "description": str(resource["description"]),
        "status": str(resource["status"]),
        "reason": reason,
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
