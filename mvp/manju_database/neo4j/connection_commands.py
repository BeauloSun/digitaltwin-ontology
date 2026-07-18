"""Neo4j adapter for fixed, idempotent Connection write commands."""

from __future__ import annotations

from typing import Any, Final
from uuid import uuid4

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
from manju_backend.ports.types import ResourceId
from manju_database.neo4j._values import encode_provenance_refs
from manju_database.neo4j.runtime import Neo4jRuntime

_DEFAULT_MAX_BATCH_SIZE: Final = 1_000

_ENSURE_CONNECTIONS = """
CYPHER 25
UNWIND $connections AS input
// Domain identity is materialized independently from its optional Search Card.
// PostgreSQL has already validated these endpoint identities before this command.
MERGE (source:Resource {resource_id: input.source_resource_id})
ON CREATE SET source.resource_type = input.source_resource_type,
              source.source_version = input.source_version
MERGE (target:Resource {resource_id: input.target_resource_id})
ON CREATE SET target.resource_type = input.target_resource_type,
              target.source_version = input.target_version
WITH input, source, target,
     source.resource_type IS NULL
         OR source.resource_type = input.source_resource_type AS source_compatible,
     target.resource_type IS NULL
         OR target.resource_type = input.target_resource_type AS target_compatible
FOREACH (_ IN CASE WHEN source_compatible THEN [1] ELSE [] END |
    SET source:Domain
    SET source.resource_type = coalesce(source.resource_type, input.source_resource_type),
        source.source_version = CASE
            WHEN source.source_version IS NULL
              OR source.source_version < input.source_version
            THEN input.source_version
            ELSE source.source_version
        END
)
FOREACH (_ IN CASE WHEN target_compatible THEN [1] ELSE [] END |
    SET target:Domain
    SET target.resource_type = coalesce(target.resource_type, input.target_resource_type),
        target.source_version = CASE
            WHEN target.source_version IS NULL
              OR target.source_version < input.target_version
            THEN input.target_version
            ELSE target.source_version
        END
)
// A dependent write locks the source before MERGE. Since every structural key
// has exactly one source, concurrent calls through this adapter cannot both miss
// the same relationship and create duplicate physical Connections.
FOREACH (_ IN CASE
    WHEN source_compatible AND target_compatible THEN [1]
    ELSE []
END |
    SET source._connection_write_serial =
        coalesce(source._connection_write_serial, 0) + 1
)
WITH input, source, target, source_compatible, target_compatible
FOREACH (_ IN CASE
    WHEN source_compatible AND target_compatible THEN [1]
    ELSE []
END |
    MERGE (source)-[connection:CONNECTION {
        connection_type_resource_id: input.connection_type_resource_id
    }]->(target)
    ON CREATE SET
        connection.provenance_refs = input.provenance_refs,
        connection._manju_ensure_token = input.operation_token
)
OPTIONAL MATCH (source)-[connection:CONNECTION {
        connection_type_resource_id: input.connection_type_resource_id
    }]->(target)
WITH input, source_compatible, target_compatible,
     collect(connection) AS matching_connections
WITH input, source_compatible, target_compatible, matching_connections,
     CASE
         WHEN NOT source_compatible OR NOT target_compatible
             THEN 'endpoint_type_conflict'
         WHEN any(connection IN matching_connections
                  WHERE connection._manju_ensure_token = input.operation_token) THEN 'created'
         ELSE 'already_exists'
     END AS status
FOREACH (connection IN matching_connections |
    REMOVE connection._manju_ensure_token
)
RETURN input.ordinal AS ordinal,
       input.source_resource_id AS source_resource_id,
       input.connection_type_resource_id AS connection_type_resource_id,
       input.target_resource_id AS target_resource_id,
       status
ORDER BY ordinal
"""

_REMOVE_CONNECTIONS = """
CYPHER 25
// DELETE participates in the same deterministic endpoint lock protocol as
// replacement. It also shares the source-node write lock used by ensure/MERGE.
CALL () {
    UNWIND $connection_keys AS input
    UNWIND [input.source_resource_id, input.target_resource_id] AS resource_id
    WITH DISTINCT resource_id
    MATCH (endpoint:Resource:Domain {resource_id: resource_id})
    WITH endpoint
    ORDER BY endpoint.resource_id
    SET endpoint._connection_write_serial =
        coalesce(endpoint._connection_write_serial, 0) + 1
    RETURN count(endpoint) AS locked_endpoint_count
}
WITH $connection_keys AS connection_keys
UNWIND connection_keys AS input
CALL (input) {
    OPTIONAL MATCH (source:Resource:Domain {
        resource_id: input.source_resource_id
    })-[connection:CONNECTION {
        connection_type_resource_id: input.connection_type_resource_id
    }]->(target:Resource:Domain {
        resource_id: input.target_resource_id
    })
    RETURN collect(connection) AS matching_connections
}
WITH input, matching_connections, size(matching_connections) > 0 AS removed
FOREACH (connection IN matching_connections |
    DELETE connection
)
RETURN input.ordinal AS ordinal,
       input.source_resource_id AS source_resource_id,
       input.connection_type_resource_id AS connection_type_resource_id,
       input.target_resource_id AS target_resource_id,
       CASE WHEN removed THEN 'removed' ELSE 'not_found' END AS status
ORDER BY ordinal
"""

_REPLACE_CONNECTION = """
CYPHER 25
WITH $current AS current,
     $replacement AS replacement
WITH current,
     replacement,
     current.source_resource_id = replacement.source_resource_id
         AND current.connection_type_resource_id = replacement.connection_type_resource_id
         AND current.target_resource_id = replacement.target_resource_id AS same_key
MERGE (replacement_source:Resource {
    resource_id: replacement.source_resource_id
})
ON CREATE SET replacement_source.resource_type = replacement.source_resource_type,
              replacement_source.source_version = replacement.source_version
MERGE (replacement_target:Resource {
    resource_id: replacement.target_resource_id
})
ON CREATE SET replacement_target.resource_type = replacement.target_resource_type,
              replacement_target.source_version = replacement.target_version
WITH current, replacement, same_key, replacement_source, replacement_target,
     replacement_source.resource_type IS NULL
         OR replacement_source.resource_type = replacement.source_resource_type
         AS source_compatible,
     replacement_target.resource_type IS NULL
         OR replacement_target.resource_type = replacement.target_resource_type
         AS target_compatible
FOREACH (_ IN CASE WHEN source_compatible THEN [1] ELSE [] END |
    SET replacement_source:Domain
    SET replacement_source.resource_type = coalesce(
            replacement_source.resource_type,
            replacement.source_resource_type
        ),
        replacement_source.source_version = CASE
            WHEN replacement_source.source_version IS NULL
              OR replacement_source.source_version < replacement.source_version
            THEN replacement.source_version
            ELSE replacement_source.source_version
        END
)
FOREACH (_ IN CASE WHEN target_compatible THEN [1] ELSE [] END |
    SET replacement_target:Domain
    SET replacement_target.resource_type = coalesce(
            replacement_target.resource_type,
            replacement.target_resource_type
        ),
        replacement_target.source_version = CASE
            WHEN replacement_target.source_version IS NULL
              OR replacement_target.source_version < replacement.target_version
            THEN replacement.target_version
            ELSE replacement_target.source_version
        END
)
// Every replace that can touch the same structural keys locks the same endpoint
// nodes in the same order. The current relationship is read only after these
// locks are held, so concurrent swaps observe a serializable current state.
CALL (current, replacement) {
    UNWIND [
        current.source_resource_id,
        current.target_resource_id,
        replacement.source_resource_id,
        replacement.target_resource_id
    ] AS resource_id
    WITH DISTINCT resource_id
    MATCH (endpoint:Resource:Domain {resource_id: resource_id})
    WITH endpoint
    ORDER BY endpoint.resource_id
    SET endpoint._connection_write_serial =
        coalesce(endpoint._connection_write_serial, 0) + 1
    RETURN count(endpoint) AS locked_endpoint_count
}
WITH current, replacement, same_key, replacement_source, replacement_target,
     source_compatible, target_compatible
CALL (current) {
    OPTIONAL MATCH (source:Resource:Domain {
        resource_id: current.source_resource_id
    })-[connection:CONNECTION {
        connection_type_resource_id: current.connection_type_resource_id
    }]->(target:Resource:Domain {
        resource_id: current.target_resource_id
    })
    RETURN collect(connection) AS current_connections
}
WITH current, replacement, same_key, current_connections,
     size(current_connections) > 0 AS current_found,
     replacement_source,
     replacement_target,
     source_compatible,
     target_compatible
// The old relationship is left intact until its replacement exists, and every
// clause runs in this one transaction.
FOREACH (_ IN CASE
    WHEN current_found AND source_compatible AND target_compatible AND NOT same_key
    THEN [1]
    ELSE []
END |
    MERGE (replacement_source)-[replacement_connection:CONNECTION {
        connection_type_resource_id: replacement.connection_type_resource_id
    }]->(replacement_target)
    ON CREATE SET replacement_connection.provenance_refs =
        coalesce(head(current_connections).provenance_refs, [])
)
WITH current, replacement, same_key, current_connections, current_found,
     source_compatible, target_compatible
// This clause intentionally follows MERGE. A failed replacement therefore rolls
// back without exposing a delete-then-create data-loss window.
FOREACH (connection IN CASE
    WHEN current_found AND source_compatible AND target_compatible AND NOT same_key
    THEN current_connections
    ELSE []
END |
    DELETE connection
)
RETURN current.source_resource_id AS current_source_resource_id,
       current.connection_type_resource_id AS current_connection_type_resource_id,
       current.target_resource_id AS current_target_resource_id,
       replacement.source_resource_id AS replacement_source_resource_id,
       replacement.connection_type_resource_id AS replacement_connection_type_resource_id,
       replacement.target_resource_id AS replacement_target_resource_id,
       CASE
           WHEN NOT source_compatible OR NOT target_compatible
               THEN 'endpoint_type_conflict'
           WHEN NOT current_found THEN 'not_found'
           WHEN same_key THEN 'unchanged'
           ELSE 'replaced'
       END AS status
"""


class Neo4jConnectionCommands(ConnectionCommands):
    """Persist validated Domain Connections without exposing general graph CRUD.

    The fixed ``CONNECTION`` relationship stores only its ConnectionType Resource
    reference and provenance references.  Endpoints plus that type reference are the
    structural identity; there is deliberately no Connection ID or business value.
    Re-ensuring an existing structural key preserves its original provenance.  A
    future provenance replacement capability must be explicit and version-guarded;
    it must not be hidden inside an idempotent ensure operation.
    """

    def __init__(
        self,
        runtime: Neo4jRuntime,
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

        records = await self._runtime.execute_write(
            _ENSURE_CONNECTIONS,
            {
                "connections": [
                    {
                        "ordinal": ordinal,
                        "source_resource_id": str(connection.key.source_resource_id),
                        "connection_type_resource_id": str(
                            connection.key.connection_type_resource_id
                        ),
                        "target_resource_id": str(connection.key.target_resource_id),
                        "source_resource_type": str(connection.source.resource_type),
                        "source_version": connection.source.source_version,
                        "target_resource_type": str(connection.target.resource_type),
                        "target_version": connection.target.source_version,
                        "provenance_refs": encode_provenance_refs(connection.provenance_refs),
                        # This marker exists only during the transaction.  It lets a
                        # single MERGE distinguish CREATED from ALREADY_EXISTS without
                        # adding a persistent Connection ID or timestamp.
                        "operation_token": str(uuid4()),
                    }
                    for ordinal, connection in enumerate(connections)
                ]
            },
        )
        _raise_endpoint_identity_conflict(records)
        outcomes = tuple(
            ConnectionWriteOutcome(
                key=_connection_key(record),
                status=ConnectionWriteStatus(record["status"]),
            )
            for record in records
        )
        _require_complete_outcomes(outcomes, connections)
        return outcomes

    async def remove_connections(
        self,
        keys: tuple[ConnectionKey, ...],
    ) -> tuple[ConnectionRemoveOutcome, ...]:
        _validate_batch(keys, ConnectionKey, self._max_batch_size, "keys")
        if not keys:
            return ()

        records = await self._runtime.execute_write(
            _REMOVE_CONNECTIONS,
            {
                "connection_keys": [
                    {
                        "ordinal": ordinal,
                        "source_resource_id": str(key.source_resource_id),
                        "connection_type_resource_id": str(key.connection_type_resource_id),
                        "target_resource_id": str(key.target_resource_id),
                    }
                    for ordinal, key in enumerate(keys)
                ]
            },
        )
        outcomes = tuple(
            ConnectionRemoveOutcome(
                key=_connection_key(record),
                status=ConnectionRemoveStatus(record["status"]),
            )
            for record in records
        )
        _require_complete_outcomes(outcomes, keys)
        return outcomes

    async def replace_connection(
        self,
        replacement: ConnectionReplacement,
    ) -> ConnectionReplaceOutcome:
        if not isinstance(replacement, ConnectionReplacement):
            raise ValueError("replacement must be a ConnectionReplacement")

        records = await self._runtime.execute_write(
            _REPLACE_CONNECTION,
            {
                "current": _connection_key_parameters(replacement.current_key),
                "replacement": {
                    **_connection_key_parameters(replacement.replacement_key),
                    "source_resource_type": str(
                        replacement.replacement_source.resource_type
                    ),
                    "source_version": replacement.replacement_source.source_version,
                    "target_resource_type": str(
                        replacement.replacement_target.resource_type
                    ),
                    "target_version": replacement.replacement_target.source_version,
                },
            },
        )
        if len(records) != 1:
            raise RuntimeError("Neo4j did not return one Connection replacement outcome")
        _raise_endpoint_identity_conflict(records)
        record = records[0]
        outcome = ConnectionReplaceOutcome(
            current_key=_prefixed_connection_key(record, "current"),
            replacement_key=_prefixed_connection_key(record, "replacement"),
            status=ConnectionReplaceStatus(record["status"]),
        )
        if outcome.current_key != replacement.current_key or (
            outcome.replacement_key != replacement.replacement_key
        ):
            raise RuntimeError("Neo4j returned a mismatched Connection replacement outcome")
        return outcome


def _connection_key(record: dict[str, Any]) -> ConnectionKey:
    return ConnectionKey(
        source_resource_id=ResourceId(record["source_resource_id"]),
        connection_type_resource_id=ResourceId(record["connection_type_resource_id"]),
        target_resource_id=ResourceId(record["target_resource_id"]),
    )


def _prefixed_connection_key(record: dict[str, Any], prefix: str) -> ConnectionKey:
    return ConnectionKey(
        source_resource_id=ResourceId(record[f"{prefix}_source_resource_id"]),
        connection_type_resource_id=ResourceId(
            record[f"{prefix}_connection_type_resource_id"]
        ),
        target_resource_id=ResourceId(record[f"{prefix}_target_resource_id"]),
    )


def _connection_key_parameters(key: ConnectionKey) -> dict[str, str]:
    return {
        "source_resource_id": str(key.source_resource_id),
        "connection_type_resource_id": str(key.connection_type_resource_id),
        "target_resource_id": str(key.target_resource_id),
    }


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


def _require_positive_limit(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value


def _require_complete_outcomes(
    outcomes: tuple[ConnectionWriteOutcome | ConnectionRemoveOutcome, ...],
    inputs: tuple[ConnectionWrite | ConnectionKey, ...],
) -> None:
    expected_keys = tuple(
        item.key if isinstance(item, ConnectionWrite) else item for item in inputs
    )
    actual_keys = tuple(outcome.key for outcome in outcomes)
    if actual_keys != expected_keys:
        raise RuntimeError("Neo4j did not return exactly one ordered outcome per Connection")


def _validate_endpoint_identities(connections: tuple[ConnectionWrite, ...]) -> None:
    resource_types: dict[ResourceId, object] = {}
    for connection in connections:
        for endpoint in (connection.source, connection.target):
            previous = resource_types.setdefault(endpoint.resource_id, endpoint.resource_type)
            if previous != endpoint.resource_type:
                raise ValueError(
                    "connections contain conflicting Resource types for one endpoint"
                )


def _raise_endpoint_identity_conflict(records: tuple[dict[str, Any], ...]) -> None:
    if any(record.get("status") == "endpoint_type_conflict" for record in records):
        raise RuntimeError(
            "Neo4j Resource identity conflicts with the authoritative Domain type"
        )
