from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette

from manju_backend.api import create_app as create_api_app
from manju_backend.application import (
    ApplicationServices,
    ConnectionTypeCatalogItem,
    ConnectionTypeCatalogPage,
    ConnectionTypeListInput,
    DefinitionDetail,
)
from manju_backend.application.dto import ResourceListInput
from manju_backend.mcp import (
    ManjuApiClient,
    McpConfigurationError,
    McpHttpSettings,
    create_http_app,
    load_mcp_http_settings,
)
from manju_backend.ports import (
    ConnectionDirectionality,
    ConnectionTypeSpec,
    DefinitionRef,
    DefinitionSnapshot,
    DefinitionVersionSnapshot,
    ResourceId,
    ResourcePage,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
)

_API_GET_TO_MCP_TOOL = {
    "health": "health",
    "list_resources": "list_resources",
    "find_resources": "search_resources",
    "get_resource": "get_resource",
    "get_domain_graph": "get_domain_graph",
    "list_connection_type_structures": "list_connection_type_structures",
    "list_connection_types": "list_connection_types",
    "list_connections": "list_connections",
    "get_topic": "get_topic",
    "list_topic_entities": "list_topic_entities",
    "get_entity": "get_entity",
    "get_definition": "get_definition",
    "find_view_bindings": "find_view_bindings",
}
_TOOL_NAMES = set(_API_GET_TO_MCP_TOOL.values())


def _run(scenario: Callable[[], Awaitable[None]]) -> None:
    async def bounded() -> None:
        async with asyncio.timeout(15):
            await scenario()

    asyncio.run(bounded())


@asynccontextmanager
async def _open_mcp_session(
    app: Starlette,
    *,
    base_url: str = "http://127.0.0.1",
) -> AsyncIterator[ClientSession]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=base_url,
        ) as wire_client:
            async with streamable_http_client(
                f"{base_url}/mcp",
                http_client=wire_client,
                terminate_on_close=False,
            ) as (read_stream, write_stream, _get_session_id):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session


@dataclass
class _ApiClientFactory:
    transport: httpx.AsyncBaseTransport
    entered: int = 0
    exited: int = 0

    @asynccontextmanager
    async def open(self, settings: McpHttpSettings) -> AsyncIterator[ManjuApiClient]:
        self.entered += 1
        try:
            async with ManjuApiClient(
                base_url=settings.api_base_url,
                timeout=settings.api_timeout_seconds,
                bearer_token=settings.api_bearer_token,
                transport=self.transport,
            ) as client:
                yield client
        finally:
            self.exited += 1


def _connection_type_detail() -> DefinitionDetail:
    resource = ResourceSnapshot(
        resource_id=ResourceId("connection-type-member"),
        resource_type=ResourceType("connection_type"),
        name="Member of",
        description="Customer-selectable membership",
        status=ResourceStatus("active"),
        source_version=2,
    )
    ref = DefinitionRef(resource.resource_id, 1)
    return DefinitionDetail(
        definition=DefinitionSnapshot(resource, ref),
        version=DefinitionVersionSnapshot(
            ref=ref,
            resource_type=ResourceType("connection_type"),
            spec=ConnectionTypeSpec(
                directionality=ConnectionDirectionality.DIRECTED,
                allowed_source_types=frozenset({ResourceType("entity")}),
                allowed_target_types=frozenset({ResourceType("project")}),
            ),
        ),
    )


@dataclass
class _FakeApiServices(ApplicationServices):
    calls: list[tuple[str, object]] = field(default_factory=list)

    async def list_resources(self, request: ResourceListInput) -> ResourcePage:
        self.calls.append(("list_resources", request))
        return ResourcePage(
            items=(
                ResourceSnapshot(
                    resource_id=ResourceId("entity-1"),
                    resource_type=ResourceType("entity"),
                    name="Primary pump",
                    description="Cooling loop pump",
                    status=ResourceStatus("active"),
                    source_version=3,
                ),
            ),
            next_cursor="next-page",
        )

    async def list_connection_types(
        self,
        request: ConnectionTypeListInput,
    ) -> ConnectionTypeCatalogPage:
        self.calls.append(("list_connection_types", request))
        return ConnectionTypeCatalogPage(
            items=(
                ConnectionTypeCatalogItem(
                    detail=_connection_type_detail(),
                    system_managed=False,
                    selectable=True,
                ),
            ),
            next_cursor="next-connection-type-page",
        )

    async def get_definition(
        self,
        resource_id: ResourceId,
        *,
        version: int | None = None,
    ) -> DefinitionDetail:
        self.calls.append(("get_definition", (resource_id, version)))
        return _connection_type_detail()


@dataclass
class _ApiComposition:
    services: _FakeApiServices
    entered: int = 0
    exited: int = 0

    @asynccontextmanager
    async def open(self) -> AsyncIterator[Any]:
        self.entered += 1
        try:
            yield self.services
        finally:
            self.exited += 1


def test_mcp_http_settings_define_two_independent_http_boundaries() -> None:
    settings = load_mcp_http_settings(environ={})

    assert settings == McpHttpSettings()
    assert settings.endpoint == "http://127.0.0.1:8001/mcp"
    assert settings.api_base_url == "http://127.0.0.1:8000"
    assert settings.api_timeout_seconds == 30.0
    assert settings.api_bearer_token is None

    custom = load_mcp_http_settings(
        environ={
            "MANJU_MCP_HOST": "0.0.0.0",
            "MANJU_MCP_PORT": "9000",
            "MANJU_MCP_PATH": "/custom-mcp",
            "MANJU_MCP_ALLOW_REMOTE": "true",
            "MANJU_MCP_ALLOWED_HOSTS": "mcp.example,mcp.example:9000",
            "MANJU_MCP_ALLOWED_ORIGINS": "https://codex.example",
            "MANJU_API_BASE_URL": "https://api.example/manju",
            "MANJU_API_TIMEOUT_SECONDS": "2.5",
            "MANJU_API_BEARER_TOKEN": "top-secret-token",
        }
    )
    assert custom.endpoint == "http://0.0.0.0:9000/custom-mcp"
    assert custom.api_base_url == "https://api.example/manju"
    assert custom.api_timeout_seconds == 2.5
    assert custom.api_bearer_token == "top-secret-token"
    assert custom.allowed_hosts == ("mcp.example", "mcp.example:9000")
    assert custom.allowed_origins == ("https://codex.example",)
    assert "top-secret-token" not in repr(custom)


def test_every_public_get_api_operation_has_an_explicit_mcp_tool_mapping() -> None:
    schema = create_api_app().openapi()
    get_operation_ids = {
        operation["operationId"]
        for path_item in schema["paths"].values()
        if "get" in path_item
        for operation in (path_item["get"],)
    }

    assert get_operation_ids == set(_API_GET_TO_MCP_TOOL)
    assert set(_API_GET_TO_MCP_TOOL.values()) == _TOOL_NAMES


@pytest.mark.parametrize(
    ("environ", "message"),
    [
        ({"MANJU_MCP_HOST": "0.0.0.0"}, "non-loopback"),
        (
            {"MANJU_MCP_HOST": "0.0.0.0", "MANJU_MCP_ALLOW_REMOTE": "true"},
            "MANJU_MCP_ALLOWED_HOSTS",
        ),
        ({"MANJU_API_BASE_URL": "postgresql://db/manju"}, "HTTP"),
        ({"MANJU_API_BASE_URL": "http://user:secret@api.example"}, "credentials"),
        ({"MANJU_API_BASE_URL": "http://api.example?token=x"}, "query or fragment"),
        ({"MANJU_API_TIMEOUT_SECONDS": "0"}, "positive finite"),
        ({"MANJU_API_TIMEOUT_SECONDS": "nan"}, "positive finite"),
        (
            {
                "MANJU_API_BASE_URL": "http://api.example",
                "MANJU_API_BEARER_TOKEN": "secret",
            },
            "HTTPS or a loopback",
        ),
    ],
)
def test_mcp_http_settings_reject_unsafe_gateway_configuration(
    environ: dict[str, str],
    message: str,
) -> None:
    with pytest.raises(McpConfigurationError, match=message):
        load_mcp_http_settings(environ=environ)


def test_remote_listener_uses_explicit_public_host_allowlist() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok"})

    async def scenario() -> None:
        settings = McpHttpSettings(
            host="0.0.0.0",
            allow_remote=True,
            allowed_hosts=("mcp.example",),
            allowed_origins=("https://codex.example",),
        )
        factory = _ApiClientFactory(httpx.MockTransport(handler))
        gateway = create_http_app(settings=settings, api_client_factory=factory.open)

        async with _open_mcp_session(gateway, base_url="http://mcp.example") as session:
            result = await session.call_tool("health", arguments={})

        assert result.isError is False
        assert result.structuredContent == {"status": "ok"}

    _run(scenario)


def test_streamable_http_reaches_application_services_only_through_fastapi() -> None:
    async def scenario() -> None:
        services = _FakeApiServices()
        composition = _ApiComposition(services)
        api_app = create_api_app(composition_factory=composition.open)
        api_client_entered = 0
        api_client_exited = 0

        @asynccontextmanager
        async def open_api_client(
            settings: McpHttpSettings,
        ) -> AsyncIterator[ManjuApiClient]:
            nonlocal api_client_entered, api_client_exited
            api_client_entered += 1
            try:
                async with api_app.router.lifespan_context(api_app):
                    async with ManjuApiClient(
                        base_url=settings.api_base_url,
                        transport=httpx.ASGITransport(
                            app=api_app,
                            raise_app_exceptions=False,
                        ),
                    ) as client:
                        yield client
            finally:
                api_client_exited += 1

        gateway = create_http_app(
            settings=McpHttpSettings(api_base_url="http://manju-api.test"),
            api_client_factory=open_api_client,
        )

        async with _open_mcp_session(gateway) as session:
            tools = await session.list_tools()
            result = await session.call_tool(
                "list_resources",
                arguments={
                    "resource_types": ["entity"],
                    "statuses": ["active"],
                    "limit": 10,
                },
            )
            structures = await session.call_tool(
                "list_connection_type_structures",
                arguments={},
            )
            connection_types = await session.call_tool(
                "list_connection_types",
                arguments={"cursor": "connection-type-page", "limit": 12},
            )
            connection_type_definition = await session.call_tool(
                "get_definition",
                arguments={"definition_resource_id": "connection-type-member"},
            )
            api_validated = await session.call_tool(
                "search_resources",
                arguments={"query": "   "},
            )
            invalid_limit = await session.call_tool(
                "list_resources",
                arguments={"limit": 0},
            )
            invalid_connection_type_limit = await session.call_tool(
                "list_connection_types",
                arguments={"limit": 0},
            )

            assert api_client_entered == 1
            assert api_client_exited == 0
            assert composition.entered == 1
            assert composition.exited == 0

        assert api_client_exited == 1
        assert composition.exited == 1
        assert {tool.name for tool in tools.tools} == _TOOL_NAMES
        assert all(tool.annotations and tool.annotations.readOnlyHint for tool in tools.tools)
        assert all(
            tool.annotations and tool.annotations.destructiveHint is False for tool in tools.tools
        )
        assert result.isError is False
        assert result.structuredContent == {
            "items": [
                {
                    "resource_id": "entity-1",
                    "resource_type": "entity",
                    "name": "Primary pump",
                    "description": "Cooling loop pump",
                    "status": "active",
                    "source_version": 3,
                }
            ],
            "next_cursor": "next-page",
        }

        assert [operation for operation, _request in services.calls] == [
            "list_resources",
            "list_connection_types",
            "get_definition",
        ]
        resource_request = services.calls[0][1]
        assert isinstance(resource_request, ResourceListInput)
        assert resource_request.resource_types == frozenset({ResourceType("entity")})
        assert resource_request.statuses == frozenset({ResourceStatus("active")})
        assert resource_request.limit == 10
        connection_type_request = services.calls[1][1]
        assert isinstance(connection_type_request, ConnectionTypeListInput)
        assert connection_type_request.cursor == "connection-type-page"
        assert connection_type_request.limit == 12
        assert services.calls[2][1] == (ResourceId("connection-type-member"), None)

        assert structures.isError is False
        assert structures.structuredContent is not None
        assert len(structures.structuredContent["items"]) == 15
        assert set(structures.structuredContent["items"][0]) == {
            "structure_key",
            "directionality",
            "allowed_source_types",
            "allowed_target_types",
        }
        assert connection_types.isError is False
        assert connection_types.structuredContent is not None
        connection_type = connection_types.structuredContent["items"][0]
        assert connection_type["system_managed"] is False
        assert connection_type["selectable"] is True
        assert connection_type["spec"]["structure_key"] == "directed_entity_to_project"
        assert connection_types.structuredContent["next_cursor"] == "next-connection-type-page"
        assert connection_type_definition.isError is False
        assert connection_type_definition.structuredContent is not None
        assert (
            connection_type_definition.structuredContent["spec"]["structure_key"]
            == "directed_entity_to_project"
        )

        assert api_validated.isError
        assert api_validated.structuredContent is not None
        assert api_validated.structuredContent["error"]["code"] == "invalid_request"
        assert api_validated.structuredContent["error"]["details"] == {}
        assert invalid_limit.isError
        assert invalid_limit.structuredContent is not None
        assert invalid_limit.structuredContent["error"]["code"] == "validation_error"
        assert invalid_limit.structuredContent["error"]["details"]["fields"]
        assert invalid_connection_type_limit.isError
        assert invalid_connection_type_limit.structuredContent is not None
        assert (
            invalid_connection_type_limit.structuredContent["error"]["code"] == "validation_error"
        )
        assert invalid_connection_type_limit.structuredContent["error"]["details"]["fields"]

        list_tool = next(tool for tool in tools.tools if tool.name == "list_resources")
        list_properties = list_tool.inputSchema["properties"]
        assert "enum" not in list_properties["resource_types"]["anyOf"][0]["items"]
        assert "minimum" not in list_properties["limit"]
        assert "maximum" not in list_properties["limit"]
        connection_type_tool = next(
            tool for tool in tools.tools if tool.name == "list_connection_types"
        )
        connection_type_limit = connection_type_tool.inputSchema["properties"]["limit"]
        assert "minimum" not in connection_type_limit
        assert "maximum" not in connection_type_limit

    _run(scenario)


def test_all_mcp_tools_map_to_the_versioned_http_api() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "path": request.url.path,
                "future_field": "preserved",
            },
        )

    async def scenario() -> None:
        factory = _ApiClientFactory(httpx.MockTransport(handler))
        gateway = create_http_app(
            settings=McpHttpSettings(api_base_url="http://manju-api.test/base"),
            api_client_factory=factory.open,
        )

        async with _open_mcp_session(gateway) as session:
            calls = [
                ("health", {}),
                ("list_connection_type_structures", {}),
                (
                    "list_connection_types",
                    {"cursor": "connection-type-cursor", "limit": 4},
                ),
                ("list_connections", {"cursor": "entity|kind|project", "limit": 17}),
                (
                    "list_resources",
                    {
                        "resource_types": ["entity", "topic"],
                        "statuses": ["active"],
                        "cursor": "cursor-1",
                        "limit": 5,
                    },
                ),
                (
                    "search_resources",
                    {
                        "query": "pump",
                        "resource_types": ["entity"],
                        "scope_resource_id": "project-1",
                        "limit": 6,
                    },
                ),
                ("get_resource", {"resource_id": "resource-1"}),
                ("get_domain_graph", {"root_resource_id": "project-1", "limit": 7}),
                ("get_topic", {"topic_resource_id": "topic-1"}),
                (
                    "list_topic_entities",
                    {"topic_resource_id": "topic-1", "cursor": "cursor-2", "limit": 8},
                ),
                ("get_entity", {"entity_resource_id": "entity-1"}),
                (
                    "get_definition",
                    {"definition_resource_id": "definition-1", "version": 3},
                ),
                (
                    "find_view_bindings",
                    {"target_resource_ids": ["target-2", "target-1"], "surface": "list"},
                ),
            ]
            results = [
                await session.call_tool(tool_name, arguments=arguments)
                for tool_name, arguments in calls
            ]

            assert factory.entered == 1
            assert factory.exited == 0

        assert factory.exited == 1
        assert all(result.isError is False for result in results)
        assert all(
            result.structuredContent is not None
            and result.structuredContent["future_field"] == "preserved"
            for result in results
        )

    _run(scenario)

    assert [request.url.path for request in requests] == [
        "/base/health",
        "/base/api/v1/connection-type-structures",
        "/base/api/v1/connection-types",
        "/base/api/v1/connections",
        "/base/api/v1/resources",
        "/base/api/v1/search/resources",
        "/base/api/v1/resources/resource-1",
        "/base/api/v1/domains/project-1/graph",
        "/base/api/v1/topics/topic-1",
        "/base/api/v1/topics/topic-1/entities",
        "/base/api/v1/entities/entity-1",
        "/base/api/v1/definitions/definition-1",
        "/base/api/v1/view-bindings",
    ]
    assert requests[2].url.params.multi_items() == [
        ("cursor", "connection-type-cursor"),
        ("limit", "4"),
    ]
    assert requests[-1].url.params.multi_items() == [
        ("target_resource_id", "target-2"),
        ("target_resource_id", "target-1"),
        ("surface", "list"),
    ]


def test_mcp_maps_api_errors_and_sanitizes_invalid_or_unexpected_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        resource_id = request.url.path.rsplit("/", maxsplit=1)[-1]
        if resource_id == "missing-resource":
            return httpx.Response(
                404,
                json={
                    "error": {
                        "code": "resource_not_found",
                        "message": "Resource was not found.",
                        "details": {
                            "resource_id": "missing-resource",
                            "kind": "Resource",
                        },
                    }
                },
            )
        if resource_id == "malformed-upstream":
            return httpx.Response(
                502,
                text="postgresql://user:secret@internal.example/manju",
            )
        raise RuntimeError("postgresql://user:secret@internal.example/manju")

    async def scenario() -> None:
        factory = _ApiClientFactory(httpx.MockTransport(handler))
        gateway = create_http_app(api_client_factory=factory.open)

        async with _open_mcp_session(gateway) as session:
            missing = await session.call_tool(
                "get_resource",
                arguments={"resource_id": "missing-resource"},
            )
            malformed = await session.call_tool(
                "get_resource",
                arguments={"resource_id": "malformed-upstream"},
            )
            unexpected = await session.call_tool(
                "get_resource",
                arguments={"resource_id": "unexpected-upstream"},
            )

        assert missing.isError
        assert missing.structuredContent == {
            "error": {
                "code": "resource_not_found",
                "message": "Resource was not found.",
                "details": {
                    "resource_id": "missing-resource",
                    "kind": "Resource",
                },
            }
        }

        assert malformed.isError
        assert malformed.structuredContent == {
            "error": {
                "code": "upstream_error",
                "message": "The Manju API request could not be completed.",
                "details": {},
            }
        }
        assert unexpected.isError
        assert unexpected.structuredContent == {
            "error": {
                "code": "internal_error",
                "message": "The request could not be completed.",
                "details": {},
            }
        }
        for result in (malformed, unexpected):
            assert "secret" not in str(result.content)
            assert "internal.example" not in str(result.content)

    _run(scenario)
