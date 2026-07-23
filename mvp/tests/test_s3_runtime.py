from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

import pytest

from manju_backend.ports.object_store import ObjectStoreUnavailable
from manju_database.config import S3Settings
from manju_database.s3 import runtime as runtime_module
from manju_database.s3.runtime import S3Runtime


class _Pool:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.clear_count = 0

    def clear(self) -> None:
        self.clear_count += 1


class _Client:
    def __init__(self, *, bucket_exists: bool = True, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.bucket_exists_result = bucket_exists
        self.bucket_calls: list[tuple[str, int]] = []

    def bucket_exists(self, bucket: str) -> bool:
        self.bucket_calls.append((bucket, threading.get_ident()))
        return self.bucket_exists_result


def _settings(endpoint_url: str = "http://127.0.0.1:9000/") -> S3Settings:
    return S3Settings(
        connection_name="object_primary",
        endpoint_url=endpoint_url,
        bucket="manju-objects",
        region="us-east-1",
        access_key_id="access",
        secret_access_key="secret",
        session_token=None,
        connect_timeout_seconds=4,
        read_timeout_seconds=12,
        max_pool_size=7,
        max_concurrency=2,
    )


def test_runtime_opens_authenticated_client_off_thread_and_clears_owned_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pools: list[_Pool] = []
    clients: list[_Client] = []
    main_thread = threading.get_ident()

    def pool_factory(**kwargs: Any) -> _Pool:
        pool = _Pool(**kwargs)
        pools.append(pool)
        return pool

    def client_factory(endpoint: str, **kwargs: Any) -> _Client:
        client = _Client(endpoint=endpoint, **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", pool_factory)
    monkeypatch.setattr(runtime_module, "Minio", client_factory)
    runtime = S3Runtime(_settings())

    async def exercise() -> None:
        await runtime.open()
        health = await runtime.health()
        assert health.bucket == "manju-objects"
        await runtime.close()
        await runtime.close()

    asyncio.run(exercise())

    assert clients[0].kwargs["endpoint"] == "127.0.0.1:9000"
    assert clients[0].kwargs["secure"] is False
    assert clients[0].kwargs["access_key"] == "access"
    assert clients[0].kwargs["secret_key"] == "secret"
    assert clients[0].bucket_calls[0][0] == "manju-objects"
    assert clients[0].bucket_calls[0][1] != main_thread
    assert pools[0].kwargs["maxsize"] == 7
    assert pools[0].kwargs["block"] is True
    assert pools[0].clear_count == 1


def test_runtime_fails_open_when_configured_bucket_is_missing_and_cleans_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = _Pool()

    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", lambda **_: pool)
    monkeypatch.setattr(
        runtime_module,
        "Minio",
        lambda *_args, **_kwargs: _Client(bucket_exists=False),
    )
    runtime = S3Runtime(_settings())

    with pytest.raises(RuntimeError, match="bucket does not exist"):
        asyncio.run(runtime.open())

    assert pool.clear_count == 1
    with pytest.raises(ObjectStoreUnavailable, match="object store is unavailable"):
        asyncio.run(runtime.health())


@pytest.mark.parametrize(
    "endpoint",
    [
        "127.0.0.1:9000",
        "ftp://127.0.0.1:9000",
        "http://",
        "http://user:secret@127.0.0.1:9000",
        "http://127.0.0.1:9000/api",
        "http://127.0.0.1:9000?x=1",
        "http://127.0.0.1:9000#fragment",
        " http://127.0.0.1:9000",
        "http://127.0.0.1:0",
        "http://127.0.0.1:70000",
    ],
)
def test_runtime_rejects_non_endpoint_urls(endpoint: str) -> None:
    with pytest.raises(ValueError, match="endpoint_url"):
        S3Runtime(_settings(endpoint))


def test_runtime_bounds_complete_thread_operations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", lambda **_: _Pool())
    monkeypatch.setattr(runtime_module, "Minio", lambda *_args, **_kwargs: _Client())
    runtime = S3Runtime(_settings())
    lock = threading.Lock()
    active = 0
    peak = 0

    def operation(_client: object) -> None:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1

    async def exercise() -> None:
        await runtime.open()
        await asyncio.gather(*(runtime.execute(operation) for _ in range(8)))
        await runtime.close()

    asyncio.run(exercise())

    assert peak == 2


def test_cancellation_keeps_worker_bound_and_close_drains_before_pool_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = _Pool()
    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", lambda **_: pool)
    monkeypatch.setattr(runtime_module, "Minio", lambda *_args, **_kwargs: _Client())
    settings = _settings()
    settings = S3Settings(
        connection_name=settings.connection_name,
        endpoint_url=settings.endpoint_url,
        bucket=settings.bucket,
        region=settings.region,
        access_key_id=settings.access_key_id,
        secret_access_key=settings.secret_access_key,
        session_token=settings.session_token,
        connect_timeout_seconds=settings.connect_timeout_seconds,
        read_timeout_seconds=settings.read_timeout_seconds,
        max_pool_size=settings.max_pool_size,
        max_concurrency=1,
    )
    runtime = S3Runtime(settings)
    release = threading.Event()
    first_started = threading.Event()
    second_started = threading.Event()
    lock = threading.Lock()
    calls = 0
    active = 0
    peak = 0

    def operation(_client: object) -> None:
        nonlocal calls, active, peak
        with lock:
            calls += 1
            call = calls
            active += 1
            peak = max(peak, active)
        (first_started if call == 1 else second_started).set()
        release.wait(timeout=2)
        with lock:
            active -= 1

    async def exercise() -> None:
        await runtime.open()
        first = asyncio.create_task(runtime.execute(operation))
        assert await asyncio.to_thread(first_started.wait, 1)

        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first

        second = asyncio.create_task(runtime.execute(operation))
        await asyncio.sleep(0.05)
        assert second_started.is_set() is False

        closing = asyncio.create_task(runtime.close())
        await asyncio.sleep(0.05)
        assert closing.done() is False
        assert pool.clear_count == 0

        release.set()
        await second
        await closing

    asyncio.run(exercise())

    assert peak == 1
    assert pool.clear_count == 1


def test_concurrent_open_publishes_one_verified_client_and_close_wins_race(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = _Pool()
    entered = threading.Event()
    release = threading.Event()
    clients: list[_Client] = []

    class _BlockingClient(_Client):
        def bucket_exists(self, bucket: str) -> bool:
            entered.set()
            release.wait(timeout=2)
            return super().bucket_exists(bucket)

    def client_factory(*_args: Any, **kwargs: Any) -> _Client:
        client = _BlockingClient(**kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", lambda **_: pool)
    monkeypatch.setattr(runtime_module, "Minio", client_factory)
    runtime = S3Runtime(_settings())

    async def exercise() -> None:
        first_open = asyncio.create_task(runtime.open())
        assert await asyncio.to_thread(entered.wait, 1)
        second_open = asyncio.create_task(runtime.open())
        await asyncio.sleep(0)
        closing = asyncio.create_task(runtime.close())
        await asyncio.sleep(0.05)
        assert len(clients) == 1

        release.set()
        await first_open
        await second_open
        await closing

        with pytest.raises(ObjectStoreUnavailable):
            await runtime.health()

    asyncio.run(exercise())

    assert len(clients) == 1
    assert pool.clear_count == 1


def test_cancelled_open_drains_bucket_check_before_clearing_unpublished_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = _Pool()
    entered = threading.Event()
    release = threading.Event()

    class _BlockingClient(_Client):
        def bucket_exists(self, bucket: str) -> bool:
            entered.set()
            release.wait(timeout=2)
            return super().bucket_exists(bucket)

    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", lambda **_: pool)
    monkeypatch.setattr(
        runtime_module,
        "Minio",
        lambda *_args, **kwargs: _BlockingClient(**kwargs),
    )
    runtime = S3Runtime(_settings())

    async def exercise() -> None:
        opening = asyncio.create_task(runtime.open())
        assert await asyncio.to_thread(entered.wait, 1)

        opening.cancel()
        await asyncio.sleep(0.05)
        assert opening.done() is False
        assert pool.clear_count == 0

        release.set()
        with pytest.raises(asyncio.CancelledError):
            await opening
        assert pool.clear_count == 1

        with pytest.raises(ObjectStoreUnavailable):
            await runtime.health()

    asyncio.run(exercise())


def test_cancelled_close_still_drains_workers_before_clearing_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pool = _Pool()
    entered = threading.Event()
    release = threading.Event()
    monkeypatch.setattr(runtime_module.urllib3, "PoolManager", lambda **_: pool)
    monkeypatch.setattr(runtime_module, "Minio", lambda *_args, **_kwargs: _Client())
    runtime = S3Runtime(_settings())

    def operation(_client: object) -> None:
        entered.set()
        release.wait(timeout=2)

    async def exercise() -> None:
        await runtime.open()
        running = asyncio.create_task(runtime.execute(operation))
        assert await asyncio.to_thread(entered.wait, 1)

        closing = asyncio.create_task(runtime.close())
        await asyncio.sleep(0.05)
        closing.cancel()
        await asyncio.sleep(0.05)
        assert closing.done() is False
        assert pool.clear_count == 0

        release.set()
        await running
        with pytest.raises(asyncio.CancelledError):
            await closing
        assert pool.clear_count == 1

        with pytest.raises(ObjectStoreUnavailable):
            await runtime.health()

    asyncio.run(exercise())
