from __future__ import annotations

import asyncio
from typing import Any, cast

import pytest

from manju_database.config import MongoSettings
from manju_database.mongodb.runtime import MongoHealth, MongoRuntime


class _FakeCollection:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeDatabase:
    def __init__(
        self,
        name: str,
        *,
        command_results: list[dict[str, Any] | BaseException],
    ) -> None:
        self.name = name
        self.command_results = command_results
        self.commands: list[str] = []
        self.collection_names: list[str] = []

    async def command(self, command: str) -> dict[str, Any]:
        self.commands.append(command)
        result = self.command_results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    def get_collection(self, name: str) -> _FakeCollection:
        self.collection_names.append(name)
        return _FakeCollection(name)


class _FakeClient:
    def __init__(
        self,
        uri: str,
        kwargs: dict[str, Any],
        *,
        command_results: list[dict[str, Any] | BaseException],
    ) -> None:
        self.uri = uri
        self.kwargs = kwargs
        self.command_results = command_results
        self.databases: dict[str, _FakeDatabase] = {}
        self.close_calls = 0

    def get_database(self, name: str) -> _FakeDatabase:
        if name not in self.databases:
            self.databases[name] = _FakeDatabase(
                name,
                command_results=self.command_results,
            )
        return self.databases[name]

    async def close(self) -> None:
        self.close_calls += 1


class _ClientFactory:
    def __init__(self, *results: dict[str, Any] | BaseException) -> None:
        self._results = list(results)
        self.created: list[_FakeClient] = []

    def __call__(self, uri: str, **kwargs: Any) -> _FakeClient:
        client = _FakeClient(uri, kwargs, command_results=list(self._results))
        self.created.append(client)
        return client


def _settings() -> MongoSettings:
    return MongoSettings(
        connection_name="document_primary",
        uri="mongodb://unused/manju",
        database="manju",
        connect_timeout_seconds=2.001,
        server_selection_timeout_seconds=4.001,
        operation_timeout_seconds=6.001,
        max_pool_size=17,
    )


def test_open_forces_ping_and_configures_bounded_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _ClientFactory({"ok": 1}, {"ok": 1.0})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> MongoHealth:
        await runtime.open()
        await runtime.open()
        return await runtime.health()

    health = asyncio.run(exercise())

    assert len(factory.created) == 1
    client = factory.created[0]
    assert client.uri == "mongodb://unused/manju"
    assert client.kwargs == {
        "connectTimeoutMS": 2001,
        "serverSelectionTimeoutMS": 4001,
        "timeoutMS": 6001,
        "maxPoolSize": 17,
    }
    assert client.databases["manju"].commands == ["ping", "ping"]
    assert health == MongoHealth(database="manju", ok=1.0)


def test_close_is_idempotent_and_runtime_can_reopen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> None:
        await runtime.open()
        first = factory.created[0]
        await runtime.close()
        await runtime.close()
        assert first.close_calls == 1

        await runtime.open()
        await runtime.close()

    asyncio.run(exercise())

    assert len(factory.created) == 2
    assert factory.created[1].close_calls == 1


def test_concurrent_open_creates_only_one_verified_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> tuple[int, int]:
        ping_started = asyncio.Event()
        allow_ping = asyncio.Event()
        ping_calls = 0

        async def blocking_ping(_client: object) -> float:
            nonlocal ping_calls
            ping_calls += 1
            ping_started.set()
            await allow_ping.wait()
            return 1.0

        monkeypatch.setattr(runtime, "_ping", blocking_ping)
        first = asyncio.create_task(runtime.open())
        await ping_started.wait()
        second = asyncio.create_task(runtime.open())
        await asyncio.sleep(0)

        clients_created_while_ping_blocked = len(factory.created)
        allow_ping.set()
        await asyncio.gather(first, second)
        await runtime.close()
        return ping_calls, clients_created_while_ping_blocked

    assert asyncio.run(exercise()) == (1, 1)
    assert len(factory.created) == 1
    assert factory.created[0].close_calls == 1


def test_close_waits_for_in_progress_open_and_leaves_runtime_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> None:
        ping_started = asyncio.Event()
        allow_ping = asyncio.Event()

        async def blocking_ping(_client: object) -> float:
            ping_started.set()
            await allow_ping.wait()
            return 1.0

        monkeypatch.setattr(runtime, "_ping", blocking_ping)
        opening = asyncio.create_task(runtime.open())
        await ping_started.wait()
        closing = asyncio.create_task(runtime.close())
        await asyncio.sleep(0)

        close_waited_for_open = not closing.done()
        allow_ping.set()
        await asyncio.gather(opening, closing)
        assert close_waited_for_open

    asyncio.run(exercise())

    assert len(factory.created) == 1
    assert factory.created[0].close_calls == 1
    with pytest.raises(RuntimeError, match="MongoDB runtime is not open"):
        runtime.collection("documents")


def test_failed_startup_ping_closes_client_and_keeps_runtime_unopened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _ClientFactory(ConnectionError("unreachable"))
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    with pytest.raises(ConnectionError, match="unreachable"):
        asyncio.run(runtime.open())

    assert factory.created[0].close_calls == 1
    with pytest.raises(RuntimeError, match="MongoDB runtime is not open"):
        runtime.collection("documents")
    with pytest.raises(RuntimeError, match="MongoDB runtime is not open"):
        asyncio.run(runtime.health())


def test_unexpected_ping_result_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _ClientFactory({"ok": 0})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    with pytest.raises(RuntimeError, match="unexpected result"):
        asyncio.run(runtime.open())

    assert factory.created[0].close_calls == 1


def test_async_context_manager_opens_and_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> None:
        async with runtime as opened:
            assert opened is runtime
            assert runtime.collection("documents").name == "documents"

    asyncio.run(exercise())

    assert factory.created[0].close_calls == 1


@pytest.mark.parametrize(
    "name",
    (
        "",
        " ",
        " documents",
        "documents ",
        ".documents",
        "documents.",
        "document..chunks",
        "document$chunks",
        "system.profile",
        "documents\x00archive",
        "documents\ud800",
    ),
)
def test_collection_rejects_unsafe_names(
    name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> None:
        await runtime.open()
        with pytest.raises(ValueError, match="MongoDB"):
            runtime.collection(name)
        await runtime.close()

    asyncio.run(exercise())


def test_collection_rejects_non_string_name(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> None:
        await runtime.open()
        with pytest.raises(TypeError, match="must be a string"):
            runtime.collection(cast(str, 42))
        await runtime.close()

    asyncio.run(exercise())


def test_collection_accepts_application_names(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = _ClientFactory({"ok": 1})
    monkeypatch.setattr("manju_database.mongodb.runtime.AsyncMongoClient", factory)
    runtime = MongoRuntime(_settings())

    async def exercise() -> None:
        await runtime.open()
        first = runtime.collection("documents")
        second = runtime.collection("documents.revisions")
        await runtime.close()
        assert first.name == "documents"
        assert second.name == "documents.revisions"

    asyncio.run(exercise())

    assert factory.created[0].databases["manju"].collection_names == [
        "documents",
        "documents.revisions",
    ]
