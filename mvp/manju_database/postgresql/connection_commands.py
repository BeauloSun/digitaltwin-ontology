"""PostgreSQL authority adapter for fixed, versioned Connection commands."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, Final

from manju_backend.ports.connection_commands import (
    ConnectionCommands,
    ConnectionRemoveOutcome,
    ConnectionRemoveStatus,
    ConnectionReplacement,
    ConnectionReplaceOutcome,
    ConnectionReplaceStatus,
    ConnectionWrite,
    ConnectionWriteOutcome,
    ConnectionWriteStatus,
)
from manju_backend.ports.connection_graph import ConnectionKey
from manju_backend.ports.types import ProvenanceRef, ResourceId
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

_DEFAULT_MAX_BATCH_SIZE: Final = 1_000
_ACTIVE: Final = "active"
_DELETED: Final = "deleted"

_LOCK_CONNECTION_KEY = """
SELECT pg_advisory_xact_lock(%(lock_id)s)
"""

_GET_CONNECTION_FOR_UPDATE = """
SELECT state,
       authority_revision,
       provenance_refs,
       created_at,
       updated_at
FROM manju.connections
WHERE source_resource_id = %(source_resource_id)s
  AND connection_type_resource_id = %(connection_type_resource_id)s
  AND target_resource_id = %(target_resource_id)s
FOR UPDATE
"""

_INSERT_CONNECTION = """
INSERT INTO manju.connections (
    source_resource_id,
    connection_type_resource_id,
    target_resource_id,
    state,
    authority_revision,
    provenance_refs
)
VALUES (
    %(source_resource_id)s,
    %(connection_type_resource_id)s,
    %(target_resource_id)s,
    'active',
    1,
    %(provenance_refs_json)s::jsonb
)
ON CONFLICT (
    source_resource_id,
    connection_type_resource_id,
    target_resource_id
) DO NOTHING
RETURNING state,
          authority_revision,
          provenance_refs,
          created_at,
          updated_at
"""

_ACTIVATE_CONNECTION = """
UPDATE manju.connections
SET state = 'active',
    authority_revision = authority_revision + 1,
    provenance_refs = %(provenance_refs_json)s::jsonb,
    updated_at = statement_timestamp()
WHERE source_resource_id = %(source_resource_id)s
  AND connection_type_resource_id = %(connection_type_resource_id)s
  AND target_resource_id = %(target_resource_id)s
  AND state = 'deleted'
RETURNING state,
          authority_revision,
          provenance_refs,
          created_at,
          updated_at
"""

_DEACTIVATE_CONNECTION = """
UPDATE manju.connections
SET state = 'deleted',
    authority_revision = authority_revision + 1,
    updated_at = statement_timestamp()
WHERE source_resource_id = %(source_resource_id)s
  AND connection_type_resource_id = %(connection_type_resource_id)s
  AND target_resource_id = %(target_resource_id)s
  AND state = 'active'
RETURNING state,
          authority_revision,
          provenance_refs,
          created_at,
          updated_at
"""

_INSERT_PROJECTION_OUTBOX = """
INSERT INTO manju.connection_projection_outbox (
    source_resource_id,
    connection_type_resource_id,
    target_resource_id,
    authority_revision
)
VALUES (
    %(source_resource_id)s,
    %(connection_type_resource_id)s,
    %(target_resource_id)s,
    %(authority_revision)s
)
"""


class PostgresqlConnectionCommands(ConnectionCommands):
    """Own Connection facts and enqueue every state transition atomically.

    A structural key is never physically deleted. Re-activation advances that
    key's ``authority_revision``, allowing a projection worker to reject stale or
    out-of-order Neo4j events. Idempotent reads of an already active/deleted state
    neither advance the revision nor enqueue duplicate work.
    """

    def __init__(
        self,
        runtime: PostgresqlRuntime,
        *,
        max_batch_size: int = _DEFAULT_MAX_BATCH_SIZE,
    ) -> None:
        self._runtime = runtime
        self._max_batch_size = _require_positive_limit(max_batch_size, "max_batch_size")

    async def ensure_connections(
        self,
        connections: tuple[ConnectionWrite, ...],
    ) -> tuple[ConnectionWriteOutcome, ...]:
        _validate_batch(connections, ConnectionWrite, self._max_batch_size, "connections")
        _validate_endpoint_identities(connections)
        if not connections:
            return ()

        async def operation(
            transaction: PostgresqlTransaction,
        ) -> tuple[ConnectionWriteOutcome, ...]:
            await _lock_keys(transaction, tuple(connection.key for connection in connections))
            outcomes: dict[ConnectionKey, ConnectionWriteOutcome] = {}
            for connection in connections:
                outcomes[connection.key] = await _ensure_one(transaction, connection)
            return tuple(outcomes[connection.key] for connection in connections)

        return await self._runtime.run_write(operation)

    async def remove_connections(
        self,
        keys: tuple[ConnectionKey, ...],
    ) -> tuple[ConnectionRemoveOutcome, ...]:
        _validate_batch(keys, ConnectionKey, self._max_batch_size, "keys")
        if not keys:
            return ()

        async def operation(
            transaction: PostgresqlTransaction,
        ) -> tuple[ConnectionRemoveOutcome, ...]:
            await _lock_keys(transaction, keys)
            outcomes: dict[ConnectionKey, ConnectionRemoveOutcome] = {}
            for key in keys:
                outcomes[key] = await _remove_one(transaction, key)
            return tuple(outcomes[key] for key in keys)

        return await self._runtime.run_write(operation)

    async def replace_connection(
        self,
        replacement: ConnectionReplacement,
    ) -> ConnectionReplaceOutcome:
        if not isinstance(replacement, ConnectionReplacement):
            raise ValueError("replacement must be a ConnectionReplacement")

        async def operation(transaction: PostgresqlTransaction) -> ConnectionReplaceOutcome:
            await _lock_keys(
                transaction,
                (replacement.current_key, replacement.replacement_key),
            )
            current = await _get_connection_for_update(transaction, replacement.current_key)
            if current is None or _stored_state(current) != _ACTIVE:
                return _replace_outcome(replacement, ConnectionReplaceStatus.NOT_FOUND)
            if replacement.current_key == replacement.replacement_key:
                return _replace_outcome(replacement, ConnectionReplaceStatus.UNCHANGED)

            inherited_provenance = _decode_stored_provenance(
                current.get("provenance_refs"),
                owner=replacement.current_key,
            )
            await _ensure_replacement_active(
                transaction,
                replacement,
                inherited_provenance,
            )

            deleted = await transaction.fetch_one(
                _DEACTIVATE_CONNECTION,
                _key_parameters(replacement.current_key),
            )
            if deleted is None:
                raise RuntimeError("locked active Connection could not be tombstoned")
            await _enqueue_projection(
                transaction,
                replacement.current_key,
                authority_revision=_stored_revision(deleted),
            )
            return _replace_outcome(replacement, ConnectionReplaceStatus.REPLACED)

        return await self._runtime.run_write(operation)


async def _ensure_one(
    transaction: PostgresqlTransaction,
    connection: ConnectionWrite,
) -> ConnectionWriteOutcome:
    provenance = _provenance_values(connection.provenance_refs)
    current = await _get_connection_for_update(transaction, connection.key)
    if current is None:
        created = await _insert_active(transaction, connection.key, provenance)
        if created is not None:
            await _enqueue_projection(
                transaction,
                connection.key,
                authority_revision=_stored_revision(created),
            )
            return ConnectionWriteOutcome(
                key=connection.key,
                status=ConnectionWriteStatus.CREATED,
            )
        # The advisory lock serializes this adapter. This fallback makes an
        # out-of-band concurrent insert safe without broadening the public API.
        current = await _get_connection_for_update(transaction, connection.key)
        if current is None:
            raise RuntimeError("Connection insert conflicted without a stored row")

    state = _stored_state(current)
    if state == _ACTIVE:
        return ConnectionWriteOutcome(
            key=connection.key,
            status=ConnectionWriteStatus.ALREADY_EXISTS,
        )
    if state != _DELETED:
        raise RuntimeError(f"stored Connection has unsupported state {state!r}")

    activated = await transaction.fetch_one(
        _ACTIVATE_CONNECTION,
        {
            **_key_parameters(connection.key),
            "provenance_refs_json": _json(provenance),
        },
    )
    if activated is None:
        raise RuntimeError("locked deleted Connection could not be reactivated")
    await _enqueue_projection(
        transaction,
        connection.key,
        authority_revision=_stored_revision(activated),
    )
    return ConnectionWriteOutcome(
        key=connection.key,
        status=ConnectionWriteStatus.CREATED,
    )


async def _remove_one(
    transaction: PostgresqlTransaction,
    key: ConnectionKey,
) -> ConnectionRemoveOutcome:
    current = await _get_connection_for_update(transaction, key)
    if current is None or _stored_state(current) != _ACTIVE:
        return ConnectionRemoveOutcome(key=key, status=ConnectionRemoveStatus.NOT_FOUND)

    deleted = await transaction.fetch_one(_DEACTIVATE_CONNECTION, _key_parameters(key))
    if deleted is None:
        raise RuntimeError("locked active Connection could not be tombstoned")
    await _enqueue_projection(
        transaction,
        key,
        authority_revision=_stored_revision(deleted),
    )
    return ConnectionRemoveOutcome(key=key, status=ConnectionRemoveStatus.REMOVED)


async def _ensure_replacement_active(
    transaction: PostgresqlTransaction,
    replacement: ConnectionReplacement,
    inherited_provenance: list[dict[str, object]],
) -> None:
    key = replacement.replacement_key
    stored = await _get_connection_for_update(transaction, key)
    changed = False
    if stored is None:
        stored = await _insert_active(transaction, key, inherited_provenance)
        if stored is None:
            stored = await _get_connection_for_update(transaction, key)
            if stored is None:
                raise RuntimeError("replacement insert conflicted without a stored row")
        else:
            changed = True

    state = _stored_state(stored)
    if state == _ACTIVE:
        # Neo4j MERGE preserves an already existing replacement's provenance.
        if not changed:
            return
    elif state == _DELETED:
        stored = await transaction.fetch_one(
            _ACTIVATE_CONNECTION,
            {
                **_key_parameters(key),
                "provenance_refs_json": _json(inherited_provenance),
            },
        )
        if stored is None:
            raise RuntimeError("locked deleted replacement Connection could not be reactivated")
        changed = True
    else:
        raise RuntimeError(f"stored replacement Connection has unsupported state {state!r}")

    await _enqueue_projection(
        transaction,
        key,
        authority_revision=_stored_revision(stored),
    )


async def _insert_active(
    transaction: PostgresqlTransaction,
    key: ConnectionKey,
    provenance: list[dict[str, object]],
) -> dict[str, Any] | None:
    return await transaction.fetch_one(
        _INSERT_CONNECTION,
        {
            **_key_parameters(key),
            "provenance_refs_json": _json(provenance),
        },
    )


async def _get_connection_for_update(
    transaction: PostgresqlTransaction,
    key: ConnectionKey,
) -> dict[str, Any] | None:
    return await transaction.fetch_one(_GET_CONNECTION_FOR_UPDATE, _key_parameters(key))


async def _enqueue_projection(
    transaction: PostgresqlTransaction,
    key: ConnectionKey,
    *,
    authority_revision: int,
) -> None:
    affected = await transaction.execute(
        _INSERT_PROJECTION_OUTBOX,
        {
            **_key_parameters(key),
            "authority_revision": authority_revision,
        },
    )
    if affected != 1:
        raise RuntimeError("Connection projection event was not enqueued")


async def _lock_keys(
    transaction: PostgresqlTransaction,
    keys: tuple[ConnectionKey, ...],
) -> None:
    for key in sorted(set(keys), key=_key_sort_value):
        await transaction.execute(
            _LOCK_CONNECTION_KEY,
            {"lock_id": _connection_lock_id(key)},
        )


def _replace_outcome(
    replacement: ConnectionReplacement,
    status: ConnectionReplaceStatus,
) -> ConnectionReplaceOutcome:
    return ConnectionReplaceOutcome(
        current_key=replacement.current_key,
        replacement_key=replacement.replacement_key,
        status=status,
    )


def _provenance_values(
    references: tuple[ProvenanceRef, ...],
) -> list[dict[str, object]]:
    values: list[dict[str, object]] = [
        {
            "resource_id": str(reference.resource_id),
            "source_version": reference.source_version,
            "locator": reference.locator,
        }
        for reference in references
    ]
    values.sort(key=_provenance_sort_value)
    return values


def _decode_stored_provenance(
    value: object,
    *,
    owner: ConnectionKey,
) -> list[dict[str, object]]:
    if isinstance(value, str | bytes | bytearray):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise RuntimeError(
                f"stored Connection {owner!r} has invalid provenance JSON"
            ) from error
    if not isinstance(value, list):
        raise RuntimeError(f"stored Connection {owner!r} provenance must be an array")

    references: list[ProvenanceRef] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise RuntimeError(f"stored Connection {owner!r} provenance item must be an object")
        resource_id = item.get("resource_id")
        source_version = item.get("source_version")
        locator = item.get("locator")
        if not isinstance(resource_id, str):
            raise RuntimeError(
                f"stored Connection {owner!r} provenance resource_id must be text"
            )
        try:
            references.append(
                ProvenanceRef(
                    resource_id=ResourceId(resource_id),
                    source_version=source_version,
                    locator=locator,
                )
            )
        except (TypeError, ValueError) as error:
            raise RuntimeError(f"stored Connection {owner!r} provenance item is invalid") from error
    if len(set(references)) != len(references):
        raise RuntimeError(f"stored Connection {owner!r} provenance contains duplicates")
    return _provenance_values(tuple(references))


def _stored_state(record: Mapping[str, Any]) -> str:
    state = str(record.get("state", ""))
    if state not in {_ACTIVE, _DELETED}:
        raise RuntimeError(f"stored Connection has unsupported state {state!r}")
    return state


def _stored_revision(record: Mapping[str, Any]) -> int:
    revision = record.get("authority_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision <= 0:
        raise RuntimeError("stored Connection has an invalid authority_revision")
    return revision


def _key_parameters(key: ConnectionKey) -> dict[str, str]:
    return {
        "source_resource_id": str(key.source_resource_id),
        "connection_type_resource_id": str(key.connection_type_resource_id),
        "target_resource_id": str(key.target_resource_id),
    }


def _key_sort_value(key: ConnectionKey) -> tuple[str, str, str]:
    return (
        str(key.source_resource_id),
        str(key.connection_type_resource_id),
        str(key.target_resource_id),
    )


def _connection_lock_id(key: ConnectionKey) -> int:
    identity = _json(_key_sort_value(key)).encode("utf-8")
    digest = hashlib.blake2b(
        identity,
        digest_size=8,
        person=b"manju-conn-v1",
    ).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def _provenance_sort_value(value: Mapping[str, object]) -> tuple[str, int, str]:
    source_version = value["source_version"]
    locator = value["locator"]
    return (
        str(value["resource_id"]),
        -1 if source_version is None else int(source_version),
        "" if locator is None else str(locator),
    )


def _json(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _validate_batch(
    values: tuple[Any, ...],
    expected_type: type[Any],
    max_batch_size: int,
    field_name: str,
) -> None:
    if not isinstance(values, tuple):
        raise ValueError(f"{field_name} must be a tuple")
    if len(values) > max_batch_size:
        raise ValueError(f"{field_name} exceeds adapter limit {max_batch_size}")
    if any(not isinstance(value, expected_type) for value in values):
        raise ValueError(f"{field_name} must contain only {expected_type.__name__} values")
    keys = [value.key if isinstance(value, ConnectionWrite) else value for value in values]
    if len(set(keys)) != len(keys):
        raise ValueError(f"{field_name} must not contain duplicate Connection keys")


def _validate_endpoint_identities(connections: tuple[ConnectionWrite, ...]) -> None:
    resource_types: dict[ResourceId, object] = {}
    for connection in connections:
        for endpoint in (connection.source, connection.target):
            previous = resource_types.setdefault(endpoint.resource_id, endpoint.resource_type)
            if previous != endpoint.resource_type:
                raise ValueError("connections contain conflicting Resource types for one endpoint")


def _require_positive_limit(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value
