# Manju MCP server

This package translates the
[Model Context Protocol](https://modelcontextprotocol.io/) to Manju's versioned
HTTP API over stateless Streamable HTTP. It is a protocol gateway, not a second
application boundary: MCP tools call FastAPI with `httpx` and never import
`ApplicationServices`, construct storage adapters, or access a database.

The FastAPI API remains the single authoritative external boundary for
validation, authorization, auditing, versioning, and error contracts. Successful
API JSON objects pass through without a parallel MCP response model, so additive
API fields do not require a second contract change here. MCP schemas enforce
only JSON shapes; business enums, Resource ID grammar, and pagination limits are
validated by the API rather than duplicated in the gateway.

The initial module is intentionally read-only. The current MVP does not enforce
Principal/ACL authorization, so the listener binds to `127.0.0.1` by default.

## Run

Install the locked project dependencies, then start the normal Manju API and the
MCP gateway as separate processes from `mvp/`. Only the API process receives the
database environment:

```sh
uv sync
uv run --env-file manju_database/.env \
  uvicorn manju_backend.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal:

```sh
MANJU_API_BASE_URL=http://127.0.0.1:8000 uv run manju-mcp
```

The MCP endpoint is:

```text
http://127.0.0.1:8001/mcp
```

Connect with MCP Inspector:

```sh
npx -y @modelcontextprotocol/inspector
```

Or use the stable Python SDK client:

```python
import asyncio

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    async with streamable_http_client(
        "http://127.0.0.1:8001/mcp"
    ) as (read_stream, write_stream, _get_session_id):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            print([tool.name for tool in tools.tools])
            result = await session.call_tool(
                "search_resources",
                arguments={"query": "pump", "limit": 10},
            )
            print(result.structuredContent)


asyncio.run(main())
```

## Tools

- `health`
- `list_connection_type_structures`
- `list_connection_types`
- `list_connections`
- `list_resources`
- `search_resources`
- `get_resource`
- `get_domain_graph`
- `get_topic`
- `list_topic_entities`
- `get_entity`
- `get_definition`
- `find_view_bindings`

The ConnectionType structure/catalog GET endpoints are exposed, including
`spec.structure_key`, `system_managed`, and `selectable`. Connection creation,
replacement, and removal remain intentionally unavailable because this gateway's
current authorization surface is read-only.

All successful calls include both text content and `structuredContent`. Standard
API `ErrorResponse` payloads are mapped to the same stable `error` envelope with
MCP `isError=true`. Transport failures, malformed upstream responses, and
unexpected gateway failures are logged server-side and return only a generic,
non-sensitive error to the MCP client.

## Listener configuration

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `MANJU_MCP_HOST` | `127.0.0.1` | Listener host |
| `MANJU_MCP_PORT` | `8001` | Listener port |
| `MANJU_MCP_PATH` | `/mcp` | Streamable HTTP path |
| `MANJU_MCP_LOG_LEVEL` | `INFO` | Python/ASGI log level |
| `MANJU_MCP_ALLOW_REMOTE` | `false` | Explicitly allow a non-loopback listener |
| `MANJU_MCP_ALLOWED_HOSTS` | unset | Comma-separated public Host headers; required for a non-loopback listener |
| `MANJU_MCP_ALLOWED_ORIGINS` | unset | Comma-separated browser Origin values, if applicable |
| `MANJU_API_BASE_URL` | `http://127.0.0.1:8000` | Authoritative Manju API base URL |
| `MANJU_API_TIMEOUT_SECONDS` | `30` | Outbound API request timeout |
| `MANJU_API_BEARER_TOKEN` | unset | Optional bearer credential sent only to the API |

`MANJU_MCP_ALLOW_REMOTE=true` is only an escape hatch for controlled development
and also requires an explicit `MANJU_MCP_ALLOWED_HOSTS` list. Browser clients
that send an `Origin` header also require `MANJU_MCP_ALLOWED_ORIGINS`. Before
remote or production exposure, add MCP listener authentication and HTTPS.
Principal/ACL enforcement still belongs to the API boundary; when configured,
the gateway forwards `MANJU_API_BEARER_TOKEN` as an `Authorization: Bearer`
header. A bearer token may be sent only to HTTPS or a loopback API URL. The token
is excluded from settings representations and must not be put in
`MANJU_API_BASE_URL`.

The environment token represents one gateway service identity; it does not
preserve the identity of each MCP caller. Per-user authorization and audit in a
remote deployment therefore require delegated credentials or a trusted identity
exchange at the MCP boundary.

The project pins the official Python MCP SDK to stable v1 (`mcp>=1.28,<2`) because
v2 is still pre-release and uses a different API.
