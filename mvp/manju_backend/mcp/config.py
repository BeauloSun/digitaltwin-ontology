"""Environment-backed settings for the Manju MCP HTTP transport."""

from __future__ import annotations

import ipaddress
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

_HOST_ENV = "MANJU_MCP_HOST"
_PORT_ENV = "MANJU_MCP_PORT"
_PATH_ENV = "MANJU_MCP_PATH"
_LOG_LEVEL_ENV = "MANJU_MCP_LOG_LEVEL"
_ALLOW_REMOTE_ENV = "MANJU_MCP_ALLOW_REMOTE"
_ALLOWED_HOSTS_ENV = "MANJU_MCP_ALLOWED_HOSTS"
_ALLOWED_ORIGINS_ENV = "MANJU_MCP_ALLOWED_ORIGINS"
_API_BASE_URL_ENV = "MANJU_API_BASE_URL"
_API_BEARER_TOKEN_ENV = "MANJU_API_BEARER_TOKEN"
_API_TIMEOUT_ENV = "MANJU_API_TIMEOUT_SECONDS"

_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 8001
_DEFAULT_PATH = "/mcp"
_DEFAULT_LOG_LEVEL = "INFO"
_DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
_DEFAULT_API_TIMEOUT_SECONDS = 30.0
_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


class McpConfigurationError(ValueError):
    """The MCP HTTP listener configuration is invalid or unsafe."""


@dataclass(frozen=True, slots=True)
class McpHttpSettings:
    """Validated Streamable HTTP listener settings.

    Manju does not yet have a Principal/ACL boundary. A non-loopback listener is
    therefore rejected unless the operator makes an explicit development-only
    opt-in and supplies the public Host allowlist.
    """

    host: str = _DEFAULT_HOST
    port: int = _DEFAULT_PORT
    path: str = _DEFAULT_PATH
    log_level: str = _DEFAULT_LOG_LEVEL
    allow_remote: bool = False
    allowed_hosts: tuple[str, ...] = ()
    allowed_origins: tuple[str, ...] = ()
    api_base_url: str = _DEFAULT_API_BASE_URL
    api_timeout_seconds: float = _DEFAULT_API_TIMEOUT_SECONDS
    api_bearer_token: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.host, str) or not self.host.strip():
            raise McpConfigurationError("MCP host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise McpConfigurationError("MCP port must be an integer")
        if not 1 <= self.port <= 65535:
            raise McpConfigurationError("MCP port must be between 1 and 65535")
        if (
            not isinstance(self.path, str)
            or not self.path.startswith("/")
            or "?" in self.path
            or "#" in self.path
        ):
            raise McpConfigurationError("MCP path must be an absolute URL path")
        if self.log_level not in _LOG_LEVELS:
            choices = ", ".join(sorted(_LOG_LEVELS))
            raise McpConfigurationError(f"MCP log level must be one of: {choices}")
        if not isinstance(self.allow_remote, bool):
            raise McpConfigurationError("MCP allow_remote must be a boolean")
        _validate_allowlist(self.allowed_hosts, name="MCP allowed hosts")
        _validate_allowlist(self.allowed_origins, name="MCP allowed origins")
        if not self.allow_remote and not _is_loopback_host(self.host):
            raise McpConfigurationError(
                f"Refusing a non-loopback MCP listener without {_ALLOW_REMOTE_ENV}=true"
            )
        if not _is_loopback_host(self.host) and not self.allowed_hosts:
            raise McpConfigurationError(
                f"A non-loopback MCP listener requires {_ALLOWED_HOSTS_ENV}"
            )
        _validate_api_base_url(self.api_base_url)
        if (
            isinstance(self.api_timeout_seconds, bool)
            or not isinstance(self.api_timeout_seconds, int | float)
            or not math.isfinite(self.api_timeout_seconds)
            or self.api_timeout_seconds <= 0
        ):
            raise McpConfigurationError("Manju API timeout must be a positive finite number")
        if self.api_bearer_token is not None and (
            not isinstance(self.api_bearer_token, str) or not self.api_bearer_token
        ):
            raise McpConfigurationError("Manju API bearer token must not be blank")
        if self.api_bearer_token is not None:
            parsed_api_url = urlsplit(self.api_base_url)
            if parsed_api_url.scheme != "https" and not _is_loopback_host(
                parsed_api_url.hostname or ""
            ):
                raise McpConfigurationError(
                    "Manju API bearer token requires HTTPS or a loopback API URL"
                )

    @property
    def endpoint(self) -> str:
        """Return the local endpoint shown in startup and setup documentation."""

        display_host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{display_host}:{self.port}{self.path}"


def load_mcp_http_settings(
    *,
    environ: Mapping[str, str] | None = None,
) -> McpHttpSettings:
    """Load listener settings without opening sockets or database connections."""

    environment = os.environ if environ is None else environ
    host = environment.get(_HOST_ENV, _DEFAULT_HOST).strip()
    path = environment.get(_PATH_ENV, _DEFAULT_PATH).strip()
    log_level = environment.get(_LOG_LEVEL_ENV, _DEFAULT_LOG_LEVEL).strip().upper()
    port = _parse_port(environment.get(_PORT_ENV))
    allow_remote = _parse_boolean(environment.get(_ALLOW_REMOTE_ENV), default=False)
    allowed_hosts = _parse_csv_allowlist(
        environment.get(_ALLOWED_HOSTS_ENV),
        name=_ALLOWED_HOSTS_ENV,
    )
    allowed_origins = _parse_csv_allowlist(
        environment.get(_ALLOWED_ORIGINS_ENV),
        name=_ALLOWED_ORIGINS_ENV,
    )
    api_base_url = environment.get(_API_BASE_URL_ENV, _DEFAULT_API_BASE_URL).strip()
    api_timeout_seconds = _parse_positive_float(
        environment.get(_API_TIMEOUT_ENV),
        name=_API_TIMEOUT_ENV,
        default=_DEFAULT_API_TIMEOUT_SECONDS,
    )
    api_bearer_token = _optional_secret(environment.get(_API_BEARER_TOKEN_ENV))
    return McpHttpSettings(
        host=host,
        port=port,
        path=path,
        log_level=log_level,
        allow_remote=allow_remote,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
        api_base_url=api_base_url,
        api_timeout_seconds=api_timeout_seconds,
        api_bearer_token=api_bearer_token,
    )


def _parse_port(value: str | None) -> int:
    if value is None:
        return _DEFAULT_PORT
    try:
        return int(value.strip())
    except ValueError as error:
        raise McpConfigurationError(f"{_PORT_ENV} must be an integer") from error


def _parse_boolean(value: str | None, *, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise McpConfigurationError(
        f"{_ALLOW_REMOTE_ENV} must be one of: true, false, 1, 0, yes, no, on, off"
    )


def _parse_positive_float(value: str | None, *, name: str, default: float) -> float:
    if value is None:
        return default
    try:
        parsed = float(value.strip())
    except ValueError as error:
        raise McpConfigurationError(f"{name} must be a number") from error
    if not math.isfinite(parsed) or parsed <= 0:
        raise McpConfigurationError(f"{name} must be a positive finite number")
    return parsed


def _optional_secret(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_csv_allowlist(value: str | None, *, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    entries = tuple(item.strip() for item in value.split(","))
    if not entries or any(not item for item in entries):
        raise McpConfigurationError(f"{name} must be a comma-separated list without blanks")
    return entries


def _validate_allowlist(values: tuple[str, ...], *, name: str) -> None:
    if not isinstance(values, tuple) or any(
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or any(character.isspace() for character in value)
        for value in values
    ):
        raise McpConfigurationError(f"{name} must be a tuple of non-blank values")


def _validate_api_base_url(value: str) -> None:
    if not isinstance(value, str) or not value:
        raise McpConfigurationError("Manju API base URL must be a non-empty string")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise McpConfigurationError("Manju API base URL must be an absolute HTTP(S) URL")
    if parsed.username is not None or parsed.password is not None:
        raise McpConfigurationError("Manju API base URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise McpConfigurationError("Manju API base URL must not contain a query or fragment")


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().removesuffix(".").lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


__all__ = [
    "McpConfigurationError",
    "McpHttpSettings",
    "load_mcp_http_settings",
]
