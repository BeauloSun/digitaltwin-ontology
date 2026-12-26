from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import httpx
import pytest

from manju_backend.mcp import ManjuApiClient, ManjuApiError


def _run(scenario: Callable[[], Awaitable[None]]) -> None:
    async def bounded() -> None:
        async with asyncio.timeout(10):
            await scenario()

    asyncio.run(bounded())


def test_api_client_maps_every_read_operation_and_preserves_query_values() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"path": request.url.path, "future_field": {"preserved": True}},
        )

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="https://api.example/root",
            bearer_token="test-token",
            transport=httpx.MockTransport(handler),
        ) as client:
            assert (await client.health())["future_field"] == {"preserved": True}
            await client.list_connection_type_structures()
            await client.list_connection_types(
                cursor="连接类型/+?&=",
                limit=6,
            )
            await client.list_connections(cursor="entity|kind|project", limit=17)
            await client.list_resources(
                resource_types=["entity", "topic"],
                statuses=["active", "future-status"],
                cursor="页 1/+?&=",
                limit=7,
            )
            await client.search_resources(
                query="泵 + &",
                resource_types=["project", "view"],
                scope_resource_id="scope.1",
                limit=8,
            )
            await client.get_resource("resource~1")
            await client.get_domain_graph("domain-1", limit=9)
            await client.get_topic("topic-1")
            await client.list_topic_entities(
                "topic-2",
                cursor="游标/+?&=",
                limit=11,
            )
            await client.get_entity("entity-1")
            await client.get_definition("definition-1")
            await client.get_definition("definition-2", version=4)
            await client.find_view_bindings(
                ["target-2", "target-1"],
                surface="detail",
            )

    _run(scenario)

    observed = [(request.url.path, request.url.params.multi_items()) for request in requests]
    assert observed == [
        ("/root/health", []),
        ("/root/api/v1/connection-type-structures", []),
        (
            "/root/api/v1/connection-types",
            [("cursor", "连接类型/+?&="), ("limit", "6")],
        ),
        ("/root/api/v1/connections", [("cursor", "entity|kind|project"), ("limit", "17")]),
        (
            "/root/api/v1/resources",
            [
                ("resource_type", "entity"),
                ("resource_type", "topic"),
                ("status", "active"),
                ("status", "future-status"),
                ("cursor", "页 1/+?&="),
                ("limit", "7"),
            ],
        ),
        (
            "/root/api/v1/search/resources",
            [
                ("q", "泵 + &"),
                ("resource_type", "project"),
                ("resource_type", "view"),
                ("scope_resource_id", "scope.1"),
                ("limit", "8"),
            ],
        ),
        ("/root/api/v1/resources/resource~1", []),
        ("/root/api/v1/domains/domain-1/graph", [("limit", "9")]),
        ("/root/api/v1/topics/topic-1", []),
        (
            "/root/api/v1/topics/topic-2/entities",
            [("cursor", "游标/+?&="), ("limit", "11")],
        ),
        ("/root/api/v1/entities/entity-1", []),
        ("/root/api/v1/definitions/definition-1", []),
        ("/root/api/v1/definitions/definition-2", [("version", "4")]),
        (
            "/root/api/v1/view-bindings",
            [
                ("target_resource_id", "target-2"),
                ("target_resource_id", "target-1"),
                ("surface", "detail"),
            ],
        ),
    ]
    assert all(request.headers["authorization"] == "Bearer test-token" for request in requests)
    assert all(request.headers["accept"] == "application/json" for request in requests)


def test_api_client_omits_optional_values_and_credentials_when_unset() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"items": []})

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="http://api.example",
            transport=httpx.MockTransport(handler),
        ) as client:
            await client.list_connection_types()
            await client.list_resources()
            await client.search_resources(query="pump")
            await client.list_topic_entities("topic-1")
            await client.get_definition("definition-1")

    _run(scenario)

    assert "authorization" not in requests[0].headers
    assert requests[0].url.params.multi_items() == [("limit", "50")]
    assert requests[1].url.params.multi_items() == [("limit", "50")]
    assert requests[2].url.params.multi_items() == [("q", "pump"), ("limit", "20")]
    assert requests[3].url.params.multi_items() == [("limit", "50")]
    assert requests[4].url.params.multi_items() == []


def test_api_client_safely_encodes_path_segments() -> None:
    raw_paths: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        raw_paths.append(request.url.raw_path)
        return httpx.Response(200, json={})

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="http://api.example/prefix",
            transport=httpx.MockTransport(handler),
        ) as client:
            await client.get_resource("../secret")
            await client.get_resource("..")

    _run(scenario)

    assert raw_paths == [
        b"/prefix/api/v1/resources/..%2Fsecret",
        b"/prefix/api/v1/resources/%2E%2E",
    ]


def test_api_client_preserves_standard_error_envelope() -> None:
    payload = {
        "error": {
            "code": "validation_error",
            "message": "Request validation failed.",
            "details": {
                "fields": [{"location": ["query", "limit"], "message": "Invalid", "type": "ge"}]
            },
        }
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json=payload)

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="http://api.example",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(ManjuApiError) as raised:
                await client.health()

        error = raised.value
        assert error.code == "validation_error"
        assert error.message == "Request validation failed."
        assert error.details == payload["error"]["details"]
        assert error.status_code == 422

    _run(scenario)


@pytest.mark.parametrize(
    ("response", "expected_code", "expected_message"),
    [
        (
            httpx.Response(502, text="proxy leaked secret@internal.example"),
            "upstream_error",
            "The Manju API request could not be completed.",
        ),
        (
            httpx.Response(200, text="not-json secret@internal.example"),
            "invalid_api_response",
            "The Manju API returned an invalid response.",
        ),
        (
            httpx.Response(200, json=["not", "an", "object"]),
            "invalid_api_response",
            "The Manju API returned an invalid response.",
        ),
        (
            httpx.Response(
                500,
                json={
                    "error": {
                        "code": "unsafe",
                        "message": "secret@internal.example",
                        "details": [],
                    }
                },
            ),
            "upstream_error",
            "The Manju API request could not be completed.",
        ),
    ],
)
def test_api_client_sanitizes_malformed_upstream_responses(
    response: httpx.Response,
    expected_code: str,
    expected_message: str,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return response

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="http://api.example",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(ManjuApiError) as raised:
                await client.health()

        error = raised.value
        assert error.code == expected_code
        assert error.message == expected_message
        assert error.details == {}
        assert "secret" not in str(error)
        assert "internal.example" not in str(error)

    _run(scenario)


@pytest.mark.parametrize(
    ("exception_type", "expected_code", "expected_message"),
    [
        (httpx.ConnectError, "api_unavailable", "The Manju API is unavailable."),
        (httpx.ReadTimeout, "api_timeout", "The Manju API request timed out."),
    ],
)
def test_api_client_sanitizes_transport_failures(
    exception_type: type[httpx.RequestError],
    expected_code: str,
    expected_message: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exception_type(
            "http://user:secret@internal.example/private",
            request=request,
        )

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="http://api.example",
            transport=httpx.MockTransport(handler),
        ) as client:
            with pytest.raises(ManjuApiError) as raised:
                await client.health()

        error = raised.value
        assert error.code == expected_code
        assert error.message == expected_message
        assert error.details == {}
        assert error.status_code is None
        assert "secret" not in str(error)
        assert "internal.example" not in str(error)

    _run(scenario)


@pytest.mark.parametrize(
    "base_url",
    [
        "",
        "api.example",
        "ftp://api.example",
        "http://user:secret@api.example",
        "http://api.example?token=secret",
        "http://api.example#fragment",
        " http://api.example",
    ],
)
def test_api_client_rejects_unsafe_base_urls(base_url: str) -> None:
    with pytest.raises(ValueError):
        ManjuApiClient(base_url=base_url)


def test_api_client_never_sends_bearer_token_over_remote_plaintext_http() -> None:
    with pytest.raises(ValueError, match="HTTPS or a loopback"):
        ManjuApiClient(
            base_url="http://api.example",
            bearer_token="secret",
        )

    async def scenario() -> None:
        async with ManjuApiClient(
            base_url="http://127.0.0.1:8000",
            bearer_token="local-secret",
            transport=httpx.MockTransport(
                lambda _request: httpx.Response(200, json={"status": "ok"})
            ),
        ) as client:
            assert await client.health() == {"status": "ok"}

    _run(scenario)
