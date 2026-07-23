"""MinIO SDK implementation of the raw ObjectStore capability."""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from typing import Any, BinaryIO

from minio import Minio
from minio.error import MinioException, S3Error
from urllib3.exceptions import HTTPError

from manju_backend.ports.object_store import (
    ObjectNotFound,
    ObjectSnapshot,
    ObjectStore,
    ObjectStoreUnavailable,
    ObjectWrite,
    validate_object_key,
)
from manju_database.s3.runtime import S3Runtime

_DEFAULT_CONTENT_TYPE = "application/octet-stream"
_MISSING_OBJECT_CODES = frozenset(
    {
        "NoSuchKey",
        "NoSuchObject",
        "NoSuchVersion",
        "NotFound",
    }
)


class _InvalidS3Response(RuntimeError):
    """Raised when object storage returns metadata outside the Port contract."""


class S3ObjectStore(ObjectStore):
    """Stream object bytes through one process-wide :class:`S3Runtime`."""

    def __init__(self, runtime: S3Runtime) -> None:
        self._runtime = runtime

    async def put(self, request: ObjectWrite, source: BinaryIO) -> ObjectSnapshot:
        if not isinstance(request, ObjectWrite):
            raise ValueError("request must be ObjectWrite")
        _require_readable(source, "source")

        def upload(client: Minio) -> ObjectSnapshot:
            result = client.put_object(
                self._runtime.bucket,
                request.key,
                source,
                request.content_length,
                content_type=request.content_type,
                num_parallel_uploads=1,
            )
            return ObjectSnapshot(
                key=request.key,
                content_length=request.content_length,
                content_type=request.content_type,
                etag=_etag(result.etag),
            )

        try:
            return await self._runtime.execute(upload)
        except (MinioException, HTTPError, _InvalidS3Response) as error:
            raise _unavailable() from error

    async def stat(self, key: str) -> ObjectSnapshot | None:
        validate_object_key(key)

        def inspect(client: Minio) -> ObjectSnapshot | None:
            try:
                result = client.stat_object(self._runtime.bucket, key)
            except S3Error as error:
                if _is_missing(error):
                    return None
                raise
            return _snapshot_from_stat(key, result)

        try:
            return await self._runtime.execute(inspect)
        except (MinioException, HTTPError, _InvalidS3Response) as error:
            raise _unavailable() from error

    async def download(self, key: str, destination: BinaryIO) -> ObjectSnapshot:
        validate_object_key(key)
        _require_writable(destination, "destination")

        def stream(client: Minio) -> ObjectSnapshot:
            try:
                response = client.get_object(self._runtime.bucket, key)
            except S3Error as error:
                if _is_missing(error):
                    raise ObjectNotFound(key) from error
                raise

            try:
                snapshot = _snapshot_from_headers(key, response.headers)
                shutil.copyfileobj(response, destination)
                return snapshot
            finally:
                response.close()
                response.release_conn()

        try:
            return await self._runtime.execute(stream)
        except ObjectNotFound:
            raise
        except (MinioException, HTTPError, _InvalidS3Response) as error:
            raise _unavailable() from error

    async def remove(self, key: str) -> None:
        validate_object_key(key)

        def delete(client: Minio) -> None:
            try:
                client.remove_object(self._runtime.bucket, key)
            except S3Error as error:
                if not _is_missing(error):
                    raise

        try:
            await self._runtime.execute(delete)
        except (MinioException, HTTPError, _InvalidS3Response) as error:
            raise _unavailable() from error


def _snapshot_from_stat(key: str, value: Any) -> ObjectSnapshot:
    try:
        return ObjectSnapshot(
            key=key,
            content_length=_content_length(value.size),
            content_type=_content_type(value.content_type),
            etag=_etag(value.etag),
        )
    except (AttributeError, TypeError, ValueError) as error:
        raise _InvalidS3Response("S3 stat response contains invalid metadata") from error


def _snapshot_from_headers(key: str, headers: Mapping[str, Any]) -> ObjectSnapshot:
    try:
        return ObjectSnapshot(
            key=key,
            content_length=_content_length(_header(headers, "content-length")),
            content_type=_content_type(_header(headers, "content-type")),
            etag=_etag(_header(headers, "etag")),
        )
    except (TypeError, ValueError) as error:
        raise _InvalidS3Response("S3 object response contains invalid metadata") from error


def _header(headers: Mapping[str, Any], name: str) -> Any:
    for key, value in headers.items():
        if str(key).lower() == name:
            return value
    raise _InvalidS3Response(f"S3 object response is missing required {name!r} header")


def _content_length(value: Any) -> int:
    if isinstance(value, bool):
        raise _InvalidS3Response("S3 object content length is invalid")
    try:
        result = int(value)
    except (TypeError, ValueError) as error:
        raise _InvalidS3Response("S3 object content length is invalid") from error
    if result < 0:
        raise _InvalidS3Response("S3 object content length is invalid")
    return result


def _content_type(value: Any) -> str:
    if value is None:
        return _DEFAULT_CONTENT_TYPE
    result = str(value).strip()
    return result or _DEFAULT_CONTENT_TYPE


def _etag(value: Any) -> str:
    if value is None:
        raise _InvalidS3Response("S3 object response is missing an ETag")
    result = str(value).strip().strip('"').strip()
    if not result:
        raise _InvalidS3Response("S3 object response contains an invalid ETag")
    return result


def _is_missing(error: S3Error) -> bool:
    return error.code in _MISSING_OBJECT_CODES


def _unavailable() -> ObjectStoreUnavailable:
    return ObjectStoreUnavailable("object store is unavailable")


def _require_readable(value: BinaryIO, field_name: str) -> None:
    if not callable(getattr(value, "read", None)):
        raise ValueError(f"{field_name} must be a readable binary stream")


def _require_writable(value: BinaryIO, field_name: str) -> None:
    if not callable(getattr(value, "write", None)):
        raise ValueError(f"{field_name} must be a writable binary stream")
