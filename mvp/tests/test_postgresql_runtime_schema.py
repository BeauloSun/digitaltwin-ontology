from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, cast

import pytest
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from manju_backend.ports import (
    PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
)
from manju_database.config import PostgresqlSettings
from manju_database.postgresql import schema as schema_module
from manju_database.postgresql.runtime import PostgresqlRuntime
from manju_database.postgresql.schema import (
    PostgresqlSchemaError,
    PostgresqlSchemaManager,
)


class _AsyncContext(AbstractAsyncContextManager[Any]):
    def __init__(self, value: Any) -> None:
        self.value = value

    async def __aenter__(self) -> Any:
        return self.value

    async def __aexit__(self, *_: object) -> None:
        return None


class _FakeCursor:
    def __init__(self, connection: _FakeConnection) -> None:
        self._connection = connection
        self._rows: list[dict[str, Any]] = []
        self.description: object | None = None
        self.rowcount = 0

    async def __aenter__(self) -> _FakeCursor:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> None:
        query_text = str(query)
        self._connection.calls.append((query_text, parameters))
        if query_text.lstrip().startswith("SELECT"):
            self.description = object()
            self._rows = [{"resource_id": "resource-1"}]
            self.rowcount = 1
        elif "RETURNING" in query_text:
            self.description = object()
            self._rows = [{"resource_id": "resource-2"}]
            self.rowcount = 1

    async def executemany(
        self,
        query: object,
        parameter_sets: Sequence[Mapping[str, Any] | Sequence[Any]],
    ) -> None:
        self._connection.calls.extend((str(query), values) for values in parameter_sets)
        self.rowcount = len(parameter_sets)

    async def fetchall(self) -> list[dict[str, Any]]:
        return self._rows

    async def fetchone(self) -> dict[str, Any] | None:
        return None if not self._rows else self._rows[0]


class _FakeConnection:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Mapping[str, Any] | Sequence[Any] | None]] = []
        self.transaction_entries = 0

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def transaction(self) -> _AsyncContext:
        self.transaction_entries += 1
        return _AsyncContext(None)


class _FakePool:
    def __init__(self, connection: _FakeConnection) -> None:
        self._connection = connection

    def connection(self, *, timeout: float) -> _AsyncContext:
        assert timeout == 5.0
        return _AsyncContext(self._connection)


def _runtime() -> tuple[PostgresqlRuntime, _FakeConnection]:
    runtime = PostgresqlRuntime(
        PostgresqlSettings(
            connection_name="platform_postgres",
            dsn="postgresql://unused",
            pool_timeout_seconds=5,
        )
    )
    connection = _FakeConnection()
    runtime._pool = cast(  # noqa: SLF001
        AsyncConnectionPool[AsyncConnection[dict[str, Any]]],
        _FakePool(connection),
    )
    return runtime, connection


def test_runtime_materializes_queries_inside_explicit_transactions() -> None:
    runtime, connection = _runtime()

    read_records = asyncio.run(runtime.execute_read("SELECT resource_id FROM resources"))
    write_records = asyncio.run(
        runtime.execute_write("INSERT INTO resources DEFAULT VALUES RETURNING resource_id")
    )

    assert read_records == ({"resource_id": "resource-1"},)
    assert write_records == ({"resource_id": "resource-2"},)
    assert connection.transaction_entries == 2
    assert connection.calls[0][0] == ("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    assert connection.calls[1][0].startswith("SELECT")
    assert connection.calls[2][0].startswith("INSERT")


def test_runtime_constructs_pool_without_implicit_open(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[_LifecyclePool] = []

    class PoolFactory(_LifecyclePool):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(kwargs)
            created.append(self)

    monkeypatch.setattr("manju_database.postgresql.runtime.AsyncConnectionPool", PoolFactory)
    runtime = PostgresqlRuntime(
        PostgresqlSettings(
            connection_name="platform_postgres",
            dsn="postgresql://db/manju",
            connect_timeout_seconds=7,
            pool_min_size=2,
            pool_max_size=8,
        )
    )

    asyncio.run(runtime.open())
    asyncio.run(runtime.close())

    assert created[0].kwargs["open"] is False
    assert created[0].kwargs["min_size"] == 2
    assert created[0].kwargs["max_size"] == 8
    assert created[0].events == ["open", ("wait", 7), "close"]


class _LifecyclePool:
    def __init__(self, kwargs: dict[str, Any]) -> None:
        self.kwargs = kwargs
        self.events: list[str | tuple[str, float]] = []

    async def open(self) -> None:
        self.events.append("open")

    async def wait(self, *, timeout: float) -> None:  # noqa: ASYNC109
        self.events.append(("wait", timeout))

    async def close(self) -> None:
        self.events.append("close")


class _SchemaTransaction:
    def __init__(self, *, schema_version: int | None) -> None:
        self.statements: list[str] = []
        self.calls: list[tuple[str, Mapping[str, Any] | Sequence[Any] | None]] = []
        self.schema_version = schema_version

    async def execute(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> int:
        query_text = str(query)
        self.statements.append(query_text)
        self.calls.append((query_text, parameters))
        if "INSERT INTO manju.schema_versions(component, version)" in query_text:
            assert isinstance(parameters, Mapping)
            self.schema_version = int(parameters["version"])
        elif "UPDATE manju.schema_versions" in query_text:
            assert isinstance(parameters, Mapping)
            self.schema_version = int(parameters["version"])
        return 0

    async def fetch_one(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> dict[str, Any] | None:
        query_text = str(query)
        self.calls.append((query_text, parameters))
        assert "SELECT version" in query_text
        assert "FOR UPDATE" in query_text
        if self.schema_version is None:
            return None
        return {"version": self.schema_version}


class _SchemaRuntime:
    def __init__(
        self,
        *,
        complete: bool = True,
        schema_version: int | None = 1,
    ) -> None:
        self.complete = complete
        self.transaction = _SchemaTransaction(schema_version=schema_version)

    async def run_write(self, operation: Any) -> Any:
        return await operation(self.transaction)

    async def execute_read(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        query_text = str(query)
        if "information_schema.tables" in query_text:
            tables = schema_module._EXPECTED_TABLE_COLUMNS  # noqa: SLF001
            if not self.complete:
                tables = {name: columns for name, columns in tables.items() if name != "entities"}
            return tuple({"table_name": name} for name in sorted(tables))
        if "information_schema.columns" in query_text:
            return tuple(
                {"table_name": table, "column_name": column}
                for table, columns in schema_module._EXPECTED_TABLE_COLUMNS.items()  # noqa: SLF001
                if self.complete or table != "entities"
                for column in sorted(columns)
            )
        if "pg_catalog.pg_indexes" in query_text:
            return tuple(
                {"name": name}
                for name in sorted(schema_module._EXPECTED_INDEXES)  # noqa: SLF001
            )
        if "information_schema.table_constraints" in query_text:
            return tuple(
                {"name": name}
                for name in sorted(schema_module._EXPECTED_CONSTRAINTS)  # noqa: SLF001
            )
        if "schema_versions" in query_text:
            if self.transaction.schema_version is None:
                return ()
            return ({"version": self.transaction.schema_version},)
        raise AssertionError(f"unexpected schema query: {query_text}")


def test_schema_migration_is_atomic_and_uses_only_concrete_resource_types() -> None:
    runtime = _SchemaRuntime()
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    inspection = asyncio.run(manager.migrate())

    assert inspection.ready
    assert inspection.schema_version == 6
    assert runtime.transaction.schema_version == 6
    ddl = "\n".join(runtime.transaction.statements)
    assert "CREATE SCHEMA IF NOT EXISTS topic_data" in ddl
    assert "CREATE TABLE IF NOT EXISTS topic_data." not in ddl
    resource_ddl = next(
        statement
        for statement in runtime.transaction.statements
        if "CREATE TABLE IF NOT EXISTS manju.resources" in statement
    )
    assert "'entity', 'project', 'topic', 'topic_template'" in resource_ddl
    assert "'domain'" not in resource_ddl
    assert "'definition'" not in resource_ddl
    assert "resource_projection_outbox" in ddl
    assert "CREATE INDEX IF NOT EXISTS resources_normalized_name_idx" in ddl
    assert "ON manju.resources((lower(btrim(name))), resource_type, status, resource_id)" in ddl
    assert "CREATE UNIQUE INDEX IF NOT EXISTS connection_types_normalized_name_unique" in ddl
    assert "btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))" in ddl
    assert "WHERE resource_type = 'connection_type'" in ddl


def test_schema_v4_adds_authoritative_connections_and_projection_outbox() -> None:
    runtime = _SchemaRuntime(schema_version=3)
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    inspection = asyncio.run(manager.migrate())

    assert inspection.ready
    connection_ddl = next(
        statement
        for statement in runtime.transaction.statements
        if "CREATE TABLE IF NOT EXISTS manju.connections" in statement
    )
    assert "PRIMARY KEY (" in connection_ddl
    assert "source_resource_id" in connection_ddl
    assert "connection_type_resource_id" in connection_ddl
    assert "target_resource_id" in connection_ddl
    assert connection_ddl.count("ON DELETE RESTRICT") == 3
    assert "state IN ('active', 'deleted')" in connection_ddl
    assert "authority_revision bigint NOT NULL CHECK (authority_revision > 0)" in connection_ddl
    assert "jsonb_typeof(provenance_refs) = 'array'" in connection_ddl

    outbox_ddl = next(
        statement
        for statement in runtime.transaction.statements
        if "CREATE TABLE IF NOT EXISTS manju.connection_projection_outbox" in statement
    )
    assert "claim_token text" in outbox_ddl
    assert "lease_expires_at timestamptz" in outbox_ddl
    assert "REFERENCES manju.connections" in outbox_ddl
    assert "ON DELETE RESTRICT" in outbox_ddl

    unique_index = next(
        statement
        for statement in runtime.transaction.statements
        if "connection_projection_outbox_revision_unique" in statement
    )
    assert (
        "source_resource_id, connection_type_resource_id, "
        "target_resource_id, authority_revision"
    ) in unique_index
    assert runtime.transaction.schema_version == 6


def test_schema_v5_adds_audited_semantic_cards_and_independent_work_queues() -> None:
    runtime = _SchemaRuntime(schema_version=4)
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    inspection = asyncio.run(manager.migrate())

    assert inspection.ready
    ddl = "\n".join(runtime.transaction.statements)
    assert "CREATE TABLE IF NOT EXISTS manju.semantic_card_generation_jobs" in ddl
    assert "CREATE TABLE IF NOT EXISTS manju.semantic_card_versions" in ddl
    assert "CREATE TABLE IF NOT EXISTS manju.semantic_card_heads" in ddl
    assert "CREATE TABLE IF NOT EXISTS manju.semantic_card_projection_outbox" in ddl
    versions = next(
        statement
        for statement in runtime.transaction.statements
        if "CREATE TABLE IF NOT EXISTS manju.semantic_card_versions" in statement
    )
    assert "PRIMARY KEY (resource_id, card_version)" in versions
    assert "generation_job_id bigint NOT NULL" in versions
    assert "card jsonb NOT NULL" in versions
    assert "source_input_hash text NOT NULL" in versions
    assert "card_content_hash text NOT NULL" in versions
    assert "embedding_content_hash text NOT NULL" in versions
    heads = next(
        statement
        for statement in runtime.transaction.statements
        if "CREATE TABLE IF NOT EXISTS manju.semantic_card_heads" in statement
    )
    assert "FOREIGN KEY (resource_id, card_version)" in heads
    assert "ON DELETE RESTRICT" in heads
    assert "semantic_card_generation_jobs_pending_idx" in ddl
    assert "semantic_card_projection_outbox_pending_idx" in ddl
    assert runtime.transaction.schema_version == 6


def test_schema_v6_adds_singleton_generator_profile_fence_to_v5() -> None:
    runtime = _SchemaRuntime(schema_version=5)
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    inspection = asyncio.run(manager.migrate())

    assert inspection.ready
    ddl = "\n".join(runtime.transaction.statements)
    assert (
        "CREATE TABLE IF NOT EXISTS manju.semantic_card_generator_profile_state"
        in ddl
    )
    assert "activation_revision bigint NOT NULL" in ddl
    assert "ALTER COLUMN activation_revision SET NOT NULL" in ddl
    assert "completion_reason = 'profile_deactivated'" in ddl
    assert "generator_profile_hash, activation_revision" in ddl
    assert runtime.transaction.schema_version == 6


def test_schema_v3_seeds_system_hierarchy_connection_types_and_backfills_v1() -> None:
    runtime = _SchemaRuntime(schema_version=1)
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    inspection = asyncio.run(manager.migrate())

    assert inspection.ready
    expected_seeds = (
        (
            str(PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID),
            "Project contains Project",
            "project",
        ),
        (
            str(TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID),
            "Topic contains Topic",
            "topic",
        ),
    )
    for resource_id, name, domain_type in expected_seeds:
        statements = [
            statement for statement in runtime.transaction.statements if resource_id in statement
        ]
        assert len(statements) == 4

        resource_seed = next(
            statement for statement in statements if "INSERT INTO manju.resources" in statement
        )
        assert name in resource_seed
        assert "'connection_type'" in resource_seed
        assert "'active', 1" in resource_seed
        assert "ON CONFLICT (resource_id) DO NOTHING" in resource_seed

        expected_spec = json.dumps(
            {
                "directionality": "directed",
                "allowed_source_types": [domain_type],
                "allowed_target_types": [domain_type],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        expected_hash = hashlib.sha256(expected_spec.encode("utf-8")).hexdigest()
        definition_seed = next(
            statement
            for statement in statements
            if "INSERT INTO manju.definition_versions" in statement
        )
        assert expected_spec in definition_seed
        assert expected_hash in definition_seed
        assert "ON CONFLICT (resource_id, version) DO NOTHING" in definition_seed

        outbox_seed = next(
            statement
            for statement in statements
            if "INSERT INTO manju.resource_projection_outbox" in statement
        )
        assert '"reason":"system_definition_bootstrap"' in outbox_seed
        assert "ON CONFLICT (resource_id, source_version, event_type) DO NOTHING" in (outbox_seed)

        conflict_guard = next(statement for statement in statements if "DO $manju$" in statement)
        assert expected_hash in conflict_guard
        assert "reserved Manju hierarchy ConnectionType conflicts" in conflict_guard

    backfills = [
        statement
        for statement in runtime.transaction.statements
        if "schema_v2_hierarchy_backfill" in statement
    ]
    assert len(backfills) == 1
    backfill = backfills[0]
    assert "project.parent_project_resource_id IS NOT NULL" in backfill
    assert "topic.parent_topic_resource_id IS NOT NULL" in backfill
    assert "ON CONFLICT (resource_id, source_version, event_type) DO UPDATE" in backfill
    assert "completed_at = NULL" in backfill

    version_updates = [
        parameters
        for query, parameters in runtime.transaction.calls
        if "UPDATE manju.schema_versions" in query
    ]
    assert version_updates == [{"component": "core", "version": 6}]


def test_schema_v3_rerun_does_not_repeat_hierarchy_backfill() -> None:
    runtime = _SchemaRuntime(schema_version=1)
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    asyncio.run(manager.migrate())
    first_run_statement_count = len(runtime.transaction.statements)
    asyncio.run(manager.migrate())

    assert runtime.transaction.schema_version == 6
    assert (
        sum(
            "schema_v2_hierarchy_backfill" in statement
            for statement in runtime.transaction.statements
        )
        == 1
    )
    second_run_statements = runtime.transaction.statements[first_run_statement_count:]
    assert all(
        "schema_v2_hierarchy_backfill" not in statement for statement in second_run_statements
    )
    assert all(
        "UPDATE manju.schema_versions" not in statement for statement in second_run_statements
    )


def test_schema_migration_rejects_a_database_newer_than_this_build() -> None:
    runtime = _SchemaRuntime(schema_version=7)
    manager = PostgresqlSchemaManager(runtime)  # type: ignore[arg-type]

    with pytest.raises(PostgresqlSchemaError, match=r"7 > 6"):
        asyncio.run(manager.migrate())

    assert runtime.transaction.schema_version == 7
    assert all(
        "schema_v2_hierarchy_backfill" not in statement
        for statement in runtime.transaction.statements
    )


def test_schema_verify_reports_missing_table() -> None:
    manager = PostgresqlSchemaManager(_SchemaRuntime(complete=False))  # type: ignore[arg-type]

    with pytest.raises(PostgresqlSchemaError, match="missing_tables=entities"):
        asyncio.run(manager.verify())
