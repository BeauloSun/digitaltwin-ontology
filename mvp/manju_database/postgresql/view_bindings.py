"""PostgreSQL adapter for exact, versioned View applicability bindings."""

from __future__ import annotations

from typing import Any

from manju_backend.ports.definition_model import DefinitionRef, ViewSurface
from manju_backend.ports.types import DOMAIN_RESOURCE_TYPES, ResourceId, ResourceType
from manju_backend.ports.view_bindings import (
    RemoveViewBinding,
    SetViewBinding,
    ViewBindingCatalog,
    ViewBindingCommands,
    ViewBindingKey,
    ViewBindingQuery,
    ViewBindingSnapshot,
    ViewBindingTargetKind,
    ViewBindingWriteOutcome,
    ViewBindingWriteStatus,
)
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

_FIND_BINDINGS = """
SELECT target_resource_id,
       surface,
       target_kind,
       view_resource_id,
       view_version,
       binding_version
FROM manju.view_bindings
WHERE target_resource_id = ANY(%(target_resource_ids)s::text[])
  AND (%(surface)s::text IS NULL OR surface = %(surface)s::text)
ORDER BY array_position(%(target_resource_ids)s::text[], target_resource_id), surface
"""

_READ_TARGET = """
SELECT resource_type
FROM manju.resources
WHERE resource_id = %(resource_id)s
FOR SHARE
"""

_READ_VIEW_VERSION = """
SELECT resource.resource_type,
       version.spec
FROM manju.resources AS resource
JOIN manju.definition_versions AS version
  ON version.resource_id = resource.resource_id
 AND version.version = %(version)s
WHERE resource.resource_id = %(resource_id)s
FOR SHARE OF resource, version
"""

_READ_BINDING_FOR_UPDATE = """
SELECT target_resource_id,
       surface,
       target_kind,
       view_resource_id,
       view_version,
       binding_version
FROM manju.view_bindings
WHERE target_resource_id = %(target_resource_id)s
  AND surface = %(surface)s
FOR UPDATE
"""

_LOCK_BINDING_KEY = """
SELECT pg_advisory_xact_lock(
    hashtext(%(target_resource_id)s::text),
    hashtext(%(surface)s::text)
)
"""

_INSERT_BINDING = """
INSERT INTO manju.view_bindings(
    target_resource_id,
    surface,
    target_kind,
    view_resource_id,
    view_version,
    binding_version
)
VALUES (
    %(target_resource_id)s,
    %(surface)s,
    %(target_kind)s,
    %(view_resource_id)s,
    %(view_version)s,
    1
)
RETURNING target_resource_id,
          surface,
          target_kind,
          view_resource_id,
          view_version,
          binding_version
"""

_UPDATE_BINDING = """
UPDATE manju.view_bindings
SET target_kind = %(target_kind)s,
    view_resource_id = %(view_resource_id)s,
    view_version = %(view_version)s,
    binding_version = binding_version + 1,
    updated_at = statement_timestamp()
WHERE target_resource_id = %(target_resource_id)s
  AND surface = %(surface)s
RETURNING target_resource_id,
          surface,
          target_kind,
          view_resource_id,
          view_version,
          binding_version
"""

_DELETE_BINDING = """
DELETE FROM manju.view_bindings
WHERE target_resource_id = %(target_resource_id)s
  AND surface = %(surface)s
RETURNING target_resource_id
"""


class PostgresqlViewBindings(ViewBindingCatalog, ViewBindingCommands):
    """Persist bindings while leaving View resolution to the backend service."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def find_view_bindings(
        self,
        query: ViewBindingQuery,
    ) -> tuple[ViewBindingSnapshot, ...]:
        if not isinstance(query, ViewBindingQuery):
            raise ValueError("query must be a ViewBindingQuery")
        records = await self._runtime.execute_read(
            _FIND_BINDINGS,
            {
                "target_resource_ids": [str(value) for value in query.target_resource_ids],
                "surface": None if query.surface is None else str(query.surface),
            },
        )
        return tuple(_snapshot(record) for record in records)

    async def set_view_binding(self, command: SetViewBinding) -> ViewBindingWriteOutcome:
        if not isinstance(command, SetViewBinding):
            raise ValueError("command must be a SetViewBinding")

        async def set_binding(transaction: PostgresqlTransaction) -> ViewBindingWriteOutcome:
            # A row lock cannot protect a key that does not exist yet. Serialize
            # first creation, replacement, and removal for this logical key so
            # concurrent callers receive Port outcomes instead of UniqueViolation.
            await transaction.execute(_LOCK_BINDING_KEY, _key_parameters(command.key))
            invalid_status = await _validate_references(transaction, command)
            if invalid_status is not None:
                return ViewBindingWriteOutcome(key=command.key, status=invalid_status)

            existing = await transaction.fetch_one(
                _READ_BINDING_FOR_UPDATE,
                _key_parameters(command.key),
            )
            if existing is None:
                if command.expected_binding_version is not None:
                    return ViewBindingWriteOutcome(
                        key=command.key,
                        status=ViewBindingWriteStatus.NOT_FOUND,
                    )
                record = await transaction.fetch_one(
                    _INSERT_BINDING,
                    _set_parameters(command),
                )
                if record is None:
                    raise RuntimeError("PostgreSQL did not return the inserted View Binding")
                snapshot = _snapshot(record)
                return ViewBindingWriteOutcome(
                    key=command.key,
                    status=ViewBindingWriteStatus.SET,
                    snapshot=snapshot,
                )

            current = _snapshot(existing)
            expected = command.expected_binding_version
            if expected is None:
                if (
                    current.target_kind is command.target_kind
                    and current.view_ref == command.view_ref
                ):
                    return ViewBindingWriteOutcome(
                        key=command.key,
                        status=ViewBindingWriteStatus.SET,
                        snapshot=current,
                    )
                return ViewBindingWriteOutcome(
                    key=command.key,
                    status=ViewBindingWriteStatus.VERSION_CONFLICT,
                    snapshot=current,
                )
            if current.binding_version != expected:
                return ViewBindingWriteOutcome(
                    key=command.key,
                    status=ViewBindingWriteStatus.VERSION_CONFLICT,
                    snapshot=current,
                )

            record = await transaction.fetch_one(_UPDATE_BINDING, _set_parameters(command))
            if record is None:
                raise RuntimeError("PostgreSQL did not return the updated View Binding")
            return ViewBindingWriteOutcome(
                key=command.key,
                status=ViewBindingWriteStatus.SET,
                snapshot=_snapshot(record),
            )

        return await self._runtime.run_write(set_binding)

    async def remove_view_binding(
        self,
        command: RemoveViewBinding,
    ) -> ViewBindingWriteOutcome:
        if not isinstance(command, RemoveViewBinding):
            raise ValueError("command must be a RemoveViewBinding")

        async def remove(transaction: PostgresqlTransaction) -> ViewBindingWriteOutcome:
            await transaction.execute(_LOCK_BINDING_KEY, _key_parameters(command.key))
            existing = await transaction.fetch_one(
                _READ_BINDING_FOR_UPDATE,
                _key_parameters(command.key),
            )
            if existing is None:
                return ViewBindingWriteOutcome(
                    key=command.key,
                    status=ViewBindingWriteStatus.NOT_FOUND,
                )
            current = _snapshot(existing)
            if current.binding_version != command.expected_binding_version:
                return ViewBindingWriteOutcome(
                    key=command.key,
                    status=ViewBindingWriteStatus.VERSION_CONFLICT,
                    snapshot=current,
                )
            deleted = await transaction.fetch_one(
                _DELETE_BINDING,
                _key_parameters(command.key),
            )
            if deleted is None:
                raise RuntimeError("PostgreSQL did not delete the locked View Binding")
            return ViewBindingWriteOutcome(
                key=command.key,
                status=ViewBindingWriteStatus.REMOVED,
            )

        return await self._runtime.run_write(remove)


async def _validate_references(
    transaction: PostgresqlTransaction,
    command: SetViewBinding,
) -> ViewBindingWriteStatus | None:
    target = await transaction.fetch_one(
        _READ_TARGET,
        {"resource_id": str(command.key.target_resource_id)},
    )
    if target is None:
        return ViewBindingWriteStatus.INVALID_TARGET
    target_type = ResourceType(str(target["resource_type"]))
    if command.target_kind is ViewBindingTargetKind.DOMAIN:
        if target_type not in DOMAIN_RESOURCE_TYPES:
            return ViewBindingWriteStatus.INVALID_TARGET
    elif target_type != "topic_template":
        return ViewBindingWriteStatus.INVALID_TARGET

    view = await transaction.fetch_one(
        _READ_VIEW_VERSION,
        {
            "resource_id": str(command.view_ref.resource_id),
            "version": command.view_ref.version,
        },
    )
    if view is None or view["resource_type"] != "view":
        return ViewBindingWriteStatus.VIEW_NOT_FOUND
    spec = view["spec"]
    if not isinstance(spec, dict) or spec.get("surface") != str(command.key.surface):
        return ViewBindingWriteStatus.VIEW_NOT_FOUND
    return None


def _key_parameters(key: ViewBindingKey) -> dict[str, Any]:
    return {
        "target_resource_id": str(key.target_resource_id),
        "surface": str(key.surface),
    }


def _set_parameters(command: SetViewBinding) -> dict[str, Any]:
    return {
        **_key_parameters(command.key),
        "target_kind": str(command.target_kind),
        "view_resource_id": str(command.view_ref.resource_id),
        "view_version": command.view_ref.version,
    }


def _snapshot(record: dict[str, Any]) -> ViewBindingSnapshot:
    return ViewBindingSnapshot(
        key=ViewBindingKey(
            target_resource_id=ResourceId(str(record["target_resource_id"])),
            surface=ViewSurface(str(record["surface"])),
        ),
        target_kind=ViewBindingTargetKind(str(record["target_kind"])),
        view_ref=DefinitionRef(
            resource_id=ResourceId(str(record["view_resource_id"])),
            version=int(record["view_version"]),
        ),
        binding_version=int(record["binding_version"]),
    )
