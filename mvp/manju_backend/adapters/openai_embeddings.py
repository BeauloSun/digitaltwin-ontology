"""OpenAI-compatible HTTP adapter for the storage-neutral Embedding Port."""

from __future__ import annotations

import asyncio
import math
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any
from urllib.parse import urlparse

import httpx

from manju_backend.ports.embedding_provider import (
    EmbeddingProvider,
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    EmbeddingResult,
)
from manju_backend.ports.usage_meter import UsageEvent, UsageMeter, UsageOutcome

from .provider_usage import provider_name_for, usage_counts

EMBEDDING_USE_CASE = "resource_embedding"


@dataclass(frozen=True, slots=True)
class OpenAIEmbeddingSettings:
    endpoint: str
    model: str
    dimensions: int
    api_key: str | None = field(default=None, repr=False)
    timeout_seconds: float = 10.0
    batch_size: int = 64

    def __post_init__(self) -> None:
        parsed = urlparse(self.endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("endpoint must be an absolute HTTP(S) URL")
        if not self.model.strip():
            raise ValueError("model must not be blank")
        if not 1 <= self.dimensions <= 4_096:
            raise ValueError("dimensions must be between 1 and 4096")
        if self.api_key is not None and not self.api_key.strip():
            raise ValueError("api_key must be None or a non-blank string")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, int | float)
            or self.timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be a positive number")
        if (
            isinstance(self.batch_size, bool)
            or not isinstance(self.batch_size, int)
            or self.batch_size <= 0
        ):
            raise ValueError("batch_size must be a positive integer")


class OpenAICompatibleEmbeddingProvider(EmbeddingProvider):
    """Call a configured ``/v1/embeddings``-compatible endpoint."""

    def __init__(
        self,
        settings: OpenAIEmbeddingSettings,
        *,
        client: httpx.AsyncClient | None = None,
        usage_meter: UsageMeter | None = None,
    ) -> None:
        if not isinstance(settings, OpenAIEmbeddingSettings):
            raise ValueError("settings must be OpenAIEmbeddingSettings")
        self.settings = settings
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=settings.timeout_seconds)
        self._usage_meter = usage_meter
        self._provider_name = provider_name_for(settings.endpoint)

    async def __aenter__(self) -> OpenAICompatibleEmbeddingProvider:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        if not isinstance(request, EmbeddingRequest):
            raise ValueError("request must be an EmbeddingRequest")
        if len(request.texts) > self.settings.batch_size:
            raise ValueError(
                f"embedding batch exceeds configured limit {self.settings.batch_size}"
            )

        headers = {"Content-Type": "application/json"}
        if self.settings.api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        started = time.perf_counter()
        payload: Any = None
        try:
            response = await self._client.post(
                self.settings.endpoint,
                headers=headers,
                json={
                    "model": self.settings.model,
                    "input": list(request.texts),
                    "dimensions": self.settings.dimensions,
                },
            )
            response.raise_for_status()
            payload = response.json()
            embeddings = _parse_embeddings(
                payload,
                count=len(request.texts),
                dimensions=self.settings.dimensions,
            )
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
            self._record(
                started,
                items=len(request.texts),
                outcome=UsageOutcome.ERROR,
                # A class name only; provider bodies can carry deployment detail.
                detail=type(error).__name__,
                payload=payload,
            )
            # Provider bodies can include deployment details.  The Port exposes a
            # stable failure without preserving transport diagnostics in user data.
            raise EmbeddingProviderUnavailable(type(error).__name__) from error

        self._record(
            started,
            items=len(request.texts),
            outcome=UsageOutcome.OK,
            detail=None,
            payload=payload,
        )
        return EmbeddingResult(
            model_version=self.settings.model,
            embeddings=embeddings,
        )

    def _record(
        self,
        started: float,
        *,
        items: int,
        outcome: UsageOutcome,
        detail: str | None,
        payload: Any,
    ) -> None:
        if self._usage_meter is None:
            return
        counts = usage_counts(payload)
        try:
            self._usage_meter.record(
                UsageEvent(
                    use_case=EMBEDDING_USE_CASE,
                    provider=self._provider_name,
                    model=self.settings.model,
                    outcome=outcome,
                    latency_ms=(time.perf_counter() - started) * 1_000.0,
                    input_tokens=counts.input_tokens,
                    cached_input_tokens=counts.cached_input_tokens,
                    output_tokens=counts.output_tokens,
                    items=items,
                    detail=detail,
                )
            )
        except Exception:
            # A meter must never turn a served batch into a failed one.
            return


class BoundedEmbeddingCache(EmbeddingProvider):
    """A small process-local LRU cache for normalized query embeddings."""

    def __init__(
        self,
        provider: EmbeddingProvider,
        *,
        model_version: str,
        max_entries: int = 256,
    ) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be blank")
        if isinstance(max_entries, bool) or not isinstance(max_entries, int) or max_entries <= 0:
            raise ValueError("max_entries must be a positive integer")
        self._provider = provider
        self._model_version = model_version
        self._max_entries = max_entries
        self._values: OrderedDict[tuple[str, str], tuple[float, ...]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        if not isinstance(request, EmbeddingRequest):
            raise ValueError("request must be an EmbeddingRequest")
        normalized = tuple(_normalize_query(text) for text in request.texts)
        keys = tuple((self._model_version, text) for text in normalized)
        found: dict[tuple[str, str], tuple[float, ...]] = {}
        async with self._lock:
            for key in keys:
                value = self._values.get(key)
                if value is not None:
                    self._values.move_to_end(key)
                    found[key] = value

        missing_keys = tuple(dict.fromkeys(key for key in keys if key not in found))
        if missing_keys:
            result = await self._provider.embed(
                EmbeddingRequest(tuple(key[1] for key in missing_keys))
            )
            if result.model_version != self._model_version:
                raise EmbeddingProviderUnavailable("unexpected_model_version")
            if len(result.embeddings) != len(missing_keys):
                raise EmbeddingProviderUnavailable("unexpected_embedding_count")
            async with self._lock:
                for key, embedding in zip(missing_keys, result.embeddings, strict=True):
                    self._values[key] = embedding
                    self._values.move_to_end(key)
                    found[key] = embedding
                while len(self._values) > self._max_entries:
                    self._values.popitem(last=False)

        return EmbeddingResult(
            model_version=self._model_version,
            embeddings=tuple(found[key] for key in keys),
        )


def _normalize_query(text: str) -> str:
    return " ".join(text.split()).casefold()


def _parse_embeddings(
    payload: Any,
    *,
    count: int,
    dimensions: int,
) -> tuple[tuple[float, ...], ...]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("embedding response must contain a data list")
    ordered: list[tuple[float, ...] | None] = [None] * count
    for item in payload["data"]:
        if not isinstance(item, dict):
            raise ValueError("embedding data items must be objects")
        index = item.get("index")
        raw_embedding = item.get("embedding")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < count:
            raise ValueError("embedding response contains an invalid index")
        if ordered[index] is not None:
            raise ValueError("embedding response contains duplicate indices")
        if not isinstance(raw_embedding, list) or len(raw_embedding) != dimensions:
            raise ValueError("embedding response has unexpected dimensions")
        embedding = tuple(float(value) for value in raw_embedding)
        if any(not math.isfinite(value) for value in embedding):
            raise ValueError("embedding response contains non-finite values")
        ordered[index] = embedding
    if any(value is None for value in ordered):
        raise ValueError("embedding response is incomplete")
    return tuple(value for value in ordered if value is not None)
