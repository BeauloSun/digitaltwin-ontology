from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import pytest
from psycopg import sql

from manju_backend.ports import (
    DefinitionRef,
    EntityPropertyRead,
    FailResourceChanges,
    PropertyFilter,
    PropertyFilterOperator,
    PropertyOrder,
    RemoveViewBinding,
    ResolveResourceChanges,
    ResourceChangeClaim,
    ResourceChangeHandle,
    ResourceChangeKind,
    ResourceId,
    SetViewBinding,
    SortDirection,
    TopicEntityQuery,
    ViewBindingKey,
    ViewBindingQuery,
    ViewBindingTargetKind,
    ViewBindingWriteStatus,
    ViewSurface,
)
from manju_database.postgresql.resource_change_feed import (
    PostgresqlResourceChangeFeed,
)
from manju_database.postgresql.structured_entity_query import (
    PostgresqlStructuredEntityQuery,
)
from manju_database.postgresql.view_bindings import PostgresqlViewBindings


class _StubTransaction:
    def __init__(self) -> None:
        self.fetch_one_calls: list[tuple[str, Any]] = []
        self.fetch_all_calls: list[tuple[str, Any]] = []
        self.execute_calls: list[tuple[str, Any]] = []
        self.fetch_one_handler: Callable[[str, Any], dict[str, Any] | None] = (
            lambda _query, _parameters: None
        )
        self.fetch_all_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.execute_handler: Callable[[str, Any], int] = lambda _query, _parameters: 1

    async def fetch_one(self, query: object, parameters: Any = None) -> dict[str, Any] | None:
        text = _query_text(query)
        self.fetch_one_calls.append((text, parameters))
        return self.fetch_one_handler(text, parameters)

    async def fetch_all(
        self,
        query: object,
        parameters: Any = None,
    ) -> tuple[dict[str, Any], ...]:
        text = _query_text(query)
        self.fetch_all_calls.append((text, parameters))
        return self.fetch_all_handler(text, parameters)

    async def execute(self, query: object, parameters: Any = None) -> int:
        text = _query_text(query)
        self.execute_calls.append((text, parameters))
        return self.execute_handler(text, parameters)


class _StubRuntime:
    def __init__(self) -> None:
        self.transaction = _StubTransaction()
        self.read_calls: list[tuple[str, Any]] = []
        self.write_calls: list[tuple[str, Any]] = []
        self.read_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.write_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.read_transactions = 0
        self.write_transactions = 0

    async def execute_read(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        text = _query_text(query)
        self.read_calls.append((text, parameters))
        return self.read_handler(text, parameters)

    async def execute_write(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        text = _query_text(query)
        self.write_calls.append((text, parameters))
        return self.write_handler(text, parameters)

    async def run_read(self, operation: Callable[[Any], Awaitable[Any]]) -> Any:
        self.read_transactions += 1
        return await operation(self.transaction)

    async def run_write(self, operation: Callable[[Any], Awaitable[Any]]) -> Any:
        self.write_transactions += 1
        return await operation(self.transaction)


def test_structured_read_preserves_requested_entity_order_and_property_subset() -> None:
    runtime = _StubRuntime()
    contexts = (
        _entity_context("entity-b", source_version=4),
        _entity_context("entity-a", source_version=2),
    )

    def fetch_all(query: str, parameters: Any) -> tuple[dict[str, Any], ...]:
        if "FROM manju.resources AS resource" in query:
            assert parameters["resource_ids"] == ["entity-b", "entity-a"]
            return contexts
        assert 'SELECT "resource_id", "p_0001"' in query
        assert '"p_0002"' not in query
        return (
            {"resource_id": "entity-a", "p_0001": "Ada"},
            {"resource_id": "entity-b", "p_0001": "Grace"},
        )

    runtime.transaction.fetch_all_handler = fetch_all
    adapter = PostgresqlStructuredEntityQuery(runtime)  # type: ignore[arg-type]

    snapshots = asyncio.run(
        adapter.read_entities(
            EntityPropertyRead(
                resource_ids=(ResourceId("entity-b"), ResourceId("entity-a")),
                property_keys=("name",),
            )
        )
    )

    assert [item.entity_resource_id for item in snapshots] == ["entity-b", "entity-a"]
    assert [item.source_version for item in snapshots] == [4, 2]
    assert [item.property_values[0].value for item in snapshots] == ["Grace", "Ada"]
    assert runtime.read_transactions == 1


def test_structured_topic_query_filters_orders_and_pages_known_properties() -> None:
    runtime = _StubRuntime()
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: _topic_context()
    returned_pages = iter(
        (
            (
                _property_row("entity-c", "Grace", 44, source_version=3),
                _property_row("entity-b", "Edsger", 38, source_version=2),
                _property_row("entity-a", "Ada", 37, source_version=1),
            ),
            (_property_row("entity-a", "Ada", 37, source_version=1),),
        )
    )
    runtime.transaction.fetch_all_handler = lambda _query, _parameters: next(returned_pages)
    adapter = PostgresqlStructuredEntityQuery(runtime)  # type: ignore[arg-type]
    request = TopicEntityQuery(
        topic_resource_id=ResourceId("topic-1"),
        filters=(
            PropertyFilter("age", PropertyFilterOperator.GTE, 30),
            PropertyFilter("name", PropertyFilterOperator.IN, ("Ada", "Grace", None)),
        ),
        order_by=(PropertyOrder("name", SortDirection.DESC),),
        property_keys=("name", "age"),
        limit=2,
    )

    first = asyncio.run(adapter.query_topic(request))

    assert [item.entity_resource_id for item in first.items] == ["entity-c", "entity-b"]
    assert first.next_cursor is not None
    query, parameters = runtime.transaction.fetch_all_calls[0]
    assert 'data."p_0002" >= %s' in query
    assert 'data."p_0001" IN (%s, %s)' in query
    assert 'data."p_0001" IS NULL' in query
    assert 'data."p_0001" DESC NULLS LAST' in query
    assert parameters == [30, "Ada", "Grace", 3]
    assert " OFFSET " not in query

    second = asyncio.run(
        adapter.query_topic(
            TopicEntityQuery(
                topic_resource_id=request.topic_resource_id,
                filters=request.filters,
                order_by=request.order_by,
                property_keys=request.property_keys,
                cursor=first.next_cursor,
                limit=request.limit,
            )
        )
    )

    assert [item.entity_resource_id for item in second.items] == ["entity-a"]
    assert second.next_cursor is None
    second_query, second_parameters = runtime.transaction.fetch_all_calls[1]
    assert 'data."p_0001" < %s OR data."p_0001" IS NULL' in second_query
    assert 'data."p_0001" = %s' in second_query
    assert 'data."resource_id" > %s' in second_query
    assert " OFFSET " not in second_query
    assert second_parameters == [
        30,
        "Ada",
        "Grace",
        "Edsger",
        "Edsger",
        "entity-b",
        3,
    ]


def test_structured_topic_cursor_uses_resource_id_keyset_and_is_query_bound() -> None:
    runtime = _StubRuntime()
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: _topic_context()
    runtime.transaction.fetch_all_handler = lambda _query, _parameters: (
        _property_row("entity-a", "Ada", 37, source_version=1),
        _property_row("entity-b", "Grace", 44, source_version=2),
    )
    adapter = PostgresqlStructuredEntityQuery(runtime)  # type: ignore[arg-type]

    first = asyncio.run(
        adapter.query_topic(
            TopicEntityQuery(
                topic_resource_id=ResourceId("topic-1"),
                property_keys=("name",),
                limit=1,
            )
        )
    )
    assert first.next_cursor is not None

    asyncio.run(
        adapter.query_topic(
            TopicEntityQuery(
                topic_resource_id=ResourceId("topic-1"),
                property_keys=("name",),
                cursor=first.next_cursor,
                limit=1,
            )
        )
    )
    second_query, second_parameters = runtime.transaction.fetch_all_calls[1]
    assert 'data."resource_id" > %s' in second_query
    assert " OFFSET " not in second_query
    assert second_parameters == ["entity-a", 2]

    with pytest.raises(ValueError, match="does not belong"):
        asyncio.run(
            adapter.query_topic(
                TopicEntityQuery(
                    topic_resource_id=ResourceId("topic-1"),
                    filters=(PropertyFilter("age", PropertyFilterOperator.GTE, 40),),
                    property_keys=("name",),
                    cursor=first.next_cursor,
                    limit=1,
                )
            )
        )
    assert len(runtime.transaction.fetch_all_calls) == 2


@pytest.mark.parametrize(
    ("case_query", "message"),
    [
        (
            TopicEntityQuery(
                topic_resource_id=ResourceId("topic-1"),
                filters=(PropertyFilter("unknown", PropertyFilterOperator.EQ, "value"),),
            ),
            "outside the TopicTemplate",
        ),
        (
            TopicEntityQuery(
                topic_resource_id=ResourceId("topic-1"),
                filters=(PropertyFilter("age", PropertyFilterOperator.GT, "thirty"),),
            ),
            "does not match the TopicTemplate",
        ),
        (
            TopicEntityQuery(
                topic_resource_id=ResourceId("topic-1"),
                cursor="not-a-cursor",
            ),
            "cursor is invalid",
        ),
    ],
)
def test_structured_topic_query_rejects_invalid_query_input(
    case_query: TopicEntityQuery,
    message: str,
) -> None:
    runtime = _StubRuntime()
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: _topic_context()
    adapter = PostgresqlStructuredEntityQuery(runtime)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match=message):
        asyncio.run(adapter.query_topic(case_query))

    assert runtime.transaction.fetch_all_calls == []


def test_view_binding_set_validates_exact_view_revision_and_is_idempotent() -> None:
    runtime = _StubRuntime()
    state: dict[str, dict[str, Any] | None] = {"binding": None}

    def fetch_one(query: str, parameters: Any) -> dict[str, Any] | None:
        if "SELECT resource_type\nFROM manju.resources" in query:
            return {"resource_type": "entity"}
        if "JOIN manju.definition_versions" in query:
            assert parameters == {"resource_id": "view-1", "version": 7}
            return {"resource_type": "view", "spec": {"surface": "detail"}}
        if "FROM manju.view_bindings" in query:
            return state["binding"]
        if "INSERT INTO manju.view_bindings" in query:
            state["binding"] = _binding_record(binding_version=1)
            return state["binding"]
        raise AssertionError(query)

    runtime.transaction.fetch_one_handler = fetch_one
    adapter = PostgresqlViewBindings(runtime)  # type: ignore[arg-type]
    command = _set_binding_command()

    created = asyncio.run(adapter.set_view_binding(command))
    idempotent = asyncio.run(adapter.set_view_binding(command))

    assert created.status is ViewBindingWriteStatus.SET
    assert created.snapshot is not None
    assert created.snapshot.binding_version == 1
    assert created.snapshot.view_ref == DefinitionRef(ResourceId("view-1"), 7)
    assert idempotent.status is ViewBindingWriteStatus.SET
    assert idempotent.snapshot == created.snapshot
    insert_calls = [
        query
        for query, _parameters in runtime.transaction.fetch_one_calls
        if "INSERT INTO manju.view_bindings" in query
    ]
    assert len(insert_calls) == 1


def test_view_binding_rejects_wrong_target_or_view_surface() -> None:
    target_runtime = _StubRuntime()
    target_runtime.transaction.fetch_one_handler = lambda query, _parameters: (
        {"resource_type": "topic_template"}
        if "SELECT resource_type\nFROM manju.resources" in query
        else None
    )
    adapter = PostgresqlViewBindings(target_runtime)  # type: ignore[arg-type]

    invalid_target = asyncio.run(adapter.set_view_binding(_set_binding_command()))

    assert invalid_target.status is ViewBindingWriteStatus.INVALID_TARGET
    assert len(target_runtime.transaction.fetch_one_calls) == 1

    surface_runtime = _StubRuntime()

    def wrong_surface(query: str, _parameters: Any) -> dict[str, Any] | None:
        if "SELECT resource_type\nFROM manju.resources" in query:
            return {"resource_type": "entity"}
        if "JOIN manju.definition_versions" in query:
            return {"resource_type": "view", "spec": {"surface": "list"}}
        raise AssertionError(query)

    surface_runtime.transaction.fetch_one_handler = wrong_surface
    surface_adapter = PostgresqlViewBindings(surface_runtime)  # type: ignore[arg-type]
    wrong_view = asyncio.run(surface_adapter.set_view_binding(_set_binding_command()))

    assert wrong_view.status is ViewBindingWriteStatus.VIEW_NOT_FOUND
    assert all(
        "INSERT INTO manju.view_bindings" not in query
        for query, _parameters in surface_runtime.transaction.fetch_one_calls
    )


def test_view_binding_query_and_optimistic_remove() -> None:
    runtime = _StubRuntime()
    runtime.read_handler = lambda _query, _parameters: (_binding_record(binding_version=3),)
    runtime.transaction.fetch_one_handler = lambda query, _parameters: (
        {"target_resource_id": "entity-1"}
        if "DELETE FROM manju.view_bindings" in query
        else _binding_record(binding_version=3)
    )
    adapter = PostgresqlViewBindings(runtime)  # type: ignore[arg-type]
    key = ViewBindingKey(ResourceId("entity-1"), ViewSurface.DETAIL)

    found = asyncio.run(
        adapter.find_view_bindings(
            ViewBindingQuery((ResourceId("entity-1"),), surface=ViewSurface.DETAIL)
        )
    )
    stale = asyncio.run(adapter.remove_view_binding(RemoveViewBinding(key, 2)))
    removed = asyncio.run(adapter.remove_view_binding(RemoveViewBinding(key, 3)))

    assert found[0].binding_version == 3
    assert runtime.read_calls[0][1] == {
        "target_resource_ids": ["entity-1"],
        "surface": "detail",
    }
    assert stale.status is ViewBindingWriteStatus.VERSION_CONFLICT
    assert stale.snapshot == found[0]
    assert removed.status is ViewBindingWriteStatus.REMOVED
    delete_calls = [
        query
        for query, _parameters in runtime.transaction.fetch_one_calls
        if "DELETE FROM manju.view_bindings" in query
    ]
    assert len(delete_calls) == 1


def test_resource_change_feed_claims_typed_items_and_handles_empty_queue() -> None:
    runtime = _StubRuntime()
    returned = iter(
        (
            (
                {
                    "outbox_id": 41,
                    "resource_id": "entity-1",
                    "resource_type": "entity",
                    "source_version": 8,
                    "event_type": "upsert",
                },
            ),
            (),
        )
    )
    runtime.write_handler = lambda _query, _parameters: next(returned)
    adapter = PostgresqlResourceChangeFeed(runtime)  # type: ignore[arg-type]
    claim = ResourceChangeClaim(consumer="neo4j-projector", limit=25, lease_seconds=90)

    claimed = asyncio.run(adapter.claim_changes(claim))
    empty = asyncio.run(adapter.claim_changes(claim))

    assert claimed.claim_token is not None
    assert claimed.claim_token.startswith("neo4j-projector:")
    assert claimed.items[0].handle == "41"
    assert claimed.items[0].resource_id == "entity-1"
    assert claimed.items[0].source_version == 8
    assert claimed.items[0].kind is ResourceChangeKind.UPSERT
    assert empty.claim_token is None
    assert empty.items == ()
    assert runtime.write_calls[0][1]["limit"] == 25
    assert runtime.write_calls[0][1]["lease_seconds"] == 90
    assert runtime.write_calls[0][1]["claim_token"] == claimed.claim_token


def test_resource_change_feed_resolves_owned_handles_and_truncates_failure() -> None:
    runtime = _StubRuntime()
    runtime.transaction.execute_handler = lambda _query, _parameters: 2
    adapter = PostgresqlResourceChangeFeed(runtime)  # type: ignore[arg-type]
    resolution = ResolveResourceChanges(
        claim_token="worker:claim",
        handles=(ResourceChangeHandle("41"), ResourceChangeHandle("42")),
    )

    asyncio.run(adapter.complete_changes(resolution))
    asyncio.run(
        adapter.fail_changes(FailResourceChanges(resolution=resolution, reason="x" * 5_000))
    )

    complete_query, complete_parameters = runtime.transaction.execute_calls[0]
    fail_query, fail_parameters = runtime.transaction.execute_calls[1]
    assert "completed_at = statement_timestamp()" in complete_query
    assert complete_parameters["outbox_ids"] == [41, 42]
    assert complete_parameters["claim_token"] == "worker:claim"
    assert "attempts * 5" in fail_query
    assert fail_parameters["reason"] == "x" * 4_000

    stale_runtime = _StubRuntime()
    stale_runtime.transaction.execute_handler = lambda _query, _parameters: 1
    stale_adapter = PostgresqlResourceChangeFeed(stale_runtime)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="claim is stale"):
        asyncio.run(stale_adapter.complete_changes(resolution))


@pytest.mark.parametrize(
    "record",
    [
        {
            "outbox_id": 1,
            "resource_id": "resource-1",
            "resource_type": "unknown",
            "source_version": 1,
            "event_type": "upsert",
        },
        {
            "outbox_id": 1,
            "resource_id": "resource-1",
            "resource_type": "entity",
            "source_version": 1,
            "event_type": "unknown",
        },
    ],
)
def test_resource_change_feed_rejects_corrupt_outbox_rows(record: dict[str, Any]) -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, _parameters: (record,)
    adapter = PostgresqlResourceChangeFeed(runtime)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="unknown"):
        asyncio.run(adapter.claim_changes(ResourceChangeClaim(consumer="projector")))


def _entity_context(resource_id: str, *, source_version: int) -> dict[str, Any]:
    return {
        "resource_id": resource_id,
        "source_version": source_version,
        "owning_topic_resource_id": "topic-1",
        **_topic_context(),
    }


def _topic_context() -> dict[str, Any]:
    return {
        "topic_resource_id": "topic-1",
        "namespace": "topic_0123456789abcdef0123456789abcdef",
        "configuration": {
            "property_columns": [
                {"property_key": "name", "column_name": "p_0001"},
                {"property_key": "age", "column_name": "p_0002"},
            ]
        },
        "spec": {
            "storage_kind": "sql",
            "properties": [
                {"key": "name", "label": "Name", "kind": "text", "required": True},
                {"key": "age", "label": "Age", "kind": "integer", "required": False},
            ],
        },
    }


def _property_row(
    resource_id: str,
    name: str,
    age: int,
    *,
    source_version: int,
) -> dict[str, Any]:
    return {
        "resource_id": resource_id,
        "source_version": source_version,
        "p_0001": name,
        "p_0002": age,
    }


def _set_binding_command() -> SetViewBinding:
    return SetViewBinding(
        key=ViewBindingKey(ResourceId("entity-1"), ViewSurface.DETAIL),
        target_kind=ViewBindingTargetKind.DOMAIN,
        view_ref=DefinitionRef(ResourceId("view-1"), 7),
    )


def _binding_record(*, binding_version: int) -> dict[str, Any]:
    return {
        "target_resource_id": "entity-1",
        "surface": "detail",
        "target_kind": "domain",
        "view_resource_id": "view-1",
        "view_version": 7,
        "binding_version": binding_version,
    }


def _query_text(query: object) -> str:
    if isinstance(query, str):
        return query
    if isinstance(query, sql.Composable):
        return query.as_string()
    raise TypeError(f"unsupported test query: {type(query)!r}")
