from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass
from typing import Any, cast

import pytest
from minio.error import S3Error

from manju_backend.ports.object_store import (
    ObjectNotFound,
    ObjectStoreUnavailable,
    ObjectWrite,
)
from manju_database.s3.object_store import S3ObjectStore
from manju_database.s3.runtime import S3Runtime


def _missing() -> S3Error:
    return S3Error(
        None,
        "NoSuchKey",
        "missing",
        "/manju-objects/missing",
        "request",
        "host",
    )


def _denied() -> S3Error:
    return S3Error(
        None,
        "AccessDenied",
        "request rejected for very-secret endpoint",
        "/manju-objects/private",
        "request",
        "host",
    )


@dataclass
class _PutResult:
    etag: str = '"put-etag"'


@dataclass
class _StatResult:
    size: int = 4
    content_type: str | None = "application/octet-stream"
    etag: str = '"stat-etag"'


class _Response(io.BytesIO):
    def __init__(self, value: bytes = b"data") -> None:
        super().__init__(value)
        self.headers = {
            "Content-Length": str(len(value)),
            "Content-Type": "application/octet-stream",
            "ETag": '"download-etag"',
        }
        self.closed_by_adapter = False
        self.released = False

    def close(self) -> None:
        self.closed_by_adapter = True
        super().close()

    def release_conn(self) -> None:
        self.released = True


class _Client:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.missing_stat = False
        self.denied_stat = False
        self.missing_get = False
        self.missing_remove = False
        self.response = _Response()

    def put_object(
        self,
        bucket: str,
        key: str,
        source: io.BytesIO,
        length: int,
        *,
        content_type: str,
        num_parallel_uploads: int,
    ) -> _PutResult:
        self.calls.append(
            (
                "put",
                bucket,
                key,
                source.read(length),
                length,
                content_type,
                num_parallel_uploads,
            )
        )
        return _PutResult()

    def stat_object(self, bucket: str, key: str) -> _StatResult:
        self.calls.append(("stat", bucket, key))
        if self.missing_stat:
            raise _missing()
        if self.denied_stat:
            raise _denied()
        return _StatResult()

    def get_object(self, bucket: str, key: str) -> _Response:
        self.calls.append(("get", bucket, key))
        if self.missing_get:
            raise _missing()
        return self.response

    def remove_object(self, bucket: str, key: str) -> None:
        self.calls.append(("remove", bucket, key))
        if self.missing_remove:
            raise _missing()


class _Runtime:
    bucket = "manju-objects"

    def __init__(self, client: _Client) -> None:
        self.client = client

    async def execute(self, operation: Any) -> Any:
        return operation(self.client)


def _store(client: _Client) -> S3ObjectStore:
    return S3ObjectStore(cast(S3Runtime, _Runtime(client)))


def test_put_streams_exact_request_and_returns_snapshot() -> None:
    client = _Client()
    source = io.BytesIO(b"data")

    snapshot = asyncio.run(
        _store(client).put(
            ObjectWrite(
                key="raw/data.bin",
                content_length=4,
                content_type="application/octet-stream",
            ),
            source,
        )
    )

    assert snapshot.key == "raw/data.bin"
    assert snapshot.content_length == 4
    assert snapshot.etag == "put-etag"
    assert client.calls == [
        (
            "put",
            "manju-objects",
            "raw/data.bin",
            b"data",
            4,
            "application/octet-stream",
            1,
        )
    ]


def test_stat_returns_snapshot_or_none_for_missing_object() -> None:
    client = _Client()
    store = _store(client)

    snapshot = asyncio.run(store.stat("raw/data.bin"))
    client.missing_stat = True
    missing = asyncio.run(store.stat("raw/missing.bin"))

    assert snapshot is not None
    assert snapshot.etag == "stat-etag"
    assert missing is None


def test_service_errors_map_to_stable_sanitized_error() -> None:
    client = _Client()
    client.denied_stat = True

    with pytest.raises(ObjectStoreUnavailable) as captured:
        asyncio.run(_store(client).stat("raw/private.bin"))

    assert str(captured.value) == "object store is unavailable"
    assert "very-secret" not in str(captured.value)


def test_download_consumes_body_and_always_releases_response() -> None:
    client = _Client()
    destination = io.BytesIO()

    snapshot = asyncio.run(_store(client).download("raw/data.bin", destination))

    assert destination.getvalue() == b"data"
    assert snapshot.content_length == 4
    assert snapshot.etag == "download-etag"
    assert client.response.closed_by_adapter is True
    assert client.response.released is True


class _FailingDestination:
    def write(self, _value: bytes) -> int:
        raise OSError("disk full")


def test_download_releases_response_when_destination_fails() -> None:
    client = _Client()

    with pytest.raises(OSError, match="disk full"):
        asyncio.run(
            _store(client).download(
                "raw/data.bin",
                cast(Any, _FailingDestination()),
            )
        )

    assert client.response.closed_by_adapter is True
    assert client.response.released is True


class _RuntimeFailingDestination:
    def write(self, _value: bytes) -> int:
        raise RuntimeError("destination closed concurrently")


def test_destination_runtime_errors_are_not_misreported_as_storage_outages() -> None:
    client = _Client()

    with pytest.raises(RuntimeError, match="destination closed concurrently"):
        asyncio.run(
            _store(client).download(
                "raw/data.bin",
                cast(Any, _RuntimeFailingDestination()),
            )
        )

    assert client.response.closed_by_adapter is True
    assert client.response.released is True


class _RuntimeFailingSource:
    def read(self, _length: int) -> bytes:
        raise RuntimeError("source closed concurrently")


def test_source_runtime_errors_are_not_misreported_as_storage_outages() -> None:
    client = _Client()

    with pytest.raises(RuntimeError, match="source closed concurrently"):
        asyncio.run(
            _store(client).put(
                ObjectWrite(key="raw/data.bin", content_length=4),
                cast(Any, _RuntimeFailingSource()),
            )
        )


def test_download_translates_missing_object_without_open_response() -> None:
    client = _Client()
    client.missing_get = True

    with pytest.raises(ObjectNotFound) as captured:
        asyncio.run(_store(client).download("raw/missing.bin", io.BytesIO()))

    assert captured.value.key == "raw/missing.bin"


def test_remove_is_idempotent_when_sdk_reports_missing_key() -> None:
    client = _Client()
    client.missing_remove = True

    asyncio.run(_store(client).remove("raw/missing.bin"))

    assert client.calls == [("remove", "manju-objects", "raw/missing.bin")]


def test_stream_arguments_fail_before_calling_runtime() -> None:
    client = _Client()
    store = _store(client)

    with pytest.raises(ValueError, match="source"):
        asyncio.run(
            store.put(
                ObjectWrite(key="raw/data.bin", content_length=4),
                cast(Any, object()),
            )
        )
    with pytest.raises(ValueError, match="destination"):
        asyncio.run(store.download("raw/data.bin", cast(Any, object())))

    assert client.calls == []


@pytest.mark.parametrize("key", ("raw/./data.bin", "raw/../data.bin"))
def test_all_key_based_operations_reject_dot_segments_before_runtime(
    key: str,
) -> None:
    client = _Client()
    store = _store(client)

    with pytest.raises(ValueError, match="key"):
        asyncio.run(store.stat(key))
    with pytest.raises(ValueError, match="key"):
        asyncio.run(store.download(key, io.BytesIO()))
    with pytest.raises(ValueError, match="key"):
        asyncio.run(store.remove(key))

    assert client.calls == []
