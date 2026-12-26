"""Bounded, read-only access to the active structural Connection keys."""

from typing import Protocol

from .connection_graph import ConnectionKey

MAX_CONNECTION_PAGE = 2_000


class ConnectionCatalog(Protocol):
    async def list_connections(
        self, *, after: ConnectionKey | None, limit: int
    ) -> tuple[ConnectionKey, ...]:
        """Return at most limit keys strictly after the given source/type/target key."""
        ...
