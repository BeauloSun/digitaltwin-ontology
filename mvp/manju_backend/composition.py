"""Configuration-driven composition for the PostgreSQL-backed application slice.

This is the outermost backend module: application services and database adapters
meet here, while neither HTTP handlers nor business services receive a database
runtime.  Creating settings and adapters is side-effect free; database I/O starts
only when the returned async context manager is entered by an ASGI lifespan, a
worker process, or an integration test.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from manju_backend.adapters import (
    BoundedEmbeddingCache,
    OpenAICompatibleEmbeddingProvider,
    OpenAIEmbeddingSettings,
)
from manju_backend.application import ApplicationServices, ModelingService
from manju_backend.embedding_configuration import (
    load_embedding_runtime_settings,
    metered_embedding_provider,
    resolve_resource_search_vector_dimensions,
)
from manju_database.config import (
    DatabaseConfigError,
    Neo4jSettings,
    PostgresqlSettings,
    load_neo4j_settings,
    load_postgresql_settings,
)
from manju_database.neo4j import (
    Neo4jConnectionGraph,
    Neo4jResourceSearch,
    Neo4jRuntime,
    Neo4jSchemaManager,
)
from manju_database.postgresql import (
    PostgresqlConnectionCatalog,
    PostgresqlConnectionCommands,
    PostgresqlDefinitionCatalog,
    PostgresqlDefinitionCommands,
    PostgresqlDomainCatalog,
    PostgresqlDomainCommands,
    PostgresqlResourceExactLookup,
    PostgresqlResourceRegistry,
    PostgresqlRuntime,
    PostgresqlSchemaManager,
    PostgresqlSemanticCardHeadCatalog,
    PostgresqlStructuredEntityQuery,
    PostgresqlViewBindings,
)

_DATABASE_CONFIG_ENV = "MANJU_DATABASE_CONFIG"
_SQL_STORAGE_ROLE_ENV = "MANJU_SQL_STORAGE_ROLE"
_DEFAULT_SQL_STORAGE_ROLE = "property_store"
_DEFAULT_RESOURCE_SEARCH_VECTOR_DIMENSIONS = 3

# Schema v1 is one PostgreSQL consistency boundary. Definitions, Domain metadata,
# generated Topic tables, View bindings, and their projection outbox have foreign
# keys or atomic-write requirements that make splitting these roles unsafe today.
_AUTHORITATIVE_POSTGRESQL_ROLES = (
    "resource_registry",
    "domain_catalog",
    "definition_store",
    "property_store",
    "structured_entity_query",
    "view_bindings",
    "resource_change_feed",
    "connection_store",
    "connection_change_feed",
)


@dataclass(frozen=True, slots=True)
class PostgresqlCompositionSettings:
    """Validated process settings for authoritative data and Resource Search."""

    database_config_path: Path
    sql_storage_role: str
    postgresql: PostgresqlSettings
    neo4j: Neo4jSettings | None = None
    resource_search_vector_dimensions: int = _DEFAULT_RESOURCE_SEARCH_VECTOR_DIMENSIONS
    embedding: OpenAIEmbeddingSettings | None = None
    query_embedding_cache_size: int = 256


type PostgresqlRuntimeFactory = Callable[[PostgresqlSettings], PostgresqlRuntime]
type Neo4jRuntimeFactory = Callable[[Neo4jSettings], Neo4jRuntime]
type EmbeddingProviderFactory = Callable[
    [OpenAIEmbeddingSettings], OpenAICompatibleEmbeddingProvider
]


def load_composition_settings(
    *,
    environ: Mapping[str, str] | None = None,
) -> PostgresqlCompositionSettings:
    """Resolve configuration without opening a pool or performing database I/O."""

    environment = os.environ if environ is None else environ
    embedding_runtime = load_embedding_runtime_settings(environ=environment)
    config_path = _required_environment_path(environment, _DATABASE_CONFIG_ENV)
    sql_storage_role = _optional_role(
        environment,
        _SQL_STORAGE_ROLE_ENV,
        default=_DEFAULT_SQL_STORAGE_ROLE,
    )

    roles = tuple(dict.fromkeys((*_AUTHORITATIVE_POSTGRESQL_ROLES, sql_storage_role)))
    settings_by_role = {
        role: load_postgresql_settings(config_path, role=role, environ=environment)
        for role in roles
    }
    connection_names = {settings.connection_name for settings in settings_by_role.values()}
    if len(connection_names) != 1:
        bindings = ", ".join(
            f"{role}={settings.connection_name}" for role, settings in settings_by_role.items()
        )
        raise DatabaseConfigError(
            "The PostgreSQL schema requires all authoritative roles to use one "
            f"connection: {bindings}"
        )

    resource_search_neo4j = load_neo4j_settings(
        config_path,
        role="resource_search",
        environ=environment,
    )
    connection_graph_neo4j = load_neo4j_settings(
        config_path,
        role="connection_graph",
        environ=environment,
    )
    if resource_search_neo4j.connection_name != connection_graph_neo4j.connection_name:
        raise DatabaseConfigError(
            "Resource Search and Connection Graph must use one Neo4j connection: "
            f"resource_search={resource_search_neo4j.connection_name}, "
            f"connection_graph={connection_graph_neo4j.connection_name}"
        )

    vector_dimensions = resolve_resource_search_vector_dimensions(
        environ=environment,
        embedding=embedding_runtime.provider,
    )

    return PostgresqlCompositionSettings(
        database_config_path=config_path,
        sql_storage_role=sql_storage_role,
        postgresql=settings_by_role["resource_registry"],
        neo4j=resource_search_neo4j,
        resource_search_vector_dimensions=vector_dimensions,
        embedding=embedding_runtime.provider,
        query_embedding_cache_size=embedding_runtime.query_cache_size,
    )


@asynccontextmanager
async def open_application_services(
    settings: PostgresqlCompositionSettings,
    *,
    runtime_factory: PostgresqlRuntimeFactory = PostgresqlRuntime,
    neo4j_runtime_factory: Neo4jRuntimeFactory = Neo4jRuntime,
    embedding_provider_factory: EmbeddingProviderFactory = metered_embedding_provider,
) -> AsyncIterator[ApplicationServices]:
    """Open one shared pool, verify readiness, and yield fully wired services.

    Migrations remain an explicit deployment/CLI operation.  Startup verifies the
    installed schema and fails before yielding services when it is absent or has
    drifted. ``AsyncExitStack`` also closes the pool when any later startup step
    fails, not only after a successful application lifespan.
    """

    if not isinstance(settings, PostgresqlCompositionSettings):
        raise ValueError("settings must be PostgresqlCompositionSettings")

    async with AsyncExitStack() as stack:
        runtime = runtime_factory(settings.postgresql)
        await stack.enter_async_context(runtime)
        await runtime.health()
        await PostgresqlSchemaManager(runtime).verify()

        resource_search = None
        embedding_provider = None
        connection_graph = None
        # Connection facts commit inside the same PostgreSQL authority boundary as
        # their endpoint Resources and ConnectionType definitions. Neo4j is opened
        # only for graph/search reads; a separate outbox worker projects the
        # committed rows into native Relationships.
        connection_commands = PostgresqlConnectionCommands(runtime)
        if settings.neo4j is not None:
            neo4j_runtime = neo4j_runtime_factory(settings.neo4j)
            await stack.enter_async_context(neo4j_runtime)
            await neo4j_runtime.health()
            await Neo4jSchemaManager(
                neo4j_runtime,
                vector_dimensions=settings.resource_search_vector_dimensions,
            ).verify()
            resource_search = Neo4jResourceSearch(neo4j_runtime)
            connection_graph = Neo4jConnectionGraph(neo4j_runtime)
            if settings.embedding is not None:
                raw_embedding_provider = embedding_provider_factory(settings.embedding)
                await stack.enter_async_context(raw_embedding_provider)
                embedding_provider = BoundedEmbeddingCache(
                    raw_embedding_provider,
                    model_version=settings.embedding.model,
                    max_entries=settings.query_embedding_cache_size,
                )

        definition_catalog = PostgresqlDefinitionCatalog(runtime)
        definition_commands = PostgresqlDefinitionCommands(runtime)
        domain_catalog = PostgresqlDomainCatalog(runtime)
        domain_commands = PostgresqlDomainCommands(runtime)
        view_bindings = PostgresqlViewBindings(runtime)

        modeling = ModelingService(
            definition_catalog=definition_catalog,
            definition_commands=definition_commands,
            domain_catalog=domain_catalog,
            domain_commands=domain_commands,
            view_binding_commands=view_bindings,
            sql_storage_role=settings.sql_storage_role,
            connection_commands=connection_commands,
        )
        yield ApplicationServices(
            resource_registry=PostgresqlResourceRegistry(runtime),
            definition_catalog=definition_catalog,
            domain_catalog=domain_catalog,
            structured_entity_query=PostgresqlStructuredEntityQuery(runtime),
            view_binding_catalog=view_bindings,
            resource_exact_lookup=PostgresqlResourceExactLookup(runtime),
            resource_search=resource_search,
            embedding_provider=embedding_provider,
            connection_graph=connection_graph,
            connection_catalog=PostgresqlConnectionCatalog(runtime),
            semantic_card_head_catalog=PostgresqlSemanticCardHeadCatalog(runtime),
            modeling=modeling,
        )


@asynccontextmanager
async def open_application_services_from_environment(
    *,
    environ: Mapping[str, str] | None = None,
    runtime_factory: PostgresqlRuntimeFactory = PostgresqlRuntime,
    neo4j_runtime_factory: Neo4jRuntimeFactory = Neo4jRuntime,
) -> AsyncIterator[ApplicationServices]:
    """ASGI-friendly production factory with no module-import-time side effects."""

    settings = load_composition_settings(environ=environ)
    async with open_application_services(
        settings,
        runtime_factory=runtime_factory,
        neo4j_runtime_factory=neo4j_runtime_factory,
    ) as services:
        yield services


def _required_environment_path(environment: Mapping[str, str], name: str) -> Path:
    value = environment.get(name)
    if value is None or not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} is required")
    return Path(value.strip()).expanduser()


def _optional_role(
    environment: Mapping[str, str],
    name: str,
    *,
    default: str,
) -> str:
    value = environment.get(name)
    if value is None:
        return default
    if not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} must not be blank")
    return value.strip()


__all__ = [
    "PostgresqlCompositionSettings",
    "load_composition_settings",
    "open_application_services",
    "open_application_services_from_environment",
]
