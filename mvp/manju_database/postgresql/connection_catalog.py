"""Keyset reads of the committed PostgreSQL Connection inventory."""

from manju_backend.ports.connection_catalog import MAX_CONNECTION_PAGE, ConnectionCatalog
from manju_backend.ports.connection_graph import ConnectionKey
from manju_backend.ports.types import ResourceId, require_positive_int
from manju_database.postgresql.runtime import PostgresqlRuntime

_LIST_CONNECTIONS = """
SELECT source_resource_id, connection_type_resource_id, target_resource_id
FROM manju.connections
WHERE state = 'active'
  AND (source_resource_id, connection_type_resource_id, target_resource_id)
      > (%(source)s, %(type)s, %(target)s)
ORDER BY source_resource_id, connection_type_resource_id, target_resource_id
LIMIT %(limit)s
"""


class PostgresqlConnectionCatalog(ConnectionCatalog):
    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def list_connections(
        self, *, after: ConnectionKey | None, limit: int
    ) -> tuple[ConnectionKey, ...]:
        require_positive_int(limit, "limit")
        if limit > MAX_CONNECTION_PAGE + 1:  # one extra key for the next-page check
            raise ValueError("Connection fetch limit exceeded")
        # Empty strings sort before all valid resource IDs. Keeping the same row
        # comparison on the first page lets every page seek on the primary key.
        rows = await self._runtime.execute_read(
            _LIST_CONNECTIONS,
            {
                "source": after.source_resource_id if after else "",
                "type": after.connection_type_resource_id if after else "",
                "target": after.target_resource_id if after else "",
                "limit": limit,
            },
        )
        return tuple(
            ConnectionKey(
                ResourceId(row["source_resource_id"]),
                ResourceId(row["connection_type_resource_id"]),
                ResourceId(row["target_resource_id"]),
            )
            for row in rows
        )
