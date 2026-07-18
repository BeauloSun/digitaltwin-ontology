from __future__ import annotations

import argparse
import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from types import TracebackType
from typing import cast

import pytest

from manju_backend import resource_projection_cli as cli_module
from manju_backend import resource_projection_composition as composition_module
from manju_backend.resource_projection_composition import (
    ResourceProjectionCompositionSettings,
    load_resource_projection_settings,
    open_resource_projection_worker,
)
from manju_backend.resource_projection_worker import ResourceProjectionBatchResult
from manju_backend.semantic_projection_composition import load_semantic_projection_settings
from manju_database.config import DatabaseConfigError, Neo4jSettings, PostgresqlSettings
from manju_database.neo4j import Neo4jRuntime
from manju_database.postgresql import PostgresqlRuntime


def test_load_projection_settings_resolves_roles_and_worker_controls(tmp_path: Path) -> None:
    config = _write_config(tmp_path)

    settings = load_resource_projection_settings(
        environ={
            **_connection_environment(config),
            "MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS": "3",
            "MANJU_RESOURCE_PROJECTOR_CONSUMER": "local-projector",
            "MANJU_RESOURCE_PROJECTOR_BATCH_SIZE": "25",
            "MANJU_RESOURCE_PROJECTOR_LEASE_SECONDS": "90",
            "MANJU_RESOURCE_PROJECTOR_POLL_INTERVAL_SECONDS": "0.25",
        }
    )

    assert settings.postgresql.connection_name == "platform"
    assert settings.neo4j.connection_name == "graph"
    assert settings.consumer == "local-projector"
    assert settings.batch_size == 25
    assert settings.lease_seconds == 90
    assert settings.poll_interval_seconds == 0.25


def test_all_worker_compositions_infer_one_vector_dimension_from_embedding_config(
    tmp_path: Path,
) -> None:
    config = _write_config(tmp_path)
    environment = {
        **_connection_environment(config),
        "MANJU_EMBEDDING_ENDPOINT": "https://embed.example/v1/embeddings",
        "MANJU_EMBEDDING_MODEL": "embed-v2",
        "MANJU_EMBEDDING_DIMENSIONS": "768",
    }

    mechanical = load_resource_projection_settings(environ=environment)
    semantic = load_semantic_projection_settings(environ=environment)

    assert mechanical.vector_dimensions == 768
    assert semantic.vector_dimensions == 768
    assert semantic.embedding.dimensions == 768


def test_projection_settings_reject_split_postgresql_authority(tmp_path: Path) -> None:
    config = _write_config(tmp_path, split_change_feed=True)
    environment = {
        **_connection_environment(config),
        "SECONDARY_DSN": "postgresql://secondary/manju",
    }

    with pytest.raises(DatabaseConfigError, match="one PostgreSQL consistency boundary"):
        load_resource_projection_settings(environ=environment)


def test_projection_composition_opens_verifies_and_closes_both_databases(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    postgresql_runtimes: list[_Runtime] = []
    neo4j_runtimes: list[_Runtime] = []

    def postgresql_factory(settings: PostgresqlSettings) -> PostgresqlRuntime:
        runtime = _Runtime(settings, events, "postgresql")
        postgresql_runtimes.append(runtime)
        return cast(PostgresqlRuntime, runtime)

    def neo4j_factory(settings: Neo4jSettings) -> Neo4jRuntime:
        runtime = _Runtime(settings, events, "neo4j")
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
    settings = _settings(tmp_path)

    async def exercise() -> None:
        async with open_resource_projection_worker(
            settings,
            postgresql_runtime_factory=postgresql_factory,
            neo4j_runtime_factory=neo4j_factory,
        ) as worker:
            assert worker._change_feed._runtime is postgresql_runtimes[0]  # noqa: SLF001
            assert worker._resource_registry._runtime is postgresql_runtimes[0]  # noqa: SLF001
            assert worker._domain_catalog._runtime is postgresql_runtimes[0]  # noqa: SLF001
            assert worker._connection_commands._runtime is neo4j_runtimes[0]  # noqa: SLF001
            assert worker._projection_writer._runtime is neo4j_runtimes[0]  # noqa: SLF001
            events.append("yield")

    asyncio.run(exercise())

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


def test_once_cli_command_uses_composed_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_worker = _CliWorker()

    @asynccontextmanager
    async def open_fake(
        _settings: ResourceProjectionCompositionSettings,
    ) -> AsyncIterator[_CliWorker]:
        yield fake_worker

    monkeypatch.setattr(cli_module, "open_resource_projection_worker", open_fake)
    arguments = argparse.Namespace(command="once", max_batches=None)

    exit_code = asyncio.run(cli_module._execute(arguments, _settings(tmp_path)))

    assert exit_code == 0
    assert fake_worker.calls == 1
    assert "claimed=4 projected=3" in capsys.readouterr().out


class _Runtime:
    def __init__(
        self,
        settings: PostgresqlSettings | Neo4jSettings,
        events: list[str],
        name: str,
    ) -> None:
        self.settings = settings
        self.events = events
        self.name = name

    async def __aenter__(self) -> _Runtime:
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


class _CliWorker:
    def __init__(self) -> None:
        self.calls = 0

    async def process_once(self) -> ResourceProjectionBatchResult:
        self.calls += 1
        return ResourceProjectionBatchResult(claimed_count=4, projected_resource_count=3)


def _settings(tmp_path: Path) -> ResourceProjectionCompositionSettings:
    return ResourceProjectionCompositionSettings(
        database_config_path=tmp_path / "database.toml",
        postgresql=PostgresqlSettings(
            connection_name="platform",
            dsn="postgresql://unused/manju",
        ),
        neo4j=Neo4jSettings(
            connection_name="graph",
            uri="bolt://unused:7687",
            database="neo4j",
            username="neo4j",
            password="secret",
        ),
    )


def _connection_environment(config: Path) -> Mapping[str, str]:
    return {
        "MANJU_DATABASE_CONFIG": str(config),
        "PRIMARY_DSN": "postgresql://primary/manju",
        "GRAPH_URI": "bolt://graph:7687",
        "GRAPH_DATABASE": "neo4j",
        "GRAPH_USERNAME": "neo4j",
        "GRAPH_PASSWORD": "secret",
    }


def _write_config(tmp_path: Path, *, split_change_feed: bool = False) -> Path:
    change_feed = "secondary" if split_change_feed else "platform"
    secondary = (
        """
[connections.secondary]
adapter = "postgresql"
dsn_env = "SECONDARY_DSN"
"""
        if split_change_feed
        else ""
    )
    path = tmp_path / "database.toml"
    path.write_text(
        f"""
version = 1

[roles]
resource_registry = "platform"
domain_catalog = "platform"
resource_change_feed = "{change_feed}"
resource_search = "graph"

[connections.platform]
adapter = "postgresql"
dsn_env = "PRIMARY_DSN"

[connections.graph]
adapter = "neo4j"
uri_env = "GRAPH_URI"
database_env = "GRAPH_DATABASE"
username_env = "GRAPH_USERNAME"
password_env = "GRAPH_PASSWORD"
{secondary}
""".strip(),
        encoding="utf-8",
    )
    return path
