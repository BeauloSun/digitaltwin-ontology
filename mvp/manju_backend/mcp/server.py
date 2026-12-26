"""Read-only Manju MCP gateway served over Streamable HTTP."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from starlette.applications import Starlette
from starlette.routing import Mount

from .client import ManjuApiClient, ManjuApiError
from .config import McpHttpSettings, load_mcp_http_settings

_LOGGER = logging.getLogger(__name__)
_INTERNAL_ERROR_MESSAGE = "The request could not be completed."
_READ_ONLY_TOOL = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    openWorldHint=False,
)
_SERVER_INSTRUCTIONS = """
Use these read-only tools to discover and inspect authoritative Manju Resources.
Start with search_resources or list_resources, then use the returned resource_id
with a type-specific detail or graph tool. Pagination cursors are opaque and must
be passed back unchanged. Use list_connection_types to resolve ConnectionType
metadata and selectability, and list_connection_type_structures to inspect the
platform-governed endpoint signatures. All data, validation, authorization, and
audit behavior come from the versioned Manju HTTP API; this gateway never accesses
databases.
""".strip()

type JsonObject = dict[str, Any]


class ApiClientFactory(Protocol):
    def __call__(
        self,
        settings: McpHttpSettings,
    ) -> AbstractAsyncContextManager[ManjuApiClient]: ...


@dataclass(slots=True)
class _ApiClientSlot:
    client: ManjuApiClient | None = None

    def get(self) -> ManjuApiClient:
        if self.client is None:
            raise RuntimeError("MCP application lifespan has not started")
        return self.client


def create_server(
    *,
    client: ManjuApiClient,
    settings: McpHttpSettings | None = None,
) -> FastMCP:
    """Build an MCP protocol server around an already-open Manju API client."""

    selected_settings = settings or load_mcp_http_settings()
    return _create_server(settings=selected_settings, get_client=lambda: client)


def create_http_app(
    *,
    settings: McpHttpSettings | None = None,
    api_client_factory: ApiClientFactory | None = None,
) -> Starlette:
    """Create the ASGI gateway with one shared outbound HTTP client."""

    selected_settings = settings or load_mcp_http_settings()
    selected_factory = api_client_factory or _default_api_client_factory
    client_slot = _ApiClientSlot()
    server = _create_server(settings=selected_settings, get_client=client_slot.get)
    protocol_app = server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with selected_factory(selected_settings) as client:
            client_slot.client = client
            try:
                async with server.session_manager.run():
                    yield
            finally:
                client_slot.client = None

    return Starlette(
        routes=[Mount("/", app=protocol_app)],
        lifespan=lifespan,
    )


def _create_server(
    *,
    settings: McpHttpSettings,
    get_client: Callable[[], ManjuApiClient],
) -> FastMCP:
    server = FastMCP(
        name="Manju",
        instructions=_SERVER_INSTRUCTIONS,
        host=settings.host,
        port=settings.port,
        streamable_http_path=settings.path,
        stateless_http=True,
        json_response=True,
        log_level=settings.log_level,
        transport_security=_transport_security(settings),
    )
    _register_tools(server, get_client=get_client)
    return server


def _register_tools(
    server: FastMCP,
    *,
    get_client: Callable[[], ManjuApiClient],
) -> None:
    @server.tool(annotations=_READ_ONLY_TOOL)
    async def health() -> CallToolResult:
        """Confirm that the versioned Manju HTTP API is ready."""

        return await _invoke("health", lambda: get_client().health())

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def list_connection_type_structures() -> CallToolResult:
        """List API-governed endpoint signatures available to new ConnectionTypes."""

        return await _invoke(
            "list_connection_type_structures",
            lambda: get_client().list_connection_type_structures(),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def list_connection_types(
        cursor: str | None = None,
        limit: int = 50,
    ) -> CallToolResult:
        """List active ConnectionTypes with system-managed and selectable flags."""

        return await _invoke(
            "list_connection_types",
            lambda: get_client().list_connection_types(
                cursor=cursor,
                limit=limit,
            ),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def list_connections(
        cursor: str | None = None,
        limit: int = 50,
    ) -> CallToolResult:
        """List active Connection keys in the workspace with cursor pagination."""

        return await _invoke(
            "list_connections",
            lambda: get_client().list_connections(cursor=cursor, limit=limit),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def list_resources(
        resource_types: list[str] | None = None,
        statuses: list[str] | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CallToolResult:
        """List authoritative Resources with optional type filters and cursor pagination."""

        return await _invoke(
            "list_resources",
            lambda: get_client().list_resources(
                resource_types=resource_types,
                statuses=statuses,
                cursor=cursor,
                limit=limit,
            ),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def search_resources(
        query: str,
        resource_types: list[str] | None = None,
        scope_resource_id: str | None = None,
        limit: int = 20,
    ) -> CallToolResult:
        """Find Resources by exact, lexical, or semantic match within an optional Domain."""

        return await _invoke(
            "search_resources",
            lambda: get_client().search_resources(
                query=query,
                resource_types=resource_types,
                scope_resource_id=scope_resource_id,
                limit=limit,
            ),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def get_resource(resource_id: str) -> CallToolResult:
        """Read current authoritative metadata for one Resource."""

        return await _invoke(
            "get_resource",
            lambda: get_client().get_resource(resource_id=resource_id),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def get_domain_graph(
        root_resource_id: str,
        limit: int = 100,
    ) -> CallToolResult:
        """Read a bounded, authoritative one-hop Connection graph around a Domain."""

        return await _invoke(
            "get_domain_graph",
            lambda: get_client().get_domain_graph(
                root_resource_id=root_resource_id,
                limit=limit,
            ),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def get_topic(topic_resource_id: str) -> CallToolResult:
        """Read Topic metadata and the exact TopicTemplate reference it uses."""

        return await _invoke(
            "get_topic",
            lambda: get_client().get_topic(topic_resource_id=topic_resource_id),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def list_topic_entities(
        topic_resource_id: str,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CallToolResult:
        """List Entities owned by a Topic, including their sparse Property values."""

        return await _invoke(
            "list_topic_entities",
            lambda: get_client().list_topic_entities(
                topic_resource_id=topic_resource_id,
                cursor=cursor,
                limit=limit,
            ),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def get_entity(entity_resource_id: str) -> CallToolResult:
        """Read an Entity with its Property schema and current Property values."""

        return await _invoke(
            "get_entity",
            lambda: get_client().get_entity(entity_resource_id=entity_resource_id),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def get_definition(
        definition_resource_id: str,
        version: int | None = None,
    ) -> CallToolResult:
        """Read the current or an explicitly requested immutable Definition version."""

        return await _invoke(
            "get_definition",
            lambda: get_client().get_definition(
                definition_resource_id=definition_resource_id,
                version=version,
            ),
        )

    @server.tool(annotations=_READ_ONLY_TOOL)
    async def find_view_bindings(
        target_resource_ids: list[str],
        surface: str | None = None,
    ) -> CallToolResult:
        """Resolve View bindings for target Resources and an optional list/detail surface."""

        return await _invoke(
            "find_view_bindings",
            lambda: get_client().find_view_bindings(
                target_resource_ids=target_resource_ids,
                surface=surface,
            ),
        )


async def _invoke(
    operation: str,
    request: Callable[[], Awaitable[JsonObject]],
) -> CallToolResult:
    try:
        return _success(await request())
    except ManjuApiError as error:
        _LOGGER.warning(
            "Manju API call %s failed: code=%s status=%s",
            operation,
            error.code,
            error.status_code,
        )
        return _failure(
            code=error.code,
            message=error.message,
            details=error.details,
        )
    except Exception:
        _LOGGER.exception("Unhandled error in MCP tool %s", operation)
        return _failure(code="internal_error", message=_INTERNAL_ERROR_MESSAGE)


def _success(payload: JsonObject) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=_json_text(payload))],
        structuredContent=payload,
    )


def _failure(
    *,
    code: str,
    message: str,
    details: Mapping[str, Any] | None = None,
) -> CallToolResult:
    payload: JsonObject = {
        "error": {
            "code": code,
            "message": message,
            "details": _json_value(dict(details or {})),
        }
    }
    return CallToolResult(
        content=[TextContent(type="text", text=_json_text(payload))],
        structuredContent=payload,
        isError=True,
    )


def _json_text(payload: JsonObject) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return str(value)


def _default_api_client_factory(
    settings: McpHttpSettings,
) -> AbstractAsyncContextManager[ManjuApiClient]:
    return ManjuApiClient(
        base_url=settings.api_base_url,
        timeout=settings.api_timeout_seconds,
        bearer_token=settings.api_bearer_token,
    )


def _transport_security(settings: McpHttpSettings) -> TransportSecuritySettings:
    host = f"[{settings.host}]" if ":" in settings.host else settings.host
    allowed_hosts = list(settings.allowed_hosts) or [host, f"{host}:*"]
    allowed_origins = list(settings.allowed_origins)
    if not allowed_origins:
        allowed_origins = [
            f"http://{host}",
            f"http://{host}:*",
            f"https://{host}",
            f"https://{host}:*",
        ]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )


def main() -> None:
    """Run the standalone stateless Streamable HTTP MCP gateway."""

    settings = load_mcp_http_settings()
    uvicorn.run(
        create_http_app(settings=settings),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )


__all__ = [
    "ApiClientFactory",
    "create_http_app",
    "create_server",
    "main",
]
