from __future__ import annotations

import asyncio
import os
from uuid import uuid4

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
    ResourceStatus,
    ResourceType,
    ReviseDefinition,
    StorageKind,
    TopicTemplateSpec,
    UpdateEntityProperties,
)
from manju_database.config import PostgresqlSettings
from manju_database.postgresql.definition_model import (
    PostgresqlDefinitionCatalog,
    PostgresqlDefinitionCommands,
)
from manju_database.postgresql.domain_model import PostgresqlDomainCommands
from manju_database.postgresql.resource_registry import PostgresqlResourceRegistry
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction
from manju_database.postgresql.schema import PostgresqlSchemaManager

_DSN = os.environ.get("MANJU_POSTGRES_INTEGRATION_DSN")
pytestmark = pytest.mark.skipif(
    _DSN is None,
    reason="set MANJU_POSTGRES_INTEGRATION_DSN for PostgreSQL integration tests",
)


def test_postgresql_core_resource_lifecycle() -> None:
    asyncio.run(_run_resource_lifecycle())


def test_connection_type_name_uniqueness_is_concurrency_safe() -> None:
    asyncio.run(_run_connection_type_name_uniqueness())


async def _run_connection_type_name_uniqueness() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")

    suffix = uuid4().hex
    resource_ids = (
        ResourceId(f"it-connection-type-a-{suffix}"),
        ResourceId(f"it-connection-type-b-{suffix}"),
    )
    spec = ConnectionTypeSpec(
        ConnectionDirectionality.DIRECTED,
        frozenset({ResourceType("entity")}),
        frozenset({ResourceType("project")}),
    )
    settings = PostgresqlSettings(connection_name="integration", dsn=_DSN)
    async with PostgresqlRuntime(settings) as runtime:
        await PostgresqlSchemaManager(runtime).migrate()
        definitions = PostgresqlDefinitionCommands(runtime)
        try:
            outcomes = await asyncio.gather(
                definitions.create_connection_type(
                    CreateConnectionType(
                        resource_id=resource_ids[0],
                        name=f"Integration   Relation {suffix}",
                        description="",
                        status=ResourceStatus("active"),
                        spec=spec,
                    )
                ),
                definitions.create_connection_type(
                    CreateConnectionType(
                        resource_id=resource_ids[1],
                        name=f"  integration relation {suffix}  ",
                        description="",
                        status=ResourceStatus("active"),
                        spec=spec,
                    )
                ),
            )
            created = next(
                item for item in outcomes if item.status is DefinitionWriteStatus.CREATED
            )
            conflict = next(
                item for item in outcomes if item.status is DefinitionWriteStatus.NAME_CONFLICT
            )
            assert conflict.existing_resource_id == created.resource_id
        finally:
            await runtime.run_write(lambda transaction: _cleanup(transaction, resource_ids, None))


async def _run_resource_lifecycle() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")

    suffix = uuid4().hex
    template_id = ResourceId(f"it-template-{suffix}")
    topic_id = ResourceId(f"it-topic-{suffix}")
    entity_id = ResourceId(f"it-entity-{suffix}")
    resource_ids = (template_id, topic_id, entity_id)
    physical_table: str | None = None

    settings = PostgresqlSettings(connection_name="integration", dsn=_DSN)
    async with PostgresqlRuntime(settings) as runtime:
        schema = PostgresqlSchemaManager(runtime)
        await schema.migrate()
        assert (await schema.verify()).ready

        definitions = PostgresqlDefinitionCommands(runtime)
        definition_catalog = PostgresqlDefinitionCatalog(runtime)
        domains = PostgresqlDomainCommands(runtime)
        resources = PostgresqlResourceRegistry(runtime)

        try:
            template = await definitions.create_topic_template(
                CreateTopicTemplate(
                    resource_id=template_id,
                    name="Integration employees",
                    description="",
                    status=ResourceStatus("active"),
                    spec=TopicTemplateSpec(
                        storage_kind=StorageKind.SQL,
                        properties=(
                            PropertyDefinition(
                                key="name",
                                label="Name",
                                kind=PropertyKind.TEXT,
                                required=True,
                            ),
                            PropertyDefinition(
                                key="age",
                                label="Age",
                                kind=PropertyKind.INTEGER,
                            ),
                        ),
                    ),
                )
            )
            assert template.status is DefinitionWriteStatus.CREATED

            topic = await domains.create_sql_topic(
                CreateSqlTopic(
                    resource_id=topic_id,
                    name="Integration employee topic",
                    description="",
                    status=ResourceStatus("active"),
                    template_ref=DefinitionRef(template_id, 1),
                    storage_role="structured_data",
                )
            )
            assert topic.status is DomainWriteStatus.CREATED

            entity = await domains.create_entity(
                CreateEntity(
                    resource_id=entity_id,
                    topic_resource_id=topic_id,
                    name="Ada",
                    description="",
                    status=ResourceStatus("active"),
                    property_values=(
                        PropertyValue("name", "Ada"),
                        PropertyValue("age", 36),
                    ),
                )
            )
            assert entity.status is DomainWriteStatus.CREATED

            updated = await domains.update_entity_properties(
                UpdateEntityProperties(
                    entity_resource_id=entity_id,
                    expected_source_version=1,
                    set_values=(PropertyValue("age", 37),),
                )
            )
            assert updated.status is DomainWriteStatus.UPDATED
            assert updated.snapshot is not None
            assert updated.snapshot.resource.source_version == 2

            # A Topic retains the exact template version it selected even after a
            # newer immutable Definition revision is published.
            revised = await definitions.revise_definition(
                command=ReviseDefinition(
                    resource_id=template_id,
                    expected_source_version=1,
                    spec=TopicTemplateSpec(
                        storage_kind=StorageKind.SQL,
                        properties=(
                            PropertyDefinition(
                                key="name",
                                label="Name",
                                kind=PropertyKind.TEXT,
                                required=True,
                            ),
                            PropertyDefinition(
                                key="age",
                                label="Age",
                                kind=PropertyKind.INTEGER,
                            ),
                            PropertyDefinition(
                                key="department",
                                label="Department",
                                kind=PropertyKind.TEXT,
                            ),
                        ),
                    ),
                )
            )
            assert revised.status is DefinitionWriteStatus.REVISED
            versions = await definition_catalog.get_definition_versions(
                (DefinitionRef(template_id, 1), DefinitionRef(template_id, 2))
            )
            assert [item.ref.version for item in versions] == [1, 2]

            authoritative = await resources.get_resources(resource_ids)
            assert [item.resource_id for item in authoritative] == list(resource_ids)
            assert authoritative[0].source_version == 2
            assert authoritative[2].source_version == 2

            binding = await runtime.execute_read(
                """
                SELECT namespace
                FROM manju.topic_storage_bindings
                WHERE topic_resource_id = %(topic_resource_id)s
                """,
                {"topic_resource_id": str(topic_id)},
            )
            physical_table = str(binding[0]["namespace"])
            rows = await runtime.execute_read(
                sql.SQL(
                    "SELECT {name}, {age} FROM {schema}.{table} WHERE {resource_id} = %s"
                ).format(
                    name=sql.Identifier("p_0001"),
                    age=sql.Identifier("p_0002"),
                    schema=sql.Identifier("topic_data"),
                    table=sql.Identifier(physical_table),
                    resource_id=sql.Identifier("resource_id"),
                ),
                (str(entity_id),),
            )
            assert rows == ({"p_0001": "Ada", "p_0002": 37},)
        finally:
            await runtime.run_write(
                lambda transaction: _cleanup(
                    transaction,
                    resource_ids,
                    physical_table,
                )
            )


async def _cleanup(
    transaction: PostgresqlTransaction,
    resource_ids: tuple[ResourceId, ...],
    physical_table: str | None,
) -> None:
    if physical_table is not None:
        await transaction.execute(
            sql.SQL("DROP TABLE IF EXISTS {}.{}").format(
                sql.Identifier("topic_data"),
                sql.Identifier(physical_table),
            )
        )
    await transaction.execute(
        """
        DELETE FROM manju.resource_projection_outbox
        WHERE resource_id = ANY(%(resource_ids)s::text[])
        """,
        {"resource_ids": [str(item) for item in resource_ids]},
    )
    # Delete dependants before the exact TopicTemplate version they reference.
    for resource_id in reversed(resource_ids):
        await transaction.execute(
            "DELETE FROM manju.resources WHERE resource_id = %(resource_id)s",
            {"resource_id": str(resource_id)},
        )
