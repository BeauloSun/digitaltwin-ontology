"""Configuration-driven composition for Resource identity/hierarchy projection."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from manju_backend.embedding_configuration import (
    load_embedding_runtime_settings,
    resolve_resource_search_vector_dimensions,
)
from manju_backend.resource_projection_worker import ResourceProjectionWorker
from manju_database.config import (
    DatabaseConfigError,
    Neo4jSettings,
    PostgresqlSettings,
    load_neo4j_settings,
    load_postgresql_settings,
)
from manju_database.neo4j import (
    Neo4jConnectionCommands,
    Neo4jResourceProjectionWriter,
    Neo4jRuntime,
    Neo4jSchemaManager,
)
from manju_database.postgresql import (
    PostgresqlDomainCatalog,
    PostgresqlResourceChangeFeed,
    PostgresqlResourceRegistry,
    PostgresqlRuntime,
    PostgresqlSchemaManager,
)

_DATABASE_CONFIG_ENV = "MANJU_DATABASE_CONFIG"
_CONSUMER_ENV = "MANJU_RESOURCE_PROJECTOR_CONSUMER"
_BATCH_SIZE_ENV = "MANJU_RESOURCE_PROJECTOR_BATCH_SIZE"
_LEASE_SECONDS_ENV = "MANJU_RESOURCE_PROJECTOR_LEASE_SECONDS"
_POLL_INTERVAL_ENV = "MANJU_RESOURCE_PROJECTOR_POLL_INTERVAL_SECONDS"

_POSTGRESQL_ROLES = ("resource_registry", "domain_catalog", "resource_change_feed")


@dataclass(frozen=True, slots=True)
class ResourceProjectionCompositionSettings:
    database_config_path: Path
    postgresql: PostgresqlSettings
    neo4j: Neo4jSettings
    vector_dimensions: int = 3
    consumer: str = "neo4j-resource-projector"
    batch_size: int = 100
    lease_seconds: int = 60
    poll_interval_seconds: float = 1.0


type PostgresqlRuntimeFactory = Callable[[PostgresqlSettings], PostgresqlRuntime]
type Neo4jRuntimeFactory = Callable[[Neo4jSettings], Neo4jRuntime]


def load_resource_projection_settings(
    *,
    environ: Mapping[str, str] | None = None,
) -> ResourceProjectionCompositionSettings:
    environment = os.environ if environ is None else environ
    config_path = _required_path(environment, _DATABASE_CONFIG_ENV)
    embedding_runtime = load_embedding_runtime_settings(environ=environment)
    postgresql_by_role = {
        role: load_postgresql_settings(config_path, role=role, environ=environment)
        for role in _POSTGRESQL_ROLES
    }
    connection_names = {value.connection_name for value in postgresql_by_role.values()}
    if len(connection_names) != 1:
        bindings = ", ".join(
            f"{role}={settings.connection_name}" for role, settings in postgresql_by_role.items()
        )
        raise DatabaseConfigError(
            "Resource projection requires one PostgreSQL consistency boundary: " + bindings
        )

    return ResourceProjectionCompositionSettings(
        database_config_path=config_path,
        postgresql=postgresql_by_role["resource_registry"],
        neo4j=load_neo4j_settings(
            config_path,
            role="resource_search",
            environ=environment,
        ),
        vector_dimensions=resolve_resource_search_vector_dimensions(
            environ=environment,
            embedding=embedding_runtime.provider,
        ),
        consumer=_string(
            environment,
            _CONSUMER_ENV,
            default="neo4j-resource-projector",
        ),
        batch_size=_integer(
            environment,
            _BATCH_SIZE_ENV,
            default=100,
            minimum=1,
            maximum=500,
        ),
        lease_seconds=_integer(
            environment,
            _LEASE_SECONDS_ENV,
            default=60,
            minimum=1,
            maximum=3_600,
        ),
        poll_interval_seconds=_number(
            environment,
            _POLL_INTERVAL_ENV,
            default=1.0,
            minimum=0.05,
            maximum=60.0,
        ),
    )


@asynccontextmanager
async def open_resource_projection_worker(
    settings: ResourceProjectionCompositionSettings,
    *,
    postgresql_runtime_factory: PostgresqlRuntimeFactory = PostgresqlRuntime,
    neo4j_runtime_factory: Neo4jRuntimeFactory = Neo4jRuntime,
) -> AsyncIterator[ResourceProjectionWorker]:
    if not isinstance(settings, ResourceProjectionCompositionSettings):
        raise ValueError("settings must be ResourceProjectionCompositionSettings")

    async with AsyncExitStack() as stack:
        postgresql = postgresql_runtime_factory(settings.postgresql)
        await stack.enter_async_context(postgresql)
        await postgresql.health()
        await PostgresqlSchemaManager(postgresql).verify()

        neo4j = neo4j_runtime_factory(settings.neo4j)
        await stack.enter_async_context(neo4j)
        await neo4j.health()
        await Neo4jSchemaManager(
            neo4j,
            vector_dimensions=settings.vector_dimensions,
        ).verify()

        yield ResourceProjectionWorker(
            change_feed=PostgresqlResourceChangeFeed(postgresql),
            resource_registry=PostgresqlResourceRegistry(postgresql),
            domain_catalog=PostgresqlDomainCatalog(postgresql),
            connection_commands=Neo4jConnectionCommands(neo4j),
            projection_writer=Neo4jResourceProjectionWriter(neo4j),
            consumer=settings.consumer,
            batch_size=settings.batch_size,
            lease_seconds=settings.lease_seconds,
        )


@asynccontextmanager
async def open_resource_projection_worker_from_environment(
    *,
    environ: Mapping[str, str] | None = None,
    postgresql_runtime_factory: PostgresqlRuntimeFactory = PostgresqlRuntime,
    neo4j_runtime_factory: Neo4jRuntimeFactory = Neo4jRuntime,
) -> AsyncIterator[ResourceProjectionWorker]:
    settings = load_resource_projection_settings(environ=environ)
    async with open_resource_projection_worker(
        settings,
        postgresql_runtime_factory=postgresql_runtime_factory,
        neo4j_runtime_factory=neo4j_runtime_factory,
    ) as worker:
        yield worker


def _required_path(environment: Mapping[str, str], name: str) -> Path:
    value = environment.get(name)
    if value is None or not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} is required")
    return Path(value.strip()).expanduser()


def _string(environment: Mapping[str, str], name: str, *, default: str) -> str:
    value = environment.get(name, default)
    if not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} must not be blank")
    return value.strip()


def _integer(
    environment: Mapping[str, str],
    name: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be an integer") from error
    if not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value


def _number(
    environment: Mapping[str, str],
    name: str,
    *,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be a number") from error
    if not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value
