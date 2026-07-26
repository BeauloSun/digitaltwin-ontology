from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from types import TracebackType
from typing import cast

import pytest

from manju_backend import composition as composition_module
from manju_backend.application import ApplicationServices
from manju_backend.composition import (
    PostgresqlCompositionSettings,
    load_composition_settings,
    open_application_services,
)
from manju_database.config import DatabaseConfigError, Neo4jSettings, PostgresqlSettings
from manju_database.neo4j.runtime import Neo4jRuntime
from manju_database.postgresql.runtime import PostgresqlRuntime

_POSTGRESQL_ROLES = (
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


def test_loads_composition_settings_without_opening_a_runtime(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path)

    settings = load_composition_settings(
        environ={
            "MANJU_DATABASE_CONFIG": str(config_path),
            "PRIMARY_DSN": "postgresql://user:secret@db.example/manju",
            "GRAPH_URI": "bolt://graph.example:7687",
            "GRAPH_DATABASE": "neo4j",
            "GRAPH_USERNAME": "neo4j",
            "GRAPH_PASSWORD": "secret",
        }
    )

    assert settings.database_config_path == config_path
    assert settings.sql_storage_role == "property_store"
    assert settings.postgresql.connection_name == "primary"
    assert settings.postgresql.dsn == "postgresql://user:secret@db.example/manju"
    assert settings.neo4j is not None
    assert settings.neo4j.connection_name == "graph"
    assert settings.resource_search_vector_dimensions == 3
    assert settings.embedding is None


def test_embedding_configuration_drives_query_provider_and_vector_dimensions(
    tmp_path: Path,
) -> None:
    config_path = _write_config(tmp_path)
    settings = load_composition_settings(
        environ={
            "MANJU_DATABASE_CONFIG": str(config_path),
            "PRIMARY_DSN": "postgresql://user:secret@db.example/manju",
            "GRAPH_URI": "bolt://graph.example:7687",
            "GRAPH_DATABASE": "neo4j",
            "GRAPH_USERNAME": "neo4j",
            "GRAPH_PASSWORD": "secret",
            "MANJU_EMBEDDING_ENDPOINT": "https://embed.example/v1/embeddings",
            "MANJU_EMBEDDING_MODEL": "embed-v1",
            "MANJU_EMBEDDING_DIMENSIONS": "768",
            "MANJU_EMBEDDING_BATCH_SIZE": "32",
            "MANJU_QUERY_EMBEDDING_CACHE_SIZE": "99",
        }
    )

    assert settings.embedding is not None
    assert settings.embedding.endpoint == "https://embed.example/v1/embeddings"
    assert settings.embedding.model == "embed-v1"
    assert settings.embedding.dimensions == 768
    assert settings.embedding.batch_size == 32
    assert settings.resource_search_vector_dimensions == 768
    assert settings.query_embedding_cache_size == 99


def test_embedding_and_vector_index_dimensions_must_match(tmp_path: Path) -> None:
    config_path = _write_config(tmp_path)
    with pytest.raises(DatabaseConfigError, match="must match"):
        load_composition_settings(
            environ={
                "MANJU_DATABASE_CONFIG": str(config_path),
                "PRIMARY_DSN": "postgresql://db/manju",
                "GRAPH_URI": "bolt://graph.example:7687",
                "GRAPH_DATABASE": "neo4j",
                "GRAPH_USERNAME": "neo4j",
                "GRAPH_PASSWORD": "secret",
                "MANJU_EMBEDDING_ENDPOINT": "https://embed.example/v1/embeddings",
                "MANJU_EMBEDDING_MODEL": "embed-v1",
                "MANJU_EMBEDDING_DIMENSIONS": "768",
                "MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS": "3",
            }
        )


def test_custom_storage_role_must_be_configured_on_the_same_connection(
    tmp_path: Path,
) -> None:
    config_path = _write_config(
        tmp_path,
        extra_roles={"structured_data": "primary"},
    )

    settings = load_composition_settings(
        environ={
            "MANJU_DATABASE_CONFIG": str(config_path),
            "MANJU_SQL_STORAGE_ROLE": "structured_data",
            "PRIMARY_DSN": "postgresql://db/manju",
            "GRAPH_URI": "bolt://graph.example:7687",
            "GRAPH_DATABASE": "neo4j",
            "GRAPH_USERNAME": "neo4j",
            "GRAPH_PASSWORD": "secret",
        }
    )

    assert settings.sql_storage_role == "structured_data"


def test_rejects_authoritative_roles_split_across_connections(tmp_path: Path) -> None:
    config_path = _write_config(
        tmp_path,
        role_overrides={"resource_change_feed": "secondary"},
        include_secondary=True,
    )

    with pytest.raises(DatabaseConfigError, match="requires all authoritative roles"):
        load_composition_settings(
            environ={
                "MANJU_DATABASE_CONFIG": str(config_path),
                "PRIMARY_DSN": "postgresql://primary/manju",
                "SECONDARY_DSN": "postgresql://secondary/manju",
            }
        )


def test_rejects_resource_search_and_connection_graph_split_across_neo4j(
    tmp_path: Path,
) -> None:
    config_path = _write_config(
        tmp_path,
        role_overrides={"connection_graph": "graph_secondary"},
        include_secondary_graph=True,
    )

    with pytest.raises(DatabaseConfigError, match="must use one Neo4j connection"):
        load_composition_settings(
            environ={
                "MANJU_DATABASE_CONFIG": str(config_path),
                "PRIMARY_DSN": "postgresql://primary/manju",
                "GRAPH_URI": "bolt://graph.example:7687",
                "GRAPH_DATABASE": "neo4j",
                "GRAPH_USERNAME": "neo4j",
                "GRAPH_PASSWORD": "secret",
                "SECONDARY_GRAPH_URI": "bolt://secondary-graph.example:7687",
                "SECONDARY_GRAPH_DATABASE": "neo4j",
                "SECONDARY_GRAPH_USERNAME": "neo4j",
                "SECONDARY_GRAPH_PASSWORD": "secret",
            }
        )


@pytest.mark.parametrize(
    "environ, message",
    [
        ({}, "MANJU_DATABASE_CONFIG"),
        (
            {
                "MANJU_DATABASE_CONFIG": "/unused/config.toml",
                "MANJU_SQL_STORAGE_ROLE": "   ",
            },
            "MANJU_SQL_STORAGE_ROLE",
        ),
    ],
)
def test_rejects_missing_or_blank_composition_environment(
    environ: Mapping[str, str],
    message: str,
) -> None:
    with pytest.raises(DatabaseConfigError, match=message):
        load_composition_settings(environ=environ)


def test_one_runtime_is_shared_and_closed_after_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    runtimes: list[_FakeRuntime] = []

    def runtime_factory(settings: PostgresqlSettings) -> PostgresqlRuntime:
        events.append("construct")
        runtime = _FakeRuntime(settings, events)
        runtimes.append(runtime)
        return cast(PostgresqlRuntime, runtime)

    class SchemaManager:
        def __init__(self, runtime: PostgresqlRuntime) -> None:
            assert runtime is runtimes[0]

        async def verify(self) -> None:
            events.append("verify")

    monkeypatch.setattr(composition_module, "PostgresqlSchemaManager", SchemaManager)
    settings = _settings(tmp_path)

    async def exercise() -> None:
        async with open_application_services(
            settings,
            runtime_factory=runtime_factory,
        ) as services:
            assert isinstance(services, ApplicationServices)
            assert services._resource_registry._runtime is runtimes[0]  # noqa: SLF001
            assert services._definition_catalog._runtime is runtimes[0]  # noqa: SLF001
            assert services._domain_catalog._runtime is runtimes[0]  # noqa: SLF001
            assert services._structured_entity_query._runtime is runtimes[0]  # noqa: SLF001
            assert services._view_binding_catalog._runtime is runtimes[0]  # noqa: SLF001
            assert services.modeling._connection_commands._runtime is runtimes[0]  # noqa: SLF001
            events.append("yield")

    asyncio.run(exercise())

    assert len(runtimes) == 1
    assert events == ["construct", "open", "health", "verify", "yield", "close"]


def test_schema_verification_failure_closes_the_open_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    def runtime_factory(settings: PostgresqlSettings) -> PostgresqlRuntime:
        return cast(PostgresqlRuntime, _FakeRuntime(settings, events))

    class FailingSchemaManager:
        def __init__(self, runtime: PostgresqlRuntime) -> None:
            pass

        async def verify(self) -> None:
            events.append("verify")
            raise RuntimeError("schema drift")

    monkeypatch.setattr(
        composition_module,
        "PostgresqlSchemaManager",
        FailingSchemaManager,
    )
    settings = _settings(tmp_path)

    async def exercise() -> None:
        with pytest.raises(RuntimeError, match="schema drift"):
            async with open_application_services(
                settings,
                runtime_factory=runtime_factory,
            ):
                raise AssertionError("services must not be yielded")

    asyncio.run(exercise())

    assert events == ["open", "health", "verify", "close"]


def test_search_composition_opens_and_verifies_neo4j_after_postgresql(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    postgresql_runtimes: list[_NamedFakeRuntime] = []
    neo4j_runtimes: list[_NamedFakeRuntime] = []

    def postgresql_factory(settings: PostgresqlSettings) -> PostgresqlRuntime:
        runtime = _NamedFakeRuntime(settings, events, "postgresql")
        postgresql_runtimes.append(runtime)
        return cast(PostgresqlRuntime, runtime)

    def neo4j_factory(settings: Neo4jSettings) -> Neo4jRuntime:
        runtime = _NamedFakeRuntime(settings, events, "neo4j")
        neo4j_runtimes.append(runtime)
        return cast(Neo4jRuntime, runtime)

    class PostgresqlSchema:
        def __init__(self, runtime: PostgresqlRuntime) -> None:
            assert runtime is postgresql_runtimes[0]

        async def verify(self) -> None:
            events.append("postgresql-verify")

    class Neo4jSchema:
        def __init__(self, runtime: Neo4jRuntime, *, vector_dimensions: int) -> None:
            assert runtime is neo4j_runtimes[0]
            assert vector_dimensions == 3

        async def verify(self) -> None:
            events.append("neo4j-verify")

    monkeypatch.setattr(composition_module, "PostgresqlSchemaManager", PostgresqlSchema)
    monkeypatch.setattr(composition_module, "Neo4jSchemaManager", Neo4jSchema)
    settings = replace(
        _settings(tmp_path),
        neo4j=Neo4jSettings(
            connection_name="graph",
            uri="bolt://unused:7687",
            database="neo4j",
            username="neo4j",
            password="secret",
        ),
    )

    async def exercise() -> None:
        async with open_application_services(
            settings,
            runtime_factory=postgresql_factory,
            neo4j_runtime_factory=neo4j_factory,
        ) as services:
            assert services._resource_exact_lookup._runtime is postgresql_runtimes[0]  # noqa: SLF001
            assert services._resource_search._runtime is neo4j_runtimes[0]  # noqa: SLF001
            assert services._connection_graph._runtime is neo4j_runtimes[0]  # noqa: SLF001
            assert (
                services.modeling._connection_commands._runtime  # noqa: SLF001
                is postgresql_runtimes[0]
            )
            events.append("yield")

    asyncio.run(exercise())

    assert len(neo4j_runtimes) == 1
    assert events == [
        "postgresql-open",
        "postgresql-health",
        "postgresql-verify",
        "neo4j-open",
        "neo4j-health",
        "neo4j-verify",
        "yield",
        "neo4j-close",
        "postgresql-close",
    ]


class _FakeRuntime:
    def __init__(self, settings: PostgresqlSettings, events: list[str]) -> None:
        self.settings = settings
        self.events = events

    async def __aenter__(self) -> _FakeRuntime:
        self.events.append("open")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.events.append("close")

    async def health(self) -> None:
        self.events.append("health")


class _NamedFakeRuntime:
    def __init__(
        self,
        settings: PostgresqlSettings | Neo4jSettings,
        events: list[str],
        name: str,
    ) -> None:
        self.settings = settings
        self.events = events
        self.name = name

    async def __aenter__(self) -> _NamedFakeRuntime:
        self.events.append(f"{self.name}-open")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.events.append(f"{self.name}-close")

    async def health(self) -> None:
        self.events.append(f"{self.name}-health")


def _settings(tmp_path: Path) -> PostgresqlCompositionSettings:
    config_path = _write_config(tmp_path)
    return PostgresqlCompositionSettings(
        database_config_path=config_path,
        sql_storage_role="property_store",
        postgresql=PostgresqlSettings(
            connection_name="primary",
            dsn="postgresql://unused/manju",
        ),
    )


def _write_config(
    tmp_path: Path,
    *,
    role_overrides: Mapping[str, str] | None = None,
    extra_roles: Mapping[str, str] | None = None,
    include_secondary: bool = False,
    include_secondary_graph: bool = False,
) -> Path:
    bindings = {role: "primary" for role in _POSTGRESQL_ROLES}
    bindings["resource_search"] = "graph"
    bindings["connection_graph"] = "graph"
    bindings.update(role_overrides or {})
    bindings.update(extra_roles or {})
    role_lines = "\n".join(f'{role} = "{connection}"' for role, connection in bindings.items())
    secondary = (
        """

[connections.secondary]
adapter = "postgresql"
dsn_env = "SECONDARY_DSN"
"""
        if include_secondary
        else ""
    )
    secondary_graph = (
        """

[connections.graph_secondary]
adapter = "neo4j"
uri_env = "SECONDARY_GRAPH_URI"
database_env = "SECONDARY_GRAPH_DATABASE"
username_env = "SECONDARY_GRAPH_USERNAME"
password_env = "SECONDARY_GRAPH_PASSWORD"
"""
        if include_secondary_graph
        else ""
    )
    config_path = tmp_path / "database.toml"
    config_path.write_text(
        f"""
version = 1

[roles]
{role_lines}

[connections.primary]
adapter = "postgresql"
dsn_env = "PRIMARY_DSN"

[connections.graph]
adapter = "neo4j"
uri_env = "GRAPH_URI"
database_env = "GRAPH_DATABASE"
username_env = "GRAPH_USERNAME"
password_env = "GRAPH_PASSWORD"
{secondary}
{secondary_graph}
""".strip(),
        encoding="utf-8",
    )
    return config_path
