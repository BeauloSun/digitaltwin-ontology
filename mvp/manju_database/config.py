"""Typed database configuration resolved explicitly at process startup."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class DatabaseConfigError(ValueError):
    """Raised before startup when a database role cannot be configured safely."""


@dataclass(frozen=True, slots=True)
class Neo4jSettings:
    """Immutable settings for one process-wide Neo4j driver."""

    connection_name: str
    uri: str
    database: str
    username: str
    password: str = field(repr=False)
    connect_timeout_seconds: float = 10.0
    max_connection_pool_size: int = 50


@dataclass(frozen=True, slots=True)
class PostgresqlSettings:
    """Immutable settings for one process-wide PostgreSQL connection pool."""

    connection_name: str
    dsn: str = field(repr=False)
    connect_timeout_seconds: float = 10.0
    pool_min_size: int = 1
    pool_max_size: int = 20
    pool_timeout_seconds: float = 30.0


def load_neo4j_settings(
    config_path: str | Path,
    *,
    role: str = "connection_graph",
    environ: Mapping[str, str] | None = None,
) -> Neo4jSettings:
    """Resolve a Neo4j-backed capability without importing or opening a driver.

    Environment lookup happens here, not at module import time. This keeps tests
    deterministic and lets the same artifact connect to Compose, a remote server,
    or a managed Neo4j deployment solely through configuration. Multiple roles may
    deliberately resolve to the same named connection; the composition root can then
    share one :class:`Neo4jRuntime` between their adapters.
    """

    environment = os.environ if environ is None else environ
    path = Path(config_path)
    document = _load_document(path)

    if not isinstance(role, str) or not role.strip():
        raise DatabaseConfigError("Neo4j role must be a non-empty string")
    role = role.strip()

    roles = _mapping(document, "roles")
    connection_name = _non_empty_string(roles, role, "roles")
    connections = _mapping(document, "connections")
    connection = _mapping(connections, connection_name, "connections")

    adapter = _non_empty_string(connection, "adapter", f"connections.{connection_name}")
    if adapter != "neo4j":
        raise DatabaseConfigError(f"{role} requires the neo4j adapter, received {adapter!r}")

    location = f"connections.{connection_name}"
    return Neo4jSettings(
        connection_name=connection_name,
        uri=_environment_value(connection, "uri_env", location, environment),
        database=_environment_value(connection, "database_env", location, environment),
        username=_environment_value(connection, "username_env", location, environment),
        password=_environment_value(connection, "password_env", location, environment),
        connect_timeout_seconds=_positive_number(
            connection, "connect_timeout_seconds", location, default=10.0
        ),
        max_connection_pool_size=_positive_integer(
            connection, "max_connection_pool_size", location, default=50
        ),
    )


def load_postgresql_settings(
    config_path: str | Path,
    *,
    role: str = "resource_registry",
    environ: Mapping[str, str] | None = None,
) -> PostgresqlSettings:
    """Resolve a PostgreSQL-backed capability without opening a connection.

    The TOML file contains only a role-to-connection mapping and environment
    variable names.  The DSN itself therefore remains deployment configuration:
    Compose, a remote PostgreSQL server, and a managed cloud service all use the
    same adapter code.
    """

    environment = os.environ if environ is None else environ
    path = Path(config_path)
    document = _load_document(path)

    if not isinstance(role, str) or not role.strip():
        raise DatabaseConfigError("PostgreSQL role must be a non-empty string")
    role = role.strip()

    roles = _mapping(document, "roles")
    connection_name = _non_empty_string(roles, role, "roles")
    connections = _mapping(document, "connections")
    connection = _mapping(connections, connection_name, "connections")

    adapter = _non_empty_string(connection, "adapter", f"connections.{connection_name}")
    if adapter != "postgresql":
        raise DatabaseConfigError(f"{role} requires the postgresql adapter, received {adapter!r}")

    location = f"connections.{connection_name}"
    pool_min_size = _positive_integer(
        connection,
        "pool_min_size",
        location,
        default=1,
    )
    pool_max_size = _positive_integer(
        connection,
        "pool_max_size",
        location,
        default=20,
    )
    if pool_max_size < pool_min_size:
        raise DatabaseConfigError(
            f"{location}.pool_max_size must be greater than or equal to pool_min_size"
        )

    return PostgresqlSettings(
        connection_name=connection_name,
        dsn=_environment_value(connection, "dsn_env", location, environment),
        connect_timeout_seconds=_positive_number(
            connection,
            "connect_timeout_seconds",
            location,
            default=10.0,
        ),
        pool_min_size=pool_min_size,
        pool_max_size=pool_max_size,
        pool_timeout_seconds=_positive_number(
            connection,
            "pool_timeout_seconds",
            location,
            default=30.0,
        ),
    )


def _load_document(path: Path) -> Mapping[str, Any]:
    try:
        with path.open("rb") as config_file:
            document = tomllib.load(config_file)
    except FileNotFoundError as error:
        raise DatabaseConfigError(f"database config does not exist: {path}") from error
    except tomllib.TOMLDecodeError as error:
        raise DatabaseConfigError(f"invalid TOML in database config {path}: {error}") from error

    if document.get("version") != 1:
        raise DatabaseConfigError("database config version must be 1")
    return document


def _mapping(
    source: Mapping[str, Any],
    key: str,
    parent: str = "database config",
) -> Mapping[str, Any]:
    value = source.get(key)
    if not isinstance(value, Mapping):
        raise DatabaseConfigError(f"{parent}.{key} must be a table")
    return value


def _non_empty_string(source: Mapping[str, Any], key: str, parent: str) -> str:
    value = source.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DatabaseConfigError(f"{parent}.{key} must be a non-empty string")
    return value.strip()


def _environment_value(
    source: Mapping[str, Any],
    key: str,
    parent: str,
    environment: Mapping[str, str],
) -> str:
    variable_name = _non_empty_string(source, key, parent)
    value = environment.get(variable_name)
    if value is None or not value.strip():
        raise DatabaseConfigError(
            f"environment variable {variable_name!r}, referenced by {parent}.{key}, is required"
        )
    return value.strip()


def _positive_number(
    source: Mapping[str, Any],
    key: str,
    parent: str,
    *,
    default: float,
) -> float:
    value = source.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise DatabaseConfigError(f"{parent}.{key} must be a positive number")
    return float(value)


def _positive_integer(
    source: Mapping[str, Any],
    key: str,
    parent: str,
    *,
    default: int,
) -> int:
    value = source.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DatabaseConfigError(f"{parent}.{key} must be a positive integer")
    return value
