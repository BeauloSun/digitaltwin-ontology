"""Async client for the versioned Manju REST read API.

The MCP adapter uses this client as an outbound gateway.  It deliberately owns
no environment loading: listener code must pass the API URL, timeout, and any
credential explicitly.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping, Sequence
from typing import Any, Self, cast
from urllib.parse import quote

import httpx

type JsonObject = dict[str, Any]
type QueryParams = list[tuple[str, str | int]]

_API_PREFIX = "api/v1"
_TIMEOUT_MESSAGE = "The Manju API request timed out."
_UNAVAILABLE_MESSAGE = "The Manju API is unavailable."
_INVALID_RESPONSE_MESSAGE = "The Manju API returned an invalid response."
_UPSTREAM_ERROR_MESSAGE = "The Manju API request could not be completed."


class ManjuApiError(Exception):
    """A safe, structured failure returned to the MCP adapter.

    Valid REST ``ErrorResponse`` fields are preserved.  Transport failures and
    malformed upstream responses use fixed messages, so exception text never
    exposes socket details, response bodies, credentials, or internal URLs.
    """

    def __init__(
        self,
        *,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})
        self.status_code = status_code


class ManjuApiClient:
    """Read-only async gateway to the authoritative Manju REST API.

    ``base_url`` is the API deployment root, optionally including a reverse
    proxy path prefix (for example ``https://host/manju``).  Endpoint paths are
    always relative so that prefix is retained.
    """

    def __init__(
        self,
        *,
        base_url: str,
        timeout: float | httpx.Timeout = 10.0,
        bearer_token: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        normalized_base_url = _base_url(base_url)
        headers: dict[str, str] = {"Accept": "application/json"}
        if bearer_token is not None:
            if not isinstance(bearer_token, str) or not bearer_token.strip():
                raise ValueError("bearer_token must be a non-empty string when provided")
            if not _bearer_destination_is_secure(normalized_base_url):
                raise ValueError("bearer_token requires HTTPS or a loopback API URL")
            headers["Authorization"] = f"Bearer {bearer_token}"

        self._client = httpx.AsyncClient(
            base_url=normalized_base_url,
            timeout=timeout,
            headers=headers,
            transport=transport,
            follow_redirects=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc_value: BaseException | None,
        _traceback: Any,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the owned connection pool."""

        await self._client.aclose()

    async def health(self) -> JsonObject:
        """Read API process and dependency readiness."""

        return await self._get("health")

    async def list_connection_type_structures(self) -> JsonObject:
        """List the API-controlled endpoint signatures for ConnectionTypes."""

        return await self._get(f"{_API_PREFIX}/connection-type-structures")

    async def list_connection_types(
        self,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> JsonObject:
        """List active ConnectionTypes and their current selectability."""

        params: QueryParams = []
        if cursor is not None:
            params.append(("cursor", cursor))
        params.append(("limit", limit))
        return await self._get(f"{_API_PREFIX}/connection-types", params=params)

    async def list_connections(
        self,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> JsonObject:
        """List active structural Connection keys."""

        params: QueryParams = []
        if cursor is not None:
            params.append(("cursor", cursor))
        params.append(("limit", limit))
        return await self._get(f"{_API_PREFIX}/connections", params=params)

    async def list_resources(
        self,
        *,
        resource_types: Sequence[str] | None = None,
        statuses: Sequence[str] | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> JsonObject:
        """List Resources through the versioned REST contract."""

        params: QueryParams = [
            ("resource_type", resource_type) for resource_type in (resource_types or ())
        ]
        params.extend(("status", status) for status in (statuses or ()))
        if cursor is not None:
            params.append(("cursor", cursor))
        params.append(("limit", limit))
        return await self._get(f"{_API_PREFIX}/resources", params=params)

    async def search_resources(
        self,
        *,
        query: str,
        resource_types: Sequence[str] | None = None,
        scope_resource_id: str | None = None,
        limit: int = 20,
    ) -> JsonObject:
        """Search Resources through the API projection boundary."""

        params: QueryParams = [("q", query)]
        params.extend(("resource_type", resource_type) for resource_type in (resource_types or ()))
        if scope_resource_id is not None:
            params.append(("scope_resource_id", scope_resource_id))
        params.append(("limit", limit))
        return await self._get(f"{_API_PREFIX}/search/resources", params=params)

    async def get_resource(self, resource_id: str) -> JsonObject:
        """Read one Resource by opaque identity."""

        resource_path = _resource_path(resource_id, "resource_id")
        return await self._get(f"{_API_PREFIX}/resources/{resource_path}")

    async def get_domain_graph(
        self,
        root_resource_id: str,
        *,
        limit: int = 100,
    ) -> JsonObject:
        """Read a bounded one-hop graph around a Domain."""

        root_path = _resource_path(root_resource_id, "root_resource_id")
        return await self._get(
            f"{_API_PREFIX}/domains/{root_path}/graph",
            params=[("limit", limit)],
        )

    async def get_topic(self, topic_resource_id: str) -> JsonObject:
        """Read Topic metadata and its governing Definition reference."""

        topic_path = _resource_path(topic_resource_id, "topic_resource_id")
        return await self._get(f"{_API_PREFIX}/topics/{topic_path}")

    async def list_topic_entities(
        self,
        topic_resource_id: str,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> JsonObject:
        """List the Entities owned by a Topic."""

        topic_path = _resource_path(topic_resource_id, "topic_resource_id")
        params: QueryParams = []
        if cursor is not None:
            params.append(("cursor", cursor))
        params.append(("limit", limit))
        return await self._get(
            f"{_API_PREFIX}/topics/{topic_path}/entities",
            params=params,
        )

    async def get_entity(self, entity_resource_id: str) -> JsonObject:
        """Read an Entity with its schema and current Property values."""

        entity_path = _resource_path(entity_resource_id, "entity_resource_id")
        return await self._get(f"{_API_PREFIX}/entities/{entity_path}")

    async def get_definition(
        self,
        definition_resource_id: str,
        *,
        version: int | None = None,
    ) -> JsonObject:
        """Read the current or requested immutable Definition version."""

        definition_path = _resource_path(
            definition_resource_id,
            "definition_resource_id",
        )
        params: QueryParams | None = None if version is None else [("version", version)]
        return await self._get(
            f"{_API_PREFIX}/definitions/{definition_path}",
            params=params,
        )

    async def find_view_bindings(
        self,
        target_resource_ids: Sequence[str],
        *,
        surface: str | None = None,
    ) -> JsonObject:
        """Resolve View bindings for target Resources and an optional surface."""

        params: QueryParams = [
            ("target_resource_id", resource_id) for resource_id in target_resource_ids
        ]
        if surface is not None:
            params.append(("surface", surface))
        return await self._get(f"{_API_PREFIX}/view-bindings", params=params)

    async def _get(
        self,
        path: str,
        *,
        params: QueryParams | None = None,
    ) -> JsonObject:
        try:
            response = await self._client.get(path, params=params)
        except httpx.TimeoutException as error:
            raise ManjuApiError(
                code="api_timeout",
                message=_TIMEOUT_MESSAGE,
            ) from error
        except httpx.RequestError as error:
            raise ManjuApiError(
                code="api_unavailable",
                message=_UNAVAILABLE_MESSAGE,
            ) from error

        payload = _response_json(response)
        if not 200 <= response.status_code < 300:
            raise _response_error(response.status_code, payload)
        if not isinstance(payload, dict):
            raise ManjuApiError(
                code="invalid_api_response",
                message=_INVALID_RESPONSE_MESSAGE,
                status_code=response.status_code,
            )
        return cast(JsonObject, payload)


def _base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("base_url must be a non-empty HTTP(S) URL")
    if value != value.strip():
        raise ValueError("base_url must not contain surrounding whitespace")

    try:
        parsed = httpx.URL(value)
    except (TypeError, ValueError) as error:
        raise ValueError("base_url must be a valid HTTP(S) URL") from error
    if parsed.scheme not in {"http", "https"} or not parsed.host:
        raise ValueError("base_url must be a valid HTTP(S) URL")
    if parsed.username or parsed.password:
        raise ValueError("base_url must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain a query or fragment")
    return f"{value.rstrip('/')}/"


def _resource_path(value: str, field_name: str) -> str:
    """Encode one path segment without duplicating the API's domain validation."""

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    encoded = quote(value, safe="")
    if encoded in {".", ".."}:
        return encoded.replace(".", "%2E")
    return encoded


def _bearer_destination_is_secure(base_url: str) -> bool:
    parsed = httpx.URL(base_url)
    if parsed.scheme == "https":
        return True
    normalized_host = parsed.host.removesuffix(".").lower()
    if normalized_host == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized_host).is_loopback
    except ValueError:
        return False


def _response_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except (UnicodeDecodeError, ValueError) as error:
        code = "upstream_error" if not 200 <= response.status_code < 300 else "invalid_api_response"
        message = _UPSTREAM_ERROR_MESSAGE if code == "upstream_error" else _INVALID_RESPONSE_MESSAGE
        raise ManjuApiError(
            code=code,
            message=message,
            status_code=response.status_code,
        ) from error


def _response_error(status_code: int, payload: Any) -> ManjuApiError:
    if not isinstance(payload, dict):
        return ManjuApiError(
            code="upstream_error",
            message=_UPSTREAM_ERROR_MESSAGE,
            status_code=status_code,
        )

    error_payload = payload.get("error")
    if not isinstance(error_payload, dict):
        return ManjuApiError(
            code="upstream_error",
            message=_UPSTREAM_ERROR_MESSAGE,
            status_code=status_code,
        )

    code = error_payload.get("code")
    message = error_payload.get("message")
    details = error_payload.get("details")
    if not isinstance(code, str) or not isinstance(message, str) or not isinstance(details, dict):
        return ManjuApiError(
            code="upstream_error",
            message=_UPSTREAM_ERROR_MESSAGE,
            status_code=status_code,
        )
    return ManjuApiError(
        code=code,
        message=message,
        details=details,
        status_code=status_code,
    )


__all__ = ["JsonObject", "ManjuApiClient", "ManjuApiError"]
