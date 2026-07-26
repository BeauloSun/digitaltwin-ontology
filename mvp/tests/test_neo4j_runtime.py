from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, cast

from neo4j import AsyncDriver

from manju_database.config import Neo4jSettings
from manju_database.neo4j.runtime import Neo4jRuntime


class _FakeResult:
    async def data(self) -> list[dict[str, Any]]:
        return [{"resource_id": "resource-1"}]


class _FakeTransaction:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def run(
        self,
        query: str,
        parameters: Mapping[str, Any],
    ) -> _FakeResult:
        self.calls.append((query, dict(parameters)))
        return _FakeResult()


class _FakeSession:
    def __init__(self, transaction: _FakeTransaction) -> None:
        self.transaction = transaction
        self.mode: str | None = None

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute_read(self, work: Any) -> Any:
        self.mode = "read"
        return await work(self.transaction)

    async def execute_write(self, work: Any) -> Any:
        self.mode = "write"
        return await work(self.transaction)


class _FakeDriver:
    def __init__(self) -> None:
        self.transaction = _FakeTransaction()
        self.session_instance = _FakeSession(self.transaction)
        self.database: str | None = None

    def session(self, *, database: str) -> _FakeSession:
        self.database = database
        return self.session_instance


def _runtime() -> tuple[Neo4jRuntime, _FakeDriver]:
    runtime = Neo4jRuntime(
        Neo4jSettings(
            connection_name="graph_primary",
            uri="bolt://unused",
            database="manju",
            username="neo4j",
            password="secret",
        )
    )
    driver = _FakeDriver()
    runtime._driver = cast(AsyncDriver, driver)  # noqa: SLF001
    return runtime, driver


def test_execute_read_materializes_records_inside_managed_transaction() -> None:
    runtime, driver = _runtime()

    records = asyncio.run(runtime.execute_read("RETURN $id AS resource_id", {"id": "r-1"}))

    assert records == ({"resource_id": "resource-1"},)
    assert driver.database == "manju"
    assert driver.session_instance.mode == "read"
    assert driver.transaction.calls == [("RETURN $id AS resource_id", {"id": "r-1"})]


def test_execute_write_uses_managed_write_transaction() -> None:
    runtime, driver = _runtime()

    asyncio.run(runtime.execute_write("CREATE (:Test {id: $id})", {"id": "r-1"}))

    assert driver.session_instance.mode == "write"
