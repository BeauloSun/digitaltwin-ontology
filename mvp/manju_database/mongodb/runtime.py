"""Process-level lifecycle for the asynchronous MongoDB client."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from types import TracebackType
from typing import Any

from pymongo import AsyncMongoClient
from pymongo.asynchronous.collection import AsyncCollection

from manju_database.config import MongoSettings


@dataclass(frozen=True, slots=True)
class MongoHealth:
    """Successful readiness result for the configured MongoDB database."""

    database: str
    ok: float


class MongoRuntime:
    """Own exactly one explicitly verified client per process and event loop.

    Concrete document adapters may obtain a validated collection handle from this
    runtime. Backend application services must continue to depend on typed Ports,
    never on PyMongo collection or client objects.
    """

    def __init__(self, settings: MongoSettings) -> None:
        self._settings = settings
        self._lifecycle_lock = asyncio.Lock()
        self._client: AsyncMongoClient[dict[str, Any]] | None = None

    async def open(self) -> None:
        """Create the lazy PyMongo client and force a real server round trip."""

        async with self._lifecycle_lock:
            if self._client is not None:
                return

            client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
                self._settings.uri,
                connectTimeoutMS=_milliseconds(self._settings.connect_timeout_seconds),
                serverSelectionTimeoutMS=_milliseconds(
                    self._settings.server_selection_timeout_seconds
                ),
                timeoutMS=_milliseconds(self._settings.operation_timeout_seconds),
                maxPoolSize=self._settings.max_pool_size,
            )
            try:
                await self._ping(client)
            except BaseException:
                await client.close()
                raise

            self._client = client

    async def health(self) -> MongoHealth:
        """Verify that the configured database remains reachable."""

        async with self._lifecycle_lock:
            client = self._require_client()
            ok = await self._ping(client)
            return MongoHealth(database=self._settings.database, ok=ok)

    def collection(self, name: str) -> AsyncCollection[dict[str, Any]]:
        """Return one validated infrastructure-only collection handle."""

        client = self._require_client()
        collection_name = _collection_name(name)
        database = client.get_database(self._settings.database)
        return database.get_collection(collection_name)

    async def close(self) -> None:
        async with self._lifecycle_lock:
            client, self._client = self._client, None
            if client is not None:
                await client.close()

    async def __aenter__(self) -> MongoRuntime:
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def _require_client(self) -> AsyncMongoClient[dict[str, Any]]:
        if self._client is None:
            raise RuntimeError("MongoDB runtime is not open")
        return self._client

    async def _ping(self, client: AsyncMongoClient[dict[str, Any]]) -> float:
        database = client.get_database(self._settings.database)
        response = await database.command("ping")
        ok_value = response.get("ok")
        if isinstance(ok_value, bool) or not isinstance(ok_value, int | float) or ok_value != 1:
            raise RuntimeError("MongoDB readiness command returned an unexpected result")
        return float(ok_value)


def _milliseconds(seconds: float) -> int:
    milliseconds = (Decimal(str(seconds)) * 1000).to_integral_value(rounding=ROUND_CEILING)
    return max(1, int(milliseconds))


def _collection_name(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("MongoDB collection name must be a string")
    if not value or value != value.strip():
        raise ValueError("MongoDB collection name must be a non-empty trimmed string")
    if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise ValueError("MongoDB collection name must not contain Unicode surrogate code points")
    if "\x00" in value:
        raise ValueError("MongoDB collection name must not contain a null byte")
    if "$" in value:
        raise ValueError("MongoDB collection name must not contain '$'")
    if value.startswith(".") or value.endswith(".") or ".." in value:
        raise ValueError("MongoDB collection name contains an invalid dot sequence")
    if value.startswith("system."):
        raise ValueError("MongoDB system collections are not available through this runtime")
    return value
