from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import pytest
from psycopg import sql

from manju_backend.ports import (
    ConnectionDirectionality,
    ConnectionTypeSpec,
    CreateConnectionType,
    CreateEntity,
    CreateSqlTopic,
    CreateTopicTemplate,
    DefinitionRef,
    DefinitionWriteStatus,
    DomainWriteStatus,
    PropertyDefinition,
    PropertyKind,
    PropertyValue,
    ResourceId,
    ResourceListRequest,
    ResourceStatus,
    ResourceType,
    StorageKind,
    TopicTemplateSpec,
    UpdateEntityProperties,
)
from manju_database.postgresql.definition_model import (
    PostgresqlDefinitionCatalog,
    PostgresqlDefinitionCommands,
)
from manju_database.postgresql.domain_model import PostgresqlDomainCommands
from manju_database.postgresql.resource_registry import PostgresqlResourceRegistry


class _StubTransaction:
    def __init__(self) -> None:
        self.fetch_one_calls: list[tuple[str, Any]] = []
        self.execute_calls: list[tuple[str, Any]] = []
        self.fetch_one_handler: Callable[[str, Any], dict[str, Any] | None] = (
            lambda _query, _parameters: None
        )
        self.execute_handler: Callable[[str, Any], int] = lambda _query, _parameters: 1

    async def fetch_one(self, query: object, parameters: Any = None) -> dict[str, Any] | None:
        text = _query_text(query)
        self.fetch_one_calls.append((text, parameters))
        return self.fetch_one_handler(text, parameters)

    async def execute(self, query: object, parameters: Any = None) -> int:
        text = _query_text(query)
        self.execute_calls.append((text, parameters))
        return self.execute_handler(text, parameters)


class _StubRuntime:
    def __init__(self) -> None:
        self.transaction = _StubTransaction()
        self.read_calls: list[tuple[str, Any]] = []
        self.read_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.write_transactions = 0

    async def execute_read(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        text = _query_text(query)
        self.read_calls.append((text, parameters))
        return self.read_handler(text, parameters)

    async def run_write(
        self,
        operation: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        self.write_transactions += 1
        return await operation(self.transaction)


def test_resource_registry_reads_bounded_page_with_opaque_cursor() -> None:
    runtime = _StubRuntime()
    runtime.read_handler = lambda _query, _parameters: (
        _resource_record("resource-a", "entity"),
        _resource_record("resource-b", "topic"),
        _resource_record("resource-c", "project"),
    )
    registry = PostgresqlResourceRegistry(runtime)  # type: ignore[arg-type]

    page = asyncio.run(registry.list_resources(ResourceListRequest(limit=2)))

    assert [item.resource_id for item in page.items] == ["resource-a", "resource-b"]
    assert page.next_cursor is not None
    assert "resource-b" not in page.next_cursor
    assert runtime.read_calls[0][1]["fetch_limit"] == 3

    runtime.read_handler = lambda _query, _parameters: ()
    asyncio.run(registry.list_resources(ResourceListRequest(cursor=page.next_cursor, limit=2)))
    assert runtime.read_calls[1][1]["after_resource_id"] == "resource-b"

    with pytest.raises(ValueError, match="cursor is invalid"):
        asyncio.run(registry.list_resources(ResourceListRequest(cursor="not-a-cursor")))


def test_definition_create_appends_version_and_outbox_in_one_transaction() -> None:
    runtime = _StubRuntime()

    def fetch_one(query: str, parameters: Any) -> dict[str, Any] | None:
        assert "INSERT INTO manju.resources" in query
        return _resource_record(parameters["resource_id"], parameters["resource_type"])

    runtime.transaction.fetch_one_handler = fetch_one
    commands = PostgresqlDefinitionCommands(runtime)  # type: ignore[arg-type]
    malicious_property_key = 'name"); DROP TABLE manju.resources; --'
    outcome = asyncio.run(
        commands.create_topic_template(
            CreateTopicTemplate(
                resource_id=ResourceId("template-1"),
                name="Employees",
                description="",
                status=ResourceStatus("active"),
                spec=TopicTemplateSpec(
                    storage_kind=StorageKind.SQL,
                    properties=(
                        PropertyDefinition(
                            key=malicious_property_key,
                            label="Name",
                            kind=PropertyKind.TEXT,
                            required=True,
                        ),
                    ),
                ),
            )
        )
    )

    assert outcome.status is DefinitionWriteStatus.CREATED
    assert outcome.snapshot is not None
    assert outcome.snapshot.current_ref == DefinitionRef(ResourceId("template-1"), 1)
    assert runtime.write_transactions == 1
    version_call = next(
        call
        for call in runtime.transaction.execute_calls
        if "INSERT INTO manju.definition_versions" in call[0]
    )
    assert malicious_property_key not in version_call[0]
    assert (
        json.loads(version_call[1]["spec_json"])["properties"][0]["key"] == malicious_property_key
    )
    outbox_call = next(
        call
        for call in runtime.transaction.execute_calls
        if "resource_projection_outbox" in call[0]
    )
    assert outbox_call[1]["event_type"] == "upsert"
    assert json.loads(outbox_call[1]["payload_json"])["reason"] == "definition_created"


def test_connection_type_create_classifies_normalized_name_conflict() -> None:
    runtime = _StubRuntime()

    def fetch_one(query: str, _parameters: Any) -> dict[str, Any] | None:
        if "INSERT INTO manju.resources" in query:
            assert "ON CONFLICT DO NOTHING" in query
            return None
        if "WHERE resource_id =" in query:
            return None
        if "btrim(regexp_replace(name" in query:
            return _resource_record("connection-type-existing", "connection_type")
        raise AssertionError(f"unexpected query: {query}")

    runtime.transaction.fetch_one_handler = fetch_one
    commands = PostgresqlDefinitionCommands(runtime)  # type: ignore[arg-type]
    outcome = asyncio.run(
        commands.create_connection_type(
            CreateConnectionType(
                resource_id=ResourceId("connection-type-new"),
                name="  Member   Of ",
                description="",
                status=ResourceStatus("active"),
                spec=ConnectionTypeSpec(
                    ConnectionDirectionality.DIRECTED,
                    frozenset({ResourceType("entity")}),
                    frozenset({ResourceType("project")}),
                ),
            )
        )
    )

    assert outcome.status is DefinitionWriteStatus.NAME_CONFLICT
    assert outcome.existing_resource_id == "connection-type-existing"
    assert runtime.transaction.execute_calls == []


def test_definition_catalog_rejects_spec_content_hash_mismatch() -> None:
    runtime = _StubRuntime()
    runtime.read_handler = lambda _query, _parameters: (
        {
            "resource_id": "template-1",
            "version": 1,
            "resource_type": "topic_template",
            "spec": {"storage_kind": "sql", "properties": []},
            "content_hash": "not-the-spec-hash",
        },
    )
    catalog = PostgresqlDefinitionCatalog(runtime)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="content hash"):
        asyncio.run(catalog.get_definition_versions((DefinitionRef(ResourceId("template-1"), 1),)))


def test_sql_topic_creates_only_system_named_physical_identifiers() -> None:
    runtime = _StubRuntime()
    malicious_key = 'full_name"); DROP SCHEMA manju CASCADE; --'
    template_spec = {
        "storage_kind": "sql",
        "properties": [
            {
                "key": malicious_key,
                "label": "Full name",
                "kind": "text",
                "required": True,
            },
            {
                "key": "age",
                "label": "Age",
                "kind": "integer",
                "required": False,
            },
        ],
    }

    def fetch_one(query: str, parameters: Any) -> dict[str, Any] | None:
        if "FROM manju.definition_versions AS definition" in query:
            return {"resource_type": "topic_template", "spec": template_spec}
        if "INSERT INTO manju.resources" in query:
            return _resource_record(parameters["resource_id"], parameters["resource_type"])
        raise AssertionError(query)

    runtime.transaction.fetch_one_handler = fetch_one
    commands = PostgresqlDomainCommands(runtime)  # type: ignore[arg-type]
    outcome = asyncio.run(
        commands.create_sql_topic(
            CreateSqlTopic(
                resource_id=ResourceId("topic-1"),
                name="Employees",
                description="",
                status=ResourceStatus("active"),
                template_ref=DefinitionRef(ResourceId("template-1"), 7),
                storage_role="structured_data",
            )
        )
    )

    assert outcome.status is DomainWriteStatus.CREATED
    assert runtime.write_transactions == 1
    ddl = next(
        query
        for query, _parameters in runtime.transaction.execute_calls
        if query.startswith("CREATE TABLE")
    )
    assert '"topic_data"."topic_' in ddl
    assert '"p_0001" text NOT NULL' in ddl
    assert '"p_0002" bigint' in ddl
    assert malicious_key not in ddl
    binding_call = next(
        call
        for call in runtime.transaction.execute_calls
        if "INSERT INTO manju.topic_storage_bindings" in call[0]
    )
    configuration = json.loads(binding_call[1]["configuration_json"])
    assert configuration["property_columns"][0]["property_key"] == malicious_key
    assert configuration["property_columns"][0]["column_name"] == "p_0001"
    assert binding_call[1]["connection_role"] == "structured_data"


def test_entity_create_validates_closed_schema_before_atomic_writes() -> None:
    runtime = _StubRuntime()
    topic_context = {
        "topic_resource_id": "topic-1",
        "topic_template_resource_id": "template-1",
        "topic_template_version": 1,
        "storage_kind": "sql",
        "connection_role": "structured_data",
        "namespace": "topic_0123456789abcdef0123456789abcdef",
        "configuration": {
            "property_columns": [
                {
                    "property_key": "name",
                    "column_name": "p_0001",
                    "kind": "text",
                    "required": True,
                }
            ]
        },
        "spec": {
            "storage_kind": "sql",
            "properties": [
                {
                    "key": "name",
                    "label": "Name",
                    "kind": "text",
                    "required": True,
                }
            ],
        },
    }

    def fetch_one(query: str, parameters: Any) -> dict[str, Any] | None:
        if "FROM manju.topics AS topic" in query:
            return topic_context
        if "INSERT INTO manju.resources" in query:
            return _resource_record(parameters["resource_id"], parameters["resource_type"])
        raise AssertionError(query)

    runtime.transaction.fetch_one_handler = fetch_one
    commands = PostgresqlDomainCommands(runtime)  # type: ignore[arg-type]
    outcome = asyncio.run(
        commands.create_entity(
            CreateEntity(
                resource_id=ResourceId("entity-1"),
                topic_resource_id=ResourceId("topic-1"),
                name="Ada",
                description="",
                status=ResourceStatus("active"),
                property_values=(PropertyValue("name", "Ada"),),
            )
        )
    )

    assert outcome.status is DomainWriteStatus.CREATED
    assert runtime.write_transactions == 1
    assert any(
        "INSERT INTO manju.entities" in call[0] for call in runtime.transaction.execute_calls
    )
    property_call = next(
        call
        for call in runtime.transaction.execute_calls
        if call[0].startswith('INSERT INTO "topic_data"')
    )
    assert '"p_0001"' in property_call[0]
    assert property_call[1] == ["entity-1", "Ada"]
    assert runtime.transaction.execute_calls[-1][1]["event_type"] == "upsert"

    invalid_runtime = _StubRuntime()
    invalid_runtime.transaction.fetch_one_handler = lambda query, _parameters: (
        topic_context if "FROM manju.topics AS topic" in query else None
    )
    invalid_commands = PostgresqlDomainCommands(invalid_runtime)  # type: ignore[arg-type]
    invalid = asyncio.run(
        invalid_commands.create_entity(
            CreateEntity(
                resource_id=ResourceId("entity-2"),
                topic_resource_id=ResourceId("topic-1"),
                name="Ada",
                description="",
                status=ResourceStatus("active"),
                property_values=(PropertyValue("unknown", "value"),),
            )
        )
    )
    assert invalid.status is DomainWriteStatus.INVALID_PROPERTIES
    assert invalid_runtime.transaction.execute_calls == []
    assert all(
        "INSERT INTO manju.resources" not in query
        for query, _parameters in invalid_runtime.transaction.fetch_one_calls
    )


def test_required_property_cannot_be_unset() -> None:
    runtime = _StubRuntime()
    current = {
        **_resource_record("entity-1", "entity"),
        "owning_topic_resource_id": "topic-1",
        "storage_kind": "sql",
        "connection_role": "structured_data",
        "namespace": "topic_0123456789abcdef0123456789abcdef",
        "configuration": {
            "property_columns": [
                {
                    "property_key": "name",
                    "column_name": "p_0001",
                    "kind": "text",
                    "required": True,
                }
            ]
        },
        "spec": {
            "storage_kind": "sql",
            "properties": [
                {
                    "key": "name",
                    "label": "Name",
                    "kind": "text",
                    "required": True,
                }
            ],
        },
    }
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: current
    commands = PostgresqlDomainCommands(runtime)  # type: ignore[arg-type]

    outcome = asyncio.run(
        commands.update_entity_properties(
            UpdateEntityProperties(
                entity_resource_id=ResourceId("entity-1"),
                expected_source_version=1,
                unset_property_keys=("name",),
            )
        )
    )

    assert outcome.status is DomainWriteStatus.INVALID_PROPERTIES
    assert runtime.transaction.execute_calls == []


def test_sql_property_validation_rejects_values_postgresql_cannot_store_safely() -> None:
    runtime = _StubRuntime()
    topic_context = {
        "topic_resource_id": "topic-1",
        "topic_template_resource_id": "template-1",
        "topic_template_version": 1,
        "storage_kind": "sql",
        "connection_role": "structured_data",
        "namespace": "topic_0123456789abcdef0123456789abcdef",
        "configuration": {
            "property_columns": [
                {
                    "property_key": "count",
                    "column_name": "p_0001",
                    "kind": "integer",
                    "required": True,
                }
            ]
        },
        "spec": {
            "storage_kind": "sql",
            "properties": [
                {
                    "key": "count",
                    "label": "Count",
                    "kind": "integer",
                    "required": True,
                }
            ],
        },
    }
    runtime.transaction.fetch_one_handler = lambda query, _parameters: (
        topic_context if "FROM manju.topics AS topic" in query else None
    )
    commands = PostgresqlDomainCommands(runtime)  # type: ignore[arg-type]

    outcome = asyncio.run(
        commands.create_entity(
            CreateEntity(
                resource_id=ResourceId("entity-too-large"),
                topic_resource_id=ResourceId("topic-1"),
                name="Too large",
                description="",
                status=ResourceStatus("active"),
                property_values=(PropertyValue("count", 2**63),),
            )
        )
    )

    assert outcome.status is DomainWriteStatus.INVALID_PROPERTIES
    assert runtime.transaction.execute_calls == []


def _query_text(query: object) -> str:
    if isinstance(query, str):
        return query
    if isinstance(query, sql.Composable):
        return query.as_string()
    raise TypeError(f"unsupported test query: {type(query)!r}")


def _resource_record(resource_id: str, resource_type: str) -> dict[str, Any]:
    return {
        "resource_id": resource_id,
        "resource_type": resource_type,
        "name": resource_id,
        "description": "",
        "status": "active",
        "source_version": 1,
    }
