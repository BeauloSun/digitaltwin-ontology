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


@dataclass(frozen=True, slots=True)
class MongoSettings:
    """Immutable settings for one process-wide asynchronous MongoDB client."""

    connection_name: str
    uri: str = field(repr=False)
    database: str
    connect_timeout_seconds: float = 10.0
    server_selection_timeout_seconds: float = 10.0
    operation_timeout_seconds: float = 30.0
    max_pool_size: int = 100


@dataclass(frozen=True, slots=True)
class S3Settings:
    """Immutable settings for one S3-compatible object-storage connection."""

    connection_name: str
    endpoint_url: str
    bucket: str
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    region: str | None = None
    session_token: str | None = field(default=None, repr=False)
    connect_timeout_seconds: float = 10.0
    read_timeout_seconds: float = 60.0
    max_pool_size: int = 20
    max_concurrency: int = 8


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


def load_mongodb_settings(
    config_path: str | Path,
    *,
    role: str = "document_store",
    environ: Mapping[str, str] | None = None,
) -> MongoSettings:
    """Resolve a MongoDB-backed capability without importing or opening a client."""

    environment = os.environ if environ is None else environ
    document = _load_document(Path(config_path))

    if not isinstance(role, str) or not role.strip():
        raise DatabaseConfigError("MongoDB role must be a non-empty string")
    role = role.strip()

    roles = _mapping(document, "roles")
    connection_name = _non_empty_string(roles, role, "roles")
    connections = _mapping(document, "connections")
    connection = _mapping(connections, connection_name, "connections")
    location = f"connections.{connection_name}"

    adapter = _non_empty_string(connection, "adapter", location)
    if adapter != "mongodb":
        raise DatabaseConfigError(f"{role} requires the mongodb adapter, received {adapter!r}")

    return MongoSettings(
        connection_name=connection_name,
        uri=_environment_value(connection, "uri_env", location, environment),
        database=_environment_value(connection, "database_env", location, environment),
        connect_timeout_seconds=_positive_number(
            connection,
            "connect_timeout_seconds",
            location,
            default=10.0,
        ),
        server_selection_timeout_seconds=_positive_number(
            connection,
            "server_selection_timeout_seconds",
            location,
            default=10.0,
        ),
        operation_timeout_seconds=_positive_number(
            connection,
            "operation_timeout_seconds",
            location,
            default=30.0,
        ),
        max_pool_size=_positive_integer(
            connection,
            "max_pool_size",
            location,
            default=100,
        ),
    )


def load_s3_settings(
    config_path: str | Path,
    *,
    role: str = "object_store",
    environ: Mapping[str, str] | None = None,
) -> S3Settings:
    """Resolve an S3-compatible capability without importing or opening a client."""

    environment = os.environ if environ is None else environ
    document = _load_document(Path(config_path))

    if not isinstance(role, str) or not role.strip():
        raise DatabaseConfigError("S3 role must be a non-empty string")
    role = role.strip()

    roles = _mapping(document, "roles")
    connection_name = _non_empty_string(roles, role, "roles")
    connections = _mapping(document, "connections")
    connection = _mapping(connections, connection_name, "connections")
    location = f"connections.{connection_name}"

    adapter = _non_empty_string(connection, "adapter", location)
    if adapter != "s3":
        raise DatabaseConfigError(f"{role} requires the s3 adapter, received {adapter!r}")

    return S3Settings(
        connection_name=connection_name,
        endpoint_url=_environment_value(
            connection,
            "endpoint_url_env",
            location,
            environment,
        ),
        bucket=_environment_value(connection, "bucket_env", location, environment),
        access_key_id=_environment_value(
            connection,
            "access_key_id_env",
            location,
            environment,
        ),
        secret_access_key=_environment_value(
            connection,
            "secret_access_key_env",
            location,
            environment,
        ),
        region=_optional_environment_value(
            connection,
            "region_env",
            location,
            environment,
        ),
        session_token=_optional_environment_value(
            connection,
            "session_token_env",
            location,
            environment,
        ),
        connect_timeout_seconds=_positive_number(
            connection,
            "connect_timeout_seconds",
            location,
            default=10.0,
        ),
        read_timeout_seconds=_positive_number(
            connection,
            "read_timeout_seconds",
            location,
            default=60.0,
        ),
        max_pool_size=_positive_integer(
            connection,
            "max_pool_size",
            location,
            default=20,
        ),
        max_concurrency=_positive_integer(
            connection,
            "max_concurrency",
            location,
            default=8,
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


def _optional_environment_value(
    source: Mapping[str, Any],
    key: str,
    parent: str,
    environment: Mapping[str, str],
) -> str | None:
    variable_name = source.get(key)
    if variable_name is None:
        return None
    if not isinstance(variable_name, str) or not variable_name.strip():
        raise DatabaseConfigError(f"{parent}.{key} must be a non-empty string")
    value = environment.get(variable_name.strip())
    if value is None or not value.strip():
        return None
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
