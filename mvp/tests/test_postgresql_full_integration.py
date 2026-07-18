from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest
from psycopg import sql

from manju_backend.ports import (
    CreateEntity,
    CreateSqlTopic,
    CreateTopicTemplate,
    CreateView,
    DefinitionRef,
    DefinitionWriteStatus,
    DomainWriteStatus,
    EntityPropertyRead,
    FailResourceChanges,
    PropertyDefinition,
    PropertyFilter,
    PropertyFilterOperator,
    PropertyKind,
    PropertyOrder,
    PropertyValue,
    RemoveViewBinding,
    ResolveResourceChanges,
    ResourceChangeClaim,
    ResourceChangeHandle,
    ResourceChangeKind,
    ResourceId,
    ResourceStatus,
    ReviseDefinition,
    SetViewBinding,
    SortDirection,
    StorageKind,
    TopicEntityQuery,
    TopicTemplateSpec,
    UpdateEntityProperties,
    ViewBindingKey,
    ViewBindingQuery,
    ViewBindingTargetKind,
    ViewBindingWriteStatus,
    ViewField,
    ViewLayout,
    ViewSpec,
    ViewSurface,
)
from manju_database.config import PostgresqlSettings
from manju_database.postgresql.definition_model import PostgresqlDefinitionCommands
from manju_database.postgresql.domain_model import PostgresqlDomainCommands
from manju_database.postgresql.resource_change_feed import PostgresqlResourceChangeFeed
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction
from manju_database.postgresql.schema import PostgresqlSchemaManager
from manju_database.postgresql.structured_entity_query import (
    PostgresqlStructuredEntityQuery,
)
from manju_database.postgresql.view_bindings import PostgresqlViewBindings

_DSN = os.environ.get("MANJU_POSTGRES_INTEGRATION_DSN")
pytestmark = pytest.mark.skipif(
    _DSN is None,
    reason="set MANJU_POSTGRES_INTEGRATION_DSN for PostgreSQL integration tests",
)


def test_postgresql_query_view_and_change_feed_lifecycle() -> None:
    asyncio.run(_run_query_view_and_change_feed_lifecycle())


async def _run_query_view_and_change_feed_lifecycle() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")

    suffix = uuid4().hex
    template_id = ResourceId(f"it-full-template-{suffix}")
    topic_id = ResourceId(f"it-full-topic-{suffix}")
    ada_id = ResourceId(f"it-full-ada-{suffix}")
    grace_id = ResourceId(f"it-full-grace-{suffix}")
    lin_id = ResourceId(f"it-full-lin-{suffix}")
    view_id = ResourceId(f"it-full-view-{suffix}")
    resource_ids = (template_id, topic_id, ada_id, grace_id, lin_id, view_id)
    physical_table: str | None = None

    settings = PostgresqlSettings(connection_name="full-integration", dsn=_DSN)
    async with PostgresqlRuntime(settings) as runtime:
        schema = PostgresqlSchemaManager(runtime)
        await schema.migrate()
        assert (await schema.verify()).ready

        definitions = PostgresqlDefinitionCommands(runtime)
        domains = PostgresqlDomainCommands(runtime)
        structured = PostgresqlStructuredEntityQuery(runtime)
        view_bindings = PostgresqlViewBindings(runtime)
        change_feed = PostgresqlResourceChangeFeed(runtime)

        try:
            await _create_query_fixture(
                definitions=definitions,
                domains=domains,
                template_id=template_id,
                topic_id=topic_id,
                ada_id=ada_id,
                grace_id=grace_id,
                lin_id=lin_id,
                view_id=view_id,
            )
            physical_table = await _physical_table(runtime, topic_id)

            await _assert_structured_queries(
                structured,
                topic_id=topic_id,
                ada_id=ada_id,
                grace_id=grace_id,
                lin_id=lin_id,
            )
            await _assert_view_binding_lifecycle(
                view_bindings,
                template_id=template_id,
                entity_id=ada_id,
                view_id=view_id,
            )
            await _assert_change_feed_lifecycle(
                runtime,
                change_feed,
                resource_ids=resource_ids,
            )
        finally:
            await runtime.run_write(
                lambda transaction: _cleanup(
                    transaction,
                    resource_ids=resource_ids,
                    physical_table=physical_table,
                )
            )


async def _create_query_fixture(
    *,
    definitions: PostgresqlDefinitionCommands,
    domains: PostgresqlDomainCommands,
    template_id: ResourceId,
    topic_id: ResourceId,
    ada_id: ResourceId,
    grace_id: ResourceId,
    lin_id: ResourceId,
    view_id: ResourceId,
) -> None:
    template = await definitions.create_topic_template(
        CreateTopicTemplate(
            resource_id=template_id,
            name="Full integration people",
            description="Structured query integration fixture",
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
                    PropertyDefinition(
                        key="active",
                        label="Active",
                        kind=PropertyKind.BOOLEAN,
                    ),
                ),
            ),
        )
    )
    assert template.status is DefinitionWriteStatus.CREATED

    topic = await domains.create_sql_topic(
        CreateSqlTopic(
            resource_id=topic_id,
            name="Full integration people topic",
            description="",
            status=ResourceStatus("active"),
            template_ref=DefinitionRef(template_id, 1),
            storage_role="structured_data",
        )
    )
    assert topic.status is DomainWriteStatus.CREATED

    for resource_id, name, age, active in (
        (ada_id, "Ada", 36, True),
        (grace_id, "Grace", 44, False),
        (lin_id, "Lin", 29, True),
    ):
        outcome = await domains.create_entity(
            CreateEntity(
                resource_id=resource_id,
                topic_resource_id=topic_id,
                name=name,
                description="",
                status=ResourceStatus("active"),
                property_values=(
                    PropertyValue("name", name),
                    PropertyValue("age", age),
                    PropertyValue("active", active),
                ),
            )
        )
        assert outcome.status is DomainWriteStatus.CREATED

    updated = await domains.update_entity_properties(
        UpdateEntityProperties(
            entity_resource_id=grace_id,
            expected_source_version=1,
            set_values=(PropertyValue("age", 45),),
        )
    )
    assert updated.status is DomainWriteStatus.UPDATED

    view = await definitions.create_view(
        CreateView(
            resource_id=view_id,
            name="People list",
            description="Default list View",
            status=ResourceStatus("active"),
            spec=ViewSpec(
                surface=ViewSurface.LIST,
                layout=ViewLayout.TABLE,
                fields=(ViewField("name"), ViewField("age")),
            ),
        )
    )
    assert view.status is DefinitionWriteStatus.CREATED
    revised_view = await definitions.revise_definition(
        ReviseDefinition(
            resource_id=view_id,
            expected_source_version=1,
            spec=ViewSpec(
                surface=ViewSurface.LIST,
                layout=ViewLayout.CARDS,
                fields=(ViewField("name", "Display name"), ViewField("active")),
            ),
        )
    )
    assert revised_view.status is DefinitionWriteStatus.REVISED


async def _assert_structured_queries(
    structured: PostgresqlStructuredEntityQuery,
    *,
    topic_id: ResourceId,
    ada_id: ResourceId,
    grace_id: ResourceId,
    lin_id: ResourceId,
) -> None:
    direct = await structured.read_entities(
        EntityPropertyRead(
            resource_ids=(grace_id, ada_id),
            property_keys=("name", "age"),
        )
    )
    assert [item.entity_resource_id for item in direct] == [grace_id, ada_id]
    assert [item.source_version for item in direct] == [2, 1]
    assert [_properties(item.property_values) for item in direct] == [
        {"name": "Grace", "age": 45},
        {"name": "Ada", "age": 36},
    ]

    first_page = await structured.query_topic(
        TopicEntityQuery(
            topic_resource_id=topic_id,
            filters=(PropertyFilter("age", PropertyFilterOperator.GTE, 30),),
            order_by=(PropertyOrder("age", SortDirection.DESC),),
            property_keys=("name", "age"),
            limit=1,
        )
    )
    assert len(first_page.items) == 1
    assert first_page.items[0].entity_resource_id == grace_id
    assert _properties(first_page.items[0].property_values) == {"name": "Grace", "age": 45}
    assert first_page.next_cursor is not None

    second_page = await structured.query_topic(
        TopicEntityQuery(
            topic_resource_id=topic_id,
            filters=(PropertyFilter("age", PropertyFilterOperator.GTE, 30),),
            order_by=(PropertyOrder("age", SortDirection.DESC),),
            property_keys=("name", "age"),
            cursor=first_page.next_cursor,
            limit=1,
        )
    )
    assert [item.entity_resource_id for item in second_page.items] == [ada_id]
    assert second_page.next_cursor is None

    active = await structured.query_topic(
        TopicEntityQuery(
            topic_resource_id=topic_id,
            filters=(
                PropertyFilter(
                    "active",
                    PropertyFilterOperator.IN,
                    (True,),
                ),
            ),
            order_by=(PropertyOrder("age"),),
            property_keys=("name",),
        )
    )
    assert [item.entity_resource_id for item in active.items] == [lin_id, ada_id]


async def _assert_view_binding_lifecycle(
    bindings: PostgresqlViewBindings,
    *,
    template_id: ResourceId,
    entity_id: ResourceId,
    view_id: ResourceId,
) -> None:
    entity_key = ViewBindingKey(entity_id, ViewSurface.LIST)
    template_key = ViewBindingKey(template_id, ViewSurface.LIST)

    initial_command = SetViewBinding(
        key=entity_key,
        target_kind=ViewBindingTargetKind.DOMAIN,
        view_ref=DefinitionRef(view_id, 1),
    )
    first, concurrent = await asyncio.gather(
        bindings.set_view_binding(initial_command),
        bindings.set_view_binding(initial_command),
    )
    assert {first.status, concurrent.status} == {ViewBindingWriteStatus.SET}
    assert first.snapshot is not None and concurrent.snapshot is not None
    assert first.snapshot.binding_version == 1
    assert concurrent.snapshot == first.snapshot

    idempotent = await bindings.set_view_binding(initial_command)
    assert idempotent.status is ViewBindingWriteStatus.SET
    assert idempotent.snapshot == first.snapshot

    revised = await bindings.set_view_binding(
        SetViewBinding(
            key=entity_key,
            target_kind=ViewBindingTargetKind.DOMAIN,
            view_ref=DefinitionRef(view_id, 2),
            expected_binding_version=1,
        )
    )
    assert revised.status is ViewBindingWriteStatus.SET
    assert revised.snapshot is not None
    assert revised.snapshot.binding_version == 2
    assert revised.snapshot.view_ref == DefinitionRef(view_id, 2)

    stale = await bindings.set_view_binding(
        SetViewBinding(
            key=entity_key,
            target_kind=ViewBindingTargetKind.DOMAIN,
            view_ref=DefinitionRef(view_id, 1),
            expected_binding_version=1,
        )
    )
    assert stale.status is ViewBindingWriteStatus.VERSION_CONFLICT
    assert stale.snapshot == revised.snapshot

    template = await bindings.set_view_binding(
        SetViewBinding(
            key=template_key,
            target_kind=ViewBindingTargetKind.TOPIC_TEMPLATE,
            view_ref=DefinitionRef(view_id, 2),
        )
    )
    assert template.status is ViewBindingWriteStatus.SET

    wrong_kind = await bindings.set_view_binding(
        SetViewBinding(
            key=ViewBindingKey(template_id, ViewSurface.DETAIL),
            target_kind=ViewBindingTargetKind.DOMAIN,
            view_ref=DefinitionRef(view_id, 2),
        )
    )
    assert wrong_kind.status is ViewBindingWriteStatus.INVALID_TARGET

    wrong_surface = await bindings.set_view_binding(
        SetViewBinding(
            key=ViewBindingKey(entity_id, ViewSurface.DETAIL),
            target_kind=ViewBindingTargetKind.DOMAIN,
            view_ref=DefinitionRef(view_id, 2),
        )
    )
    assert wrong_surface.status is ViewBindingWriteStatus.VIEW_NOT_FOUND

    found = await bindings.find_view_bindings(
        ViewBindingQuery(target_resource_ids=(template_id, entity_id))
    )
    assert [(item.key, item.view_ref) for item in found] == [
        (template_key, DefinitionRef(view_id, 2)),
        (entity_key, DefinitionRef(view_id, 2)),
    ]

    stale_remove = await bindings.remove_view_binding(
        RemoveViewBinding(key=entity_key, expected_binding_version=1)
    )
    assert stale_remove.status is ViewBindingWriteStatus.VERSION_CONFLICT
    removed_entity = await bindings.remove_view_binding(
        RemoveViewBinding(key=entity_key, expected_binding_version=2)
    )
    assert removed_entity.status is ViewBindingWriteStatus.REMOVED
    removed_template = await bindings.remove_view_binding(
        RemoveViewBinding(key=template_key, expected_binding_version=1)
    )
    assert removed_template.status is ViewBindingWriteStatus.REMOVED
    assert (
        await bindings.find_view_bindings(
            ViewBindingQuery(target_resource_ids=(template_id, entity_id))
        )
        == ()
    )


async def _assert_change_feed_lifecycle(
    runtime: PostgresqlRuntime,
    change_feed: PostgresqlResourceChangeFeed,
    *,
    resource_ids: tuple[ResourceId, ...],
) -> None:
    # These events sort before any unrelated event in a shared integration DB,
    # so this test never needs to claim or acknowledge another test's work.
    await runtime.execute_write(
        """
        UPDATE manju.resource_projection_outbox
        SET available_at = '-infinity'::timestamptz
        WHERE resource_id = ANY(%(resource_ids)s::text[])
          AND completed_at IS NULL
        """,
        {"resource_ids": [str(item) for item in resource_ids]},
    )
    expected_rows = await runtime.execute_read(
        """
        SELECT outbox_id, resource_id, source_version
        FROM manju.resource_projection_outbox
        WHERE resource_id = ANY(%(resource_ids)s::text[])
        ORDER BY outbox_id
        """,
        {"resource_ids": [str(item) for item in resource_ids]},
    )
    assert len(expected_rows) == 8
    expected_handles = {ResourceChangeHandle(str(row["outbox_id"])) for row in expected_rows}

    failed_claim = await change_feed.claim_changes(
        ResourceChangeClaim(consumer="full-integration-fail", limit=2, lease_seconds=60)
    )
    assert failed_claim.claim_token is not None
    assert len(failed_claim.items) == 2

    completed_claim = await change_feed.claim_changes(
        ResourceChangeClaim(consumer="full-integration-complete", limit=6, lease_seconds=60)
    )
    assert completed_claim.claim_token is not None
    assert len(completed_claim.items) == 6

    all_changes = failed_claim.items + completed_claim.items
    assert {item.handle for item in all_changes} == expected_handles
    assert {item.resource_id for item in all_changes} == set(resource_ids)
    assert all(item.kind is ResourceChangeKind.UPSERT for item in all_changes)

    failed_resolution = ResolveResourceChanges(
        claim_token=failed_claim.claim_token,
        handles=tuple(item.handle for item in failed_claim.items),
    )
    await change_feed.fail_changes(
        FailResourceChanges(
            resolution=failed_resolution,
            reason="simulated projection failure",
        )
    )
    await change_feed.complete_changes(
        ResolveResourceChanges(
            claim_token=completed_claim.claim_token,
            handles=tuple(item.handle for item in completed_claim.items),
        )
    )

    failed_handles = tuple(item.handle for item in failed_claim.items)
    failed_rows = await runtime.execute_read(
        """
        SELECT outbox_id, attempts, last_error, completed_at
        FROM manju.resource_projection_outbox
        WHERE outbox_id = ANY(%(outbox_ids)s::bigint[])
        ORDER BY outbox_id
        """,
        {"outbox_ids": [int(item) for item in failed_handles]},
    )
    assert all(row["attempts"] == 1 for row in failed_rows)
    assert all(row["last_error"] == "simulated projection failure" for row in failed_rows)
    assert all(row["completed_at"] is None for row in failed_rows)

    await runtime.execute_write(
        """
        UPDATE manju.resource_projection_outbox
        SET available_at = '-infinity'::timestamptz
        WHERE outbox_id = ANY(%(outbox_ids)s::bigint[])
        """,
        {"outbox_ids": [int(item) for item in failed_handles]},
    )
    retried = await change_feed.claim_changes(
        ResourceChangeClaim(consumer="full-integration-retry", limit=2, lease_seconds=60)
    )
    assert retried.claim_token is not None
    assert {item.handle for item in retried.items} == set(failed_handles)
    await change_feed.complete_changes(
        ResolveResourceChanges(
            claim_token=retried.claim_token,
            handles=tuple(item.handle for item in retried.items),
        )
    )

    final_rows = await runtime.execute_read(
        """
        SELECT outbox_id, attempts, last_error, completed_at
        FROM manju.resource_projection_outbox
        WHERE resource_id = ANY(%(resource_ids)s::text[])
        ORDER BY outbox_id
        """,
        {"resource_ids": [str(item) for item in resource_ids]},
    )
    attempts = {
        ResourceChangeHandle(str(row["outbox_id"])): int(row["attempts"]) for row in final_rows
    }
    assert all(row["completed_at"] is not None for row in final_rows)
    assert all(row["last_error"] is None for row in final_rows)
    assert all(
        count == (2 if handle in set(failed_handles) else 1) for handle, count in attempts.items()
    )


async def _physical_table(runtime: PostgresqlRuntime, topic_id: ResourceId) -> str:
    rows = await runtime.execute_read(
        """
        SELECT namespace
        FROM manju.topic_storage_bindings
        WHERE topic_resource_id = %(topic_resource_id)s
        """,
        {"topic_resource_id": str(topic_id)},
    )
    assert len(rows) == 1
    return str(rows[0]["namespace"])


def _properties(values: tuple[PropertyValue, ...]) -> dict[str, object]:
    return {item.key: item.value for item in values}


async def _cleanup(
    transaction: PostgresqlTransaction,
    *,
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
    # Dependants must be removed before the exact Definition versions they use.
    template_id, topic_id, ada_id, grace_id, lin_id, view_id = resource_ids
    for resource_id in (ada_id, grace_id, lin_id, topic_id, view_id, template_id):
        await transaction.execute(
            "DELETE FROM manju.resources WHERE resource_id = %(resource_id)s",
            {"resource_id": str(resource_id)},
        )
