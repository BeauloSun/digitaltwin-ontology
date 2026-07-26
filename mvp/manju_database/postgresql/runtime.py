"""Process-level lifecycle and transaction boundary for PostgreSQL."""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any, TypeVar, cast

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from manju_database.config import PostgresqlSettings

Query = str | bytes | sql.Composable
Parameters = Mapping[str, Any] | Sequence[Any]
Result = TypeVar("Result")


@dataclass(frozen=True, slots=True)
class PostgresqlHealth:
    database: str
    server_version: str
    address: str


class PostgresqlTransaction:
    """Infrastructure-only query surface used by PostgreSQL adapters.

    The wrapper deliberately exposes neither psycopg connections nor cursors.
    Backend services receive typed Ports, while adapters may compose several SQL
    statements in one transaction through :class:`PostgresqlRuntime`.
    """

    def __init__(self, connection: AsyncConnection[dict[str, Any]]) -> None:
        self._connection = connection

    async def fetch_all(
        self,
        query: Query,
        parameters: Parameters | None = None,
    ) -> tuple[dict[str, Any], ...]:
        async with self._connection.cursor() as cursor:
            await cursor.execute(query, parameters)
            return tuple(cast(dict[str, Any], row) for row in await cursor.fetchall())

    async def fetch_one(
        self,
        query: Query,
        parameters: Parameters | None = None,
    ) -> dict[str, Any] | None:
        async with self._connection.cursor() as cursor:
            await cursor.execute(query, parameters)
            row = await cursor.fetchone()
        return None if row is None else cast(dict[str, Any], row)

    async def execute(
        self,
        query: Query,
        parameters: Parameters | None = None,
    ) -> int:
        async with self._connection.cursor() as cursor:
            await cursor.execute(query, parameters)
            return cursor.rowcount

    async def execute_many(
        self,
        query: Query,
        parameter_sets: Sequence[Parameters],
    ) -> int:
        async with self._connection.cursor() as cursor:
            await cursor.executemany(query, parameter_sets)
            return cursor.rowcount


class PostgresqlRuntime:
    """Own exactly one explicitly opened async pool per process."""

    def __init__(self, settings: PostgresqlSettings) -> None:
        self._settings = settings
        self._pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]] | None = None

    async def open(self) -> None:
        if self._pool is not None:
            return

        pool = AsyncConnectionPool(
            conninfo=self._settings.dsn,
            min_size=self._settings.pool_min_size,
            max_size=self._settings.pool_max_size,
            timeout=self._settings.pool_timeout_seconds,
            kwargs={
                "connect_timeout": max(1, math.ceil(self._settings.connect_timeout_seconds)),
                "row_factory": dict_row,
            },
            name=f"manju-{self._settings.connection_name}",
            open=False,
        )
        try:
            # Pool construction must never perform hidden I/O.  Opening and waiting
            # here makes invalid local or cloud configuration fail at process startup.
            await pool.open()
            await pool.wait(timeout=self._settings.connect_timeout_seconds)
        except BaseException:
            await pool.close()
            raise

        self._pool = pool

    async def health(self) -> PostgresqlHealth:
        record = await self.run_read(
            lambda transaction: transaction.fetch_one(
                """
                SELECT current_database() AS database,
                       current_setting('server_version') AS server_version,
                       COALESCE(inet_server_addr()::text, 'local') || ':' ||
                           COALESCE(inet_server_port()::text, 'local') AS address
                """
            )
        )
        if record is None:
            raise RuntimeError("PostgreSQL readiness query returned no row")
        return PostgresqlHealth(
            database=str(record["database"]),
            server_version=str(record["server_version"]),
            address=str(record["address"]),
        )

    async def execute_read(
        self,
        query: Query,
        parameters: Parameters | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Materialize one query result inside a managed read transaction."""

        return await self.run_read(lambda transaction: transaction.fetch_all(query, parameters))

    async def execute_write(
        self,
        query: Query,
        parameters: Parameters | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Run one statement and materialize an optional ``RETURNING`` result."""

        async def operation(transaction: PostgresqlTransaction) -> tuple[dict[str, Any], ...]:
            async with transaction._connection.cursor() as cursor:  # noqa: SLF001
                await cursor.execute(query, parameters)
                if cursor.description is None:
                    return ()
                return tuple(cast(dict[str, Any], row) for row in await cursor.fetchall())

        return await self.run_write(operation)

    async def run_read(
        self,
        operation: Callable[[PostgresqlTransaction], Awaitable[Result]],
    ) -> Result:
        """Run an adapter operation atomically in a read-only transaction."""

        return await self._run(operation, read_only=True)

    async def run_write(
        self,
        operation: Callable[[PostgresqlTransaction], Awaitable[Result]],
    ) -> Result:
        """Run an adapter operation atomically in a read-write transaction."""

        return await self._run(operation, read_only=False)

    async def close(self) -> None:
        pool, self._pool = self._pool, None
        if pool is not None:
            await pool.close()

    async def __aenter__(self) -> PostgresqlRuntime:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def _require_pool(self) -> AsyncConnectionPool[AsyncConnection[dict[str, Any]]]:
        if self._pool is None:
            raise RuntimeError("PostgreSQL runtime is not open")
        return self._pool

    async def _run(
        self,
        operation: Callable[[PostgresqlTransaction], Awaitable[Result]],
        *,
        read_only: bool,
    ) -> Result:
        pool = self._require_pool()
        async with pool.connection(timeout=self._settings.pool_timeout_seconds) as connection:
            async with connection.transaction():
                transaction = PostgresqlTransaction(connection)
                if read_only:
                    # Multi-statement adapters (for example, resolving Topic
                    # routing before reading generated Property tables) must see
                    # one coherent source version and data snapshot.
                    await transaction.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                    )
                return await operation(transaction)
