from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

import httpx
import pytest

from manju_backend.adapters import (
    BoundedEmbeddingCache,
    OpenAICompatibleEmbeddingProvider,
    OpenAIEmbeddingSettings,
)
from manju_backend.ports import (
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    EmbeddingResult,
)


def test_openai_compatible_adapter_preserves_input_order_and_configuration() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {"object": "embedding", "index": 1, "embedding": [0.0, 1.0]},
                    {"object": "embedding", "index": 0, "embedding": [1.0, 0.0]},
                ],
                "model": "embed-v1",
                "usage": {"prompt_tokens": 2, "total_tokens": 2},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleEmbeddingProvider(
        OpenAIEmbeddingSettings(
            endpoint="https://embedding.example/v1/embeddings",
            api_key="secret",
            model="embed-v1",
            dimensions=2,
            batch_size=2,
        ),
        client=client,
    )

    result = asyncio.run(provider.embed(EmbeddingRequest(("first", "second"))))
    asyncio.run(client.aclose())

    assert result == EmbeddingResult("embed-v1", ((1.0, 0.0), (0.0, 1.0)))
    assert requests[0].headers["Authorization"] == "Bearer secret"
    assert json.loads(requests[0].content) == {
        "model": "embed-v1",
        "input": ["first", "second"],
        "dimensions": 2,
    }


def test_openai_compatible_adapter_maps_http_failure_to_stable_failure() -> None:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(503, json={"error": "provider unavailable"})
        )
    )
    provider = OpenAICompatibleEmbeddingProvider(
        OpenAIEmbeddingSettings(
            endpoint="https://embedding.example/v1/embeddings",
            model="embed-v1",
            dimensions=2,
        ),
        client=client,
    )

    with pytest.raises(EmbeddingProviderUnavailable) as raised:
        asyncio.run(provider.embed(EmbeddingRequest(("query",))))
    asyncio.run(client.aclose())

    assert raised.value.args == ("HTTPStatusError",)


def test_openai_compatible_adapter_maps_invalid_provider_data_to_stable_failure() -> None:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                200,
                json={"data": [{"index": 0, "embedding": [1.0]}]},
            )
        )
    )
    provider = OpenAICompatibleEmbeddingProvider(
        OpenAIEmbeddingSettings(
            endpoint="https://embedding.example/v1/embeddings",
            model="embed-v1",
            dimensions=2,
        ),
        client=client,
    )

    with pytest.raises(EmbeddingProviderUnavailable):
        asyncio.run(provider.embed(EmbeddingRequest(("query",))))
    asyncio.run(client.aclose())


@dataclass
class _Provider:
    calls: list[EmbeddingRequest] = field(default_factory=list)

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        self.calls.append(request)
        return EmbeddingResult(
            "embed-v1",
            tuple((float(index), 1.0) for index, _text in enumerate(request.texts)),
        )


def test_query_cache_keys_normalized_text_and_model_with_a_hard_bound() -> None:
    provider = _Provider()
    cache = BoundedEmbeddingCache(provider, model_version="embed-v1", max_entries=1)

    first = asyncio.run(cache.embed(EmbeddingRequest(("  Pump   Seven ",))))
    repeated = asyncio.run(cache.embed(EmbeddingRequest(("pump seven",))))
    asyncio.run(cache.embed(EmbeddingRequest(("valve",))))
    asyncio.run(cache.embed(EmbeddingRequest(("pump seven",))))

    assert first.embeddings == repeated.embeddings
    assert [call.texts for call in provider.calls] == [
        ("pump seven",),
        ("valve",),
        ("pump seven",),
    ]
