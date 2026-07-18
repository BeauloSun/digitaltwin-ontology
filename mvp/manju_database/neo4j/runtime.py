"""Process-level lifecycle for the Neo4j Python driver."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import TracebackType
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase, AsyncManagedTransaction

from manju_database.config import Neo4jSettings


@dataclass(frozen=True, slots=True)
class Neo4jHealth:
    database: str
    server_agent: str
    address: str


class Neo4jRuntime:
    """Own exactly one driver per API or Worker process.

    Business services will receive a graph Port implementation, not this runtime or
    the Neo4j driver. Keeping lifecycle here prevents per-request driver creation and
    prevents deployment details from leaking into backend code.
    """

    def __init__(self, settings: Neo4jSettings) -> None:
        self._settings = settings
        self._driver: AsyncDriver | None = None

    async def open(self) -> None:
        if self._driver is not None:
            return

        driver = AsyncGraphDatabase.driver(
            self._settings.uri,
            auth=(self._settings.username, self._settings.password),
            connection_timeout=self._settings.connect_timeout_seconds,
            max_connection_pool_size=self._settings.max_connection_pool_size,
        )
        try:
            await driver.verify_connectivity()
        except BaseException:
            await driver.close()
            raise

        self._driver = driver

    async def health(self) -> Neo4jHealth:
        driver = self._require_driver()

        # Opening a session against the configured database verifies more than a
        # TCP handshake: credentials, database routing, and a real Cypher round trip.
        async with driver.session(database=self._settings.database) as session:
            result = await session.run("RETURN 1 AS ready")
            record = await result.single(strict=True)
            await result.consume()

        if record["ready"] != 1:
            raise RuntimeError("Neo4j readiness query returned an unexpected result")

        server_info = await driver.get_server_info()
        return Neo4jHealth(
            database=self._settings.database,
            server_agent=server_info.agent,
            address=str(server_info.address),
        )

    async def execute_read(
        self,
        query: str,
        parameters: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Run one bounded adapter query in a managed read transaction.

        This method is infrastructure-facing despite being public Python API: backend
        services never receive a ``Neo4jRuntime``. Materializing records here keeps
        Neo4j ``Result`` and ``Record`` objects from escaping their transaction.
        """

        return await self._execute(query, parameters, write=False)

    async def execute_write(
        self,
        query: str,
        parameters: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Run one idempotent adapter query in a managed write transaction.

        Neo4j may retry managed transaction functions after transient failures. Every
        adapter write therefore uses structural keys and version guards rather than
        relying on a query being invoked exactly once.
        """

        return await self._execute(query, parameters, write=True)

    async def close(self) -> None:
        driver, self._driver = self._driver, None
        if driver is not None:
            await driver.close()

    async def __aenter__(self) -> Neo4jRuntime:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def _require_driver(self) -> AsyncDriver:
        if self._driver is None:
            raise RuntimeError("Neo4j runtime is not open")
        return self._driver

    async def _execute(
        self,
        query: str,
        parameters: Mapping[str, Any] | None,
        *,
        write: bool,
    ) -> tuple[dict[str, Any], ...]:
        driver = self._require_driver()

        async def collect(
            transaction: AsyncManagedTransaction,
        ) -> tuple[dict[str, Any], ...]:
            result = await transaction.run(query, dict(parameters or {}))
            return tuple(await result.data())

        async with driver.session(database=self._settings.database) as session:
            execute = session.execute_write if write else session.execute_read
            return await execute(collect)
