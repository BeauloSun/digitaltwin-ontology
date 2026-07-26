"""Neo4j adapter for bounded, permission-staged Connection Graph reads."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from manju_backend.ports.connection_graph import (
    AuthorizedGraphContextRequest,
    ConnectionGraph,
    ConnectionGraphContext,
    ConnectionKey,
    Direction,
    DomainGraphContext,
    GraphContext,
    NeighborQuery,
)
from manju_backend.ports.types import DOMAIN_RESOURCE_TYPES, ResourceId, ResourceType
from manju_database.neo4j._values import (
    Neo4jProjectionDataError,
    decode_provenance_refs,
)
from manju_database.neo4j.runtime import Neo4jRuntime

_DEFAULT_MAX_FRONTIER_SIZE: Final = 500
_DEFAULT_MAX_CONNECTION_TYPE_FILTERS: Final = 500
_DEFAULT_MAX_LIMIT_PER_SEED: Final = 500
_DEFAULT_MAX_TOTAL_LIMIT: Final = 5_000
_DEFAULT_MAX_CONTEXT_DOMAINS: Final = 5_000
_DEFAULT_MAX_CONTEXT_CONNECTIONS: Final = 5_000

_OUTBOUND_NEIGHBORS = """
CYPHER 25
UNWIND $frontier_resource_ids AS frontier_resource_id
MATCH (seed:Resource:Domain {resource_id: frontier_resource_id})
CALL (seed) {
    MATCH (seed)-[connection:CONNECTION]->(neighbor:Resource:Domain)
    WHERE $connection_type_resource_ids IS NULL
       OR connection.connection_type_resource_id IN $connection_type_resource_ids
    RETURN seed.resource_id AS source_resource_id,
           connection.connection_type_resource_id AS connection_type_resource_id,
           neighbor.resource_id AS target_resource_id
    ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
    LIMIT $limit_per_seed
}
WITH DISTINCT source_resource_id, connection_type_resource_id, target_resource_id
ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
LIMIT $total_limit
RETURN source_resource_id, connection_type_resource_id, target_resource_id
"""

_INBOUND_NEIGHBORS = """
CYPHER 25
UNWIND $frontier_resource_ids AS frontier_resource_id
MATCH (seed:Resource:Domain {resource_id: frontier_resource_id})
CALL (seed) {
    MATCH (neighbor:Resource:Domain)-[connection:CONNECTION]->(seed)
    WHERE $connection_type_resource_ids IS NULL
       OR connection.connection_type_resource_id IN $connection_type_resource_ids
    RETURN neighbor.resource_id AS source_resource_id,
           connection.connection_type_resource_id AS connection_type_resource_id,
           seed.resource_id AS target_resource_id
    ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
    LIMIT $limit_per_seed
}
WITH DISTINCT source_resource_id, connection_type_resource_id, target_resource_id
ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
LIMIT $total_limit
RETURN source_resource_id, connection_type_resource_id, target_resource_id
"""

_BOTH_NEIGHBORS = """
CYPHER 25
UNWIND $frontier_resource_ids AS frontier_resource_id
MATCH (seed:Resource:Domain {resource_id: frontier_resource_id})
CALL (seed) {
    CALL (seed) {
        MATCH (seed)-[connection:CONNECTION]->(neighbor:Resource:Domain)
        WHERE $connection_type_resource_ids IS NULL
           OR connection.connection_type_resource_id IN $connection_type_resource_ids
        RETURN seed.resource_id AS source_resource_id,
               connection.connection_type_resource_id AS connection_type_resource_id,
               neighbor.resource_id AS target_resource_id
        UNION
        MATCH (neighbor:Resource:Domain)-[connection:CONNECTION]->(seed)
        WHERE $connection_type_resource_ids IS NULL
           OR connection.connection_type_resource_id IN $connection_type_resource_ids
        RETURN neighbor.resource_id AS source_resource_id,
               connection.connection_type_resource_id AS connection_type_resource_id,
               seed.resource_id AS target_resource_id
    }
    WITH DISTINCT source_resource_id, connection_type_resource_id, target_resource_id
    ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
    LIMIT $limit_per_seed
    RETURN source_resource_id, connection_type_resource_id, target_resource_id
}
WITH DISTINCT source_resource_id, connection_type_resource_id, target_resource_id
ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
LIMIT $total_limit
RETURN source_resource_id, connection_type_resource_id, target_resource_id
"""

_NEIGHBOR_QUERIES: Final = {
    Direction.OUTBOUND: _OUTBOUND_NEIGHBORS,
    Direction.INBOUND: _INBOUND_NEIGHBORS,
    Direction.BOTH: _BOTH_NEIGHBORS,
}

_READ_DOMAINS = """
CYPHER 25
UNWIND $resource_ids AS resource_id
MATCH (domain:Resource:Domain {resource_id: resource_id})
RETURN domain.resource_id AS resource_id,
       domain.resource_type AS resource_type,
       domain.source_version AS source_version,
       domain.semantic_card_version AS semantic_card_version,
       CASE
           WHEN domain.summary_source_version = domain.source_version THEN domain.summary
           ELSE null
       END AS summary,
       domain.owning_topic_resource_id AS owning_topic_resource_id,
       CASE
           WHEN domain.summary_source_version = domain.source_version
               THEN coalesce(domain.summary_provenance_refs, [])
           ELSE []
       END AS provenance_refs
ORDER BY resource_id
"""

_READ_CONNECTIONS = """
CYPHER 25
UNWIND $connection_keys AS key
MATCH (source:Resource:Domain {resource_id: key.source_resource_id})
      -[connection:CONNECTION {
          connection_type_resource_id: key.connection_type_resource_id
      }]->
      (target:Resource:Domain {resource_id: key.target_resource_id})
WHERE source.resource_id IN $authorized_resource_ids
  AND target.resource_id IN $authorized_resource_ids
RETURN key.ordinal AS ordinal,
       source.resource_id AS source_resource_id,
       connection.connection_type_resource_id AS connection_type_resource_id,
       target.resource_id AS target_resource_id,
       coalesce(connection.provenance_refs, []) AS provenance_refs
ORDER BY ordinal
"""


class Neo4jConnectionGraph(ConnectionGraph):
    """Expose only one-hop discovery and authorized context hydration.

    Callers cannot submit patterns or Cypher.  The backend must authorize the
    starting Domains before discovery and every newly found endpoint before asking
    this adapter to hydrate Summary or provenance content.  Returned provenance
    remains subject to a batched authoritative ACL check before entering AI context.
    """

    def __init__(
        self,
        runtime: Neo4jRuntime,
        *,
        max_frontier_size: int = _DEFAULT_MAX_FRONTIER_SIZE,
        max_connection_type_filters: int = _DEFAULT_MAX_CONNECTION_TYPE_FILTERS,
        max_limit_per_seed: int = _DEFAULT_MAX_LIMIT_PER_SEED,
        max_total_limit: int = _DEFAULT_MAX_TOTAL_LIMIT,
        max_context_domains: int = _DEFAULT_MAX_CONTEXT_DOMAINS,
        max_context_connections: int = _DEFAULT_MAX_CONTEXT_CONNECTIONS,
    ) -> None:
        self._runtime = runtime
        self._max_frontier_size = _require_positive_limit(max_frontier_size, "max_frontier_size")
        self._max_connection_type_filters = _require_positive_limit(
            max_connection_type_filters, "max_connection_type_filters"
        )
        self._max_limit_per_seed = _require_positive_limit(max_limit_per_seed, "max_limit_per_seed")
        self._max_total_limit = _require_positive_limit(max_total_limit, "max_total_limit")
        self._max_context_domains = _require_positive_limit(
            max_context_domains, "max_context_domains"
        )
        self._max_context_connections = _require_positive_limit(
            max_context_connections, "max_context_connections"
        )

    async def find_neighbors(self, request: NeighborQuery) -> tuple[ConnectionKey, ...]:
        self._validate_neighbor_bounds(request)
        if request.connection_type_resource_ids == frozenset():
            return ()

        records = await self._runtime.execute_read(
            _NEIGHBOR_QUERIES[request.direction],
            {
                "frontier_resource_ids": list(request.frontier_resource_ids),
                "connection_type_resource_ids": (
                    None
                    if request.connection_type_resource_ids is None
                    else sorted(request.connection_type_resource_ids)
                ),
                "limit_per_seed": request.limit_per_seed,
                "total_limit": request.total_limit,
            },
        )
        return tuple(_connection_key(record) for record in records)

    async def read_context(self, request: AuthorizedGraphContextRequest) -> GraphContext:
        self._validate_context_bounds(request)
        authorized_ids = sorted(request.authorized_domain_resource_ids)

        domain_records = await self._runtime.execute_read(
            _READ_DOMAINS,
            {"resource_ids": authorized_ids},
        )
        domains = tuple(_domain_context(record) for record in domain_records)
        projected_ids = {domain.resource_id for domain in domains}

        connections: tuple[ConnectionGraphContext, ...] = ()
        if request.connection_keys:
            connection_records = await self._runtime.execute_read(
                _READ_CONNECTIONS,
                {
                    "authorized_resource_ids": authorized_ids,
                    "connection_keys": [
                        {
                            "ordinal": ordinal,
                            "source_resource_id": str(key.source_resource_id),
                            "connection_type_resource_id": str(key.connection_type_resource_id),
                            "target_resource_id": str(key.target_resource_id),
                        }
                        for ordinal, key in enumerate(request.connection_keys)
                    ],
                },
            )
            connections = _connection_contexts(connection_records, projected_ids)

        return GraphContext(domains=domains, connections=connections)

    def _validate_neighbor_bounds(self, request: NeighborQuery) -> None:
        if len(request.frontier_resource_ids) > self._max_frontier_size:
            raise ValueError(
                f"frontier_resource_ids exceeds adapter limit {self._max_frontier_size}"
            )
        if (
            request.connection_type_resource_ids is not None
            and len(request.connection_type_resource_ids) > self._max_connection_type_filters
        ):
            raise ValueError(
                "connection_type_resource_ids exceeds adapter limit "
                f"{self._max_connection_type_filters}"
            )
        if request.limit_per_seed > self._max_limit_per_seed:
            raise ValueError(f"limit_per_seed exceeds adapter limit {self._max_limit_per_seed}")
        if request.total_limit > self._max_total_limit:
            raise ValueError(f"total_limit exceeds adapter limit {self._max_total_limit}")

    def _validate_context_bounds(self, request: AuthorizedGraphContextRequest) -> None:
        if len(request.authorized_domain_resource_ids) > self._max_context_domains:
            raise ValueError(
                f"authorized_domain_resource_ids exceeds adapter limit {self._max_context_domains}"
            )
        if len(request.connection_keys) > self._max_context_connections:
            raise ValueError(
                f"connection_keys exceeds adapter limit {self._max_context_connections}"
            )


def _connection_key(record: Mapping[str, Any]) -> ConnectionKey:
    return ConnectionKey(
        source_resource_id=ResourceId(record["source_resource_id"]),
        connection_type_resource_id=ResourceId(record["connection_type_resource_id"]),
        target_resource_id=ResourceId(record["target_resource_id"]),
    )


def _domain_context(record: Mapping[str, Any]) -> DomainGraphContext:
    resource_id = ResourceId(record["resource_id"])
    resource_type = ResourceType(record["resource_type"])
    if resource_type not in DOMAIN_RESOURCE_TYPES:
        raise Neo4jProjectionDataError(
            f"Domain {resource_id!r} has non-Domain resource_type {resource_type!r}"
        )
    return DomainGraphContext(
        resource_id=resource_id,
        resource_type=resource_type,
        source_version=record["source_version"],
        semantic_card_version=record.get("semantic_card_version"),
        summary=record.get("summary"),
        owning_topic_resource_id=(
            None
            if record.get("owning_topic_resource_id") is None
            else ResourceId(record["owning_topic_resource_id"])
        ),
        provenance_refs=decode_provenance_refs(
            record.get("provenance_refs"), owner=f"Domain {resource_id!r}"
        ),
    )


def _connection_contexts(
    records: tuple[dict[str, Any], ...],
    projected_ids: set[ResourceId],
) -> tuple[ConnectionGraphContext, ...]:
    contexts: list[ConnectionGraphContext] = []
    seen: set[ConnectionKey] = set()
    for record in records:
        key = _connection_key(record)
        if (
            key.source_resource_id not in projected_ids
            or key.target_resource_id not in projected_ids
        ):
            continue
        if key in seen:
            raise Neo4jProjectionDataError(f"duplicate physical Connection for {key!r}")
        seen.add(key)
        contexts.append(
            ConnectionGraphContext(
                key=key,
                provenance_refs=decode_provenance_refs(
                    record.get("provenance_refs"), owner=f"Connection {key!r}"
                ),
            )
        )
    return tuple(contexts)


def _require_positive_limit(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value
