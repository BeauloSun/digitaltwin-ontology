"""Revision-fenced Neo4j projection of PostgreSQL-authoritative Connections."""

from __future__ import annotations

from typing import Any, Final

from manju_backend.ports.connection_projection import (
    ConnectionProjectionChange,
    ConnectionProjectionWriter,
)
from manju_database.neo4j._values import encode_provenance_refs
from manju_database.neo4j.runtime import Neo4jRuntime

_DEFAULT_MAX_BATCH_SIZE: Final = 500
_APPLIED: Final = "applied"
_STALE_REJECTED: Final = "stale_rejected"
_ENDPOINT_TYPE_CONFLICT: Final = "endpoint_type_conflict"
_REVISION_CONFLICT: Final = "revision_conflict"

# ``CONNECTION_PROJECTION_STATE`` is an internal, rebuildable tombstone/fence,
# not a business Connection. It survives deletion of the native ``CONNECTION``
# Relationship so a worker whose lease expired cannot resurrect an older state.
#
# Incrementing the source serial acquires its write lock before the fence revision
# is read. Every writer for one structural key shares that source and therefore
# observes a serial order. The fence and native Relationship change in the same
# Neo4j transaction.
_PROJECT_CONNECTIONS = """
CYPHER 25
UNWIND $changes AS input
WITH input
ORDER BY input.source_resource_id,
         input.connection_type_resource_id,
         input.target_resource_id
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
SET source._connection_projection_serial =
    coalesce(source._connection_projection_serial, 0) + 1
MERGE (source)-[fence:CONNECTION_PROJECTION_STATE {
    connection_type_resource_id: input.connection_type_resource_id
}]->(target)
WITH input, source, target, fence, source_compatible, target_compatible,
     CASE
       WHEN NOT source_compatible OR NOT target_compatible
         THEN 'endpoint_type_conflict'
       WHEN coalesce(fence.authority_revision, 0) > input.authority_revision
         THEN 'stale_rejected'
       WHEN fence.authority_revision = input.authority_revision
            AND fence.state IS NOT NULL
            AND fence.state <> input.state
         THEN 'revision_conflict'
       ELSE 'applied'
     END AS outcome
CALL (source, target, input) {
    OPTIONAL MATCH (source)-[connection:CONNECTION {
        connection_type_resource_id: input.connection_type_resource_id
    }]->(target)
    RETURN collect(connection) AS matching_connections
}
WITH input, source, target, fence, outcome, matching_connections
FOREACH (connection IN CASE
    WHEN outcome = 'applied' AND input.state = 'deleted'
    THEN matching_connections
    ELSE []
END |
    DELETE connection
)
FOREACH (connection IN CASE
    WHEN outcome = 'applied'
         AND input.state = 'active'
         AND size(matching_connections) > 0
    THEN [head(matching_connections)]
    ELSE []
END |
    SET connection.provenance_refs = input.provenance_refs,
        connection.authority_revision = input.authority_revision
)
FOREACH (duplicate IN CASE
    WHEN outcome = 'applied'
         AND input.state = 'active'
         AND size(matching_connections) > 1
    THEN tail(matching_connections)
    ELSE []
END |
    DELETE duplicate
)
FOREACH (_ IN CASE
    WHEN outcome = 'applied'
         AND input.state = 'active'
         AND size(matching_connections) = 0
    THEN [1]
    ELSE []
END |
    CREATE (source)-[connection:CONNECTION {
        connection_type_resource_id: input.connection_type_resource_id,
        provenance_refs: input.provenance_refs,
        authority_revision: input.authority_revision
    }]->(target)
)
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
    SET fence.authority_revision = input.authority_revision,
        fence.state = input.state
)
RETURN input.ordinal AS ordinal,
       input.source_resource_id AS source_resource_id,
       input.connection_type_resource_id AS connection_type_resource_id,
       input.target_resource_id AS target_resource_id,
       input.authority_revision AS authority_revision,
       outcome AS status
ORDER BY ordinal
"""


class Neo4jConnectionProjectionWriter(ConnectionProjectionWriter):
    """Apply current Connection authority with a durable revision fence."""

    def __init__(
        self,
        runtime: Neo4jRuntime,
        *,
        max_batch_size: int = _DEFAULT_MAX_BATCH_SIZE,
    ) -> None:
        self._runtime = runtime
        self._max_batch_size = _positive_limit(max_batch_size)

    async def project_connections(
        self,
        changes: tuple[ConnectionProjectionChange, ...],
    ) -> None:
        _validate_changes(changes, max_batch_size=self._max_batch_size)
        if not changes:
            return

        records = await self._runtime.execute_write(
            _PROJECT_CONNECTIONS,
            {
                "changes": [
                    {
                        "ordinal": ordinal,
                        "source_resource_id": str(
                            change.current.key.source_resource_id
                        ),
                        "connection_type_resource_id": str(
                            change.current.key.connection_type_resource_id
                        ),
                        "target_resource_id": str(
                            change.current.key.target_resource_id
                        ),
                        "source_resource_type": str(
                            change.current.source.resource_type
                        ),
                        "source_version": change.current.source.source_version,
                        "target_resource_type": str(
                            change.current.target.resource_type
                        ),
                        "target_version": change.current.target.source_version,
                        "authority_revision": change.authority_revision,
                        "state": str(change.state),
                        "provenance_refs": encode_provenance_refs(
                            change.current.provenance_refs
                        ),
                    }
                    for ordinal, change in enumerate(changes)
                ]
            },
        )
        _verify_outcomes(records, changes)


def _verify_outcomes(
    records: tuple[dict[str, Any], ...],
    changes: tuple[ConnectionProjectionChange, ...],
) -> None:
    if len(records) != len(changes):
        raise RuntimeError(
            "Neo4j did not return exactly one Connection projection outcome per input"
        )

    for ordinal, (record, change) in enumerate(zip(records, changes, strict=True)):
        expected_key = change.current.key
        if (
            record.get("ordinal") != ordinal
            or record.get("source_resource_id") != str(expected_key.source_resource_id)
            or record.get("connection_type_resource_id")
            != str(expected_key.connection_type_resource_id)
            or record.get("target_resource_id") != str(expected_key.target_resource_id)
            or record.get("authority_revision") != change.authority_revision
        ):
            raise RuntimeError("Neo4j returned a mismatched Connection projection outcome")

        status = record.get("status")
        if status == _ENDPOINT_TYPE_CONFLICT:
            raise RuntimeError(
                "Neo4j Resource identity conflicts with the authoritative Domain type"
            )
        if status == _REVISION_CONFLICT:
            raise RuntimeError(
                "Neo4j Connection projection has conflicting state for one authority revision"
            )
        if status not in {_APPLIED, _STALE_REJECTED}:
            raise RuntimeError(
                f"Neo4j returned unsupported Connection projection status {status!r}"
            )


def _validate_changes(
    changes: tuple[ConnectionProjectionChange, ...],
    *,
    max_batch_size: int,
) -> None:
    if not isinstance(changes, tuple):
        raise ValueError("changes must be a tuple")
    if len(changes) > max_batch_size:
        raise ValueError(f"changes exceeds adapter limit {max_batch_size}")
    if any(not isinstance(change, ConnectionProjectionChange) for change in changes):
        raise ValueError("changes must contain only ConnectionProjectionChange values")
    keys = tuple(change.current.key for change in changes)
    if len(set(keys)) != len(keys):
        raise ValueError("changes must not contain duplicate Connection keys")


def _positive_limit(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("max_batch_size must be a positive integer")
    return value
