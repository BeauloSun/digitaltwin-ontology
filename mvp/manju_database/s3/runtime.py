"""Process-level lifecycle and bounded thread offload for S3-compatible I/O."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from types import TracebackType
from typing import TypeVar
from urllib.parse import SplitResult, urlsplit

import urllib3
from minio import Minio
from minio.error import MinioException
from urllib3.exceptions import HTTPError

from manju_backend.ports.object_store import ObjectStoreUnavailable
from manju_database.config import S3Settings

Result = TypeVar("Result")


@dataclass(frozen=True, slots=True)
class S3Health:
    endpoint_url: str
    bucket: str


@dataclass(frozen=True, slots=True)
class _ParsedEndpoint:
    authority: str
    secure: bool


class S3Runtime:
    """Own one thread-safe MinIO client, HTTP pool, and bounded executor.

    The official MinIO client is synchronous. A dedicated fixed-size executor
    keeps the concurrency bound valid even when an awaiting asyncio task is
    cancelled: cancellation cannot stop a Python worker thread. ``close`` first
    stops accepting work, then drains that executor before clearing the HTTP
    pool. Callers must include response-body consumption and cleanup inside the
    submitted callable rather than returning a live HTTP response.
    """

    def __init__(self, settings: S3Settings) -> None:
        if not isinstance(settings, S3Settings):
            raise ValueError("settings must be S3Settings")
        self._settings = settings
        self._endpoint = _parse_endpoint_url(settings.endpoint_url)
        self._lifecycle_lock = asyncio.Lock()
        self._client: Minio | None = None
        self._http_client: urllib3.PoolManager | None = None
        self._executor: ThreadPoolExecutor | None = None

    @property
    def bucket(self) -> str:
        return self._settings.bucket

    async def open(self) -> None:
        async with self._lifecycle_lock:
            if self._client is not None:
                return

            http_client = urllib3.PoolManager(
                num_pools=self._settings.max_pool_size,
                maxsize=self._settings.max_pool_size,
                block=True,
                timeout=urllib3.Timeout(
                    connect=self._settings.connect_timeout_seconds,
                    read=self._settings.read_timeout_seconds,
                ),
            )
            client = Minio(
                self._endpoint.authority,
                access_key=self._settings.access_key_id,
                secret_key=self._settings.secret_access_key,
                session_token=self._settings.session_token,
                secure=self._endpoint.secure,
                region=self._settings.region,
                http_client=http_client,
            )
            executor = ThreadPoolExecutor(
                max_workers=self._settings.max_concurrency,
                thread_name_prefix="manju-s3",
            )
            try:
                exists = await _run_in_executor(
                    executor,
                    lambda: client.bucket_exists(self._settings.bucket),
                )
                if not exists:
                    raise RuntimeError(
                        f"configured S3 bucket does not exist: {self._settings.bucket!r}"
                    )
            except (MinioException, HTTPError) as error:
                await _dispose(executor, http_client)
                raise ObjectStoreUnavailable("object store is unavailable") from error
            except BaseException:
                await _dispose(executor, http_client)
                raise

            # Publish the complete ready state only after the authenticated
            # bucket check succeeds.
            self._http_client = http_client
            self._executor = executor
            self._client = client

    async def health(self) -> S3Health:
        exists = await self._bucket_exists()
        if not exists:
            raise RuntimeError(f"configured S3 bucket does not exist: {self._settings.bucket!r}")
        return S3Health(
            endpoint_url=self._settings.endpoint_url,
            bucket=self._settings.bucket,
        )

    async def execute(self, operation: Callable[[Minio], Result]) -> Result:
        """Run one complete synchronous SDK operation in a bounded worker thread."""

        if not callable(operation):
            raise ValueError("operation must be callable")
        async with self._lifecycle_lock:
            client = self._require_client()
            executor = self._require_executor()
            future = asyncio.get_running_loop().run_in_executor(
                executor,
                operation,
                client,
            )
        return await future

    async def close(self) -> None:
        async with self._lifecycle_lock:
            self._client = None
            executor, self._executor = self._executor, None
            http_client, self._http_client = self._http_client, None
            if executor is not None:
                try:
                    await _shutdown_executor(executor)
                finally:
                    if http_client is not None:
                        http_client.clear()
            elif http_client is not None:
                http_client.clear()

    async def __aenter__(self) -> S3Runtime:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def _require_client(self) -> Minio:
        if self._client is None:
            raise ObjectStoreUnavailable("object store is unavailable")
        return self._client

    def _require_executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            raise ObjectStoreUnavailable("object store is unavailable")
        return self._executor

    async def _bucket_exists(self) -> bool:
        try:
            return await self.execute(lambda client: client.bucket_exists(self._settings.bucket))
        except (MinioException, HTTPError) as error:
            raise ObjectStoreUnavailable("object store is unavailable") from error


async def _run_in_executor[ExecutorResult](
    executor: ThreadPoolExecutor,
    operation: Callable[[], ExecutorResult],
) -> ExecutorResult:
    future = asyncio.get_running_loop().run_in_executor(executor, operation)
    return await future


async def _shutdown_executor(executor: ThreadPoolExecutor) -> None:
    """Drain worker threads even if the coroutine waiting for shutdown is cancelled."""

    shutdown = asyncio.create_task(
        asyncio.to_thread(executor.shutdown, wait=True, cancel_futures=False)
    )
    cancellation_requested = False
    while not shutdown.done():
        try:
            await asyncio.shield(shutdown)
        except asyncio.CancelledError:
            cancellation_requested = True
    shutdown.result()
    if cancellation_requested:
        raise asyncio.CancelledError


async def _dispose(
    executor: ThreadPoolExecutor,
    http_client: urllib3.PoolManager,
) -> None:
    try:
        await _shutdown_executor(executor)
    finally:
        http_client.clear()


def _parse_endpoint_url(value: str) -> _ParsedEndpoint:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("S3 endpoint_url must be a non-empty URL without surrounding whitespace")

    parsed = urlsplit(value)
    _validate_endpoint_parts(parsed)
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("S3 endpoint_url contains an invalid port") from error
    if port is not None and port <= 0:
        raise ValueError("S3 endpoint_url contains an invalid port")

    return _ParsedEndpoint(
        authority=parsed.netloc,
        secure=parsed.scheme.lower() == "https",
    )


def _validate_endpoint_parts(parsed: SplitResult) -> None:
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("S3 endpoint_url scheme must be http or https")
    if parsed.hostname is None:
        raise ValueError("S3 endpoint_url must include a host")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("S3 endpoint_url must not include credentials")
    if parsed.path not in {"", "/"}:
        raise ValueError("S3 endpoint_url must not include a path")
    if parsed.query:
        raise ValueError("S3 endpoint_url must not include a query")
    if parsed.fragment:
        raise ValueError("S3 endpoint_url must not include a fragment")
