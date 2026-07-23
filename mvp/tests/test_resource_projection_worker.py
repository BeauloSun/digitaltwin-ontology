from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import pytest

from manju_backend.ports import (
    PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    ClaimedResourceChanges,
    ConnectionWrite,
    ConnectionWriteOutcome,
    ConnectionWriteStatus,
    DefinitionRef,
    EntitySnapshot,
    FailResourceChanges,
    ProjectionWriteOutcome,
    ProjectionWriteResult,
    ProjectionWriteStatus,
    ProjectSnapshot,
    ResolveResourceChanges,
    ResourceChange,
    ResourceChangeClaim,
    ResourceChangeHandle,
    ResourceChangeKind,
    ResourceId,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    SqlStorageBinding,
    TopicSnapshot,
)
from manju_backend.resource_projection_worker import (
    ResourceProjectionBatchError,
    ResourceProjectionWorker,
)


@dataclass
class _ChangeFeed:
    claims: list[ClaimedResourceChanges]
    claim_requests: list[ResourceChangeClaim] = field(default_factory=list)
    completed: list[ResolveResourceChanges] = field(default_factory=list)
    failed: list[FailResourceChanges] = field(default_factory=list)

    async def claim_changes(self, request: ResourceChangeClaim) -> ClaimedResourceChanges:
        self.claim_requests.append(request)
        return self.claims.pop(0)

    async def complete_changes(self, resolution: ResolveResourceChanges) -> None:
        self.completed.append(resolution)

    async def fail_changes(self, failure: FailResourceChanges) -> None:
        self.failed.append(failure)


@dataclass
class _Authority:
    resources: dict[ResourceId, ResourceSnapshot]
    domains: dict[ResourceId, ProjectSnapshot | TopicSnapshot | EntitySnapshot] = field(
        default_factory=dict
    )
    resource_requests: list[tuple[ResourceId, ...]] = field(default_factory=list)
    domain_requests: list[tuple[ResourceId, ...]] = field(default_factory=list)

    async def get_resources(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[ResourceSnapshot, ...]:
        self.resource_requests.append(resource_ids)
        return tuple(self.resources[item] for item in resource_ids if item in self.resources)

    async def get_domains(self, resource_ids: tuple[ResourceId, ...]) -> tuple[object, ...]:
        self.domain_requests.append(resource_ids)
        return tuple(self.domains[item] for item in resource_ids if item in self.domains)


@dataclass
class _Connections:
    events: list[str] | None = None
    batches: list[tuple[ConnectionWrite, ...]] = field(default_factory=list)

    async def ensure_connections(
        self,
        connections: tuple[ConnectionWrite, ...],
    ) -> tuple[ConnectionWriteOutcome, ...]:
        if self.events is not None:
            self.events.append("connections")
        self.batches.append(connections)
        return tuple(
            ConnectionWriteOutcome(
                key=connection.key,
                status=ConnectionWriteStatus.CREATED,
            )
            for connection in connections
        )


@dataclass
class _ProjectionWriter:
    upsert_status: ProjectionWriteStatus = ProjectionWriteStatus.APPLIED
    clear_status: ProjectionWriteStatus = ProjectionWriteStatus.APPLIED
    identity_batches: list[object] = field(default_factory=list)
    card_batches: list[object] = field(default_factory=list)
    clear_batches: list[object] = field(default_factory=list)
    embedding_calls: int = 0
    summary_calls: int = 0
    events: list[str] | None = None

    async def upsert_resource_identities(self, batch: object) -> ProjectionWriteResult:
        if self.events is not None:
            self.events.append("identities")
        self.identity_batches.append(batch)
        return ProjectionWriteResult(
            outcomes=tuple(
                ProjectionWriteOutcome(item.resource_id, self.upsert_status) for item in batch.items
            )
        )

    async def upsert_search_cards(self, batch: object) -> ProjectionWriteResult:
        self.card_batches.append(batch)
        raise AssertionError("the Resource projector must not write Semantic Cards")

    async def clear_search_material(self, batch: object) -> ProjectionWriteResult:
        self.clear_batches.append(batch)
        return ProjectionWriteResult(
            outcomes=tuple(
                ProjectionWriteOutcome(item.resource_id, self.clear_status) for item in batch.items
            )
        )

    async def replace_embeddings(self, _batch: object) -> ProjectionWriteResult:
        self.embedding_calls += 1
        raise AssertionError("the mechanical projector must not write embeddings")

    async def replace_domain_summaries(self, _batch: object) -> ProjectionWriteResult:
        self.summary_calls += 1
        raise AssertionError("the mechanical projector must not write summaries")


def test_upsert_projects_current_identities_and_coalesces_older_events() -> None:
    project = _resource(
        "project-1",
        "project",
        name="Apollo",
        description="Cooling programme",
        source_version=2,
    )
    entity_resource = _resource("entity-1", "entity", name="Pump 7")
    entity = EntitySnapshot(
        resource=entity_resource,
        owning_topic_resource_id=ResourceId("topic-equipment"),
    )
    feed = _ChangeFeed(
        claims=[
            _claim(
                _change("1", "project-1", "project", 1),
                _change("2", "project-1", "project", 2),
                _change("3", "entity-1", "entity", 1),
            )
        ]
    )
    authority = _Authority(
        resources={project.resource_id: project, entity_resource.resource_id: entity_resource},
        domains={
            project.resource_id: ProjectSnapshot(resource=project),
            entity_resource.resource_id: entity,
        },
    )
    writer = _ProjectionWriter()

    result = asyncio.run(_worker(feed, authority, writer).process_once())

    assert result.claimed_count == 3
    assert result.projected_resource_count == 2
    identities = writer.identity_batches[0].items
    assert [item.resource_id for item in identities] == ["project-1", "entity-1"]
    assert identities[0].source_version == 2
    assert identities[0].resource_type == "project"
    assert identities[1].resource_type == "entity"
    assert writer.card_batches == []
    assert writer.embedding_calls == writer.summary_calls == 0
    assert feed.completed[0].handles == ("1", "2", "3")
    assert feed.failed == []


def test_clear_without_a_projected_node_is_a_successful_terminal_state() -> None:
    feed = _ChangeFeed(
        claims=[_claim(_change("7", "entity-7", "entity", 4, ResourceChangeKind.CLEAR))]
    )
    authority = _Authority(resources={})
    writer = _ProjectionWriter(clear_status=ProjectionWriteStatus.RESOURCE_NOT_PROJECTED)

    result = asyncio.run(_worker(feed, authority, writer).process_once())

    assert result.projected_resource_count == 1
    assert authority.resource_requests == []
    clear = writer.clear_batches[0].items[0]
    assert clear.resource_id == "entity-7"
    assert clear.source_version == clear.projection_generation == 4
    assert feed.completed[0].handles == ("7",)


def test_nonterminal_projection_outcome_fails_the_entire_claim_for_retry() -> None:
    resource = _resource("project-1", "project")
    feed = _ChangeFeed(claims=[_claim(_change("1", "project-1", "project", 1))])
    authority = _Authority(resources={resource.resource_id: resource})
    authority.domains[resource.resource_id] = ProjectSnapshot(resource=resource)
    writer = _ProjectionWriter(upsert_status=ProjectionWriteStatus.SOURCE_NOT_READY)

    with pytest.raises(ResourceProjectionBatchError, match="RuntimeError") as caught:
        asyncio.run(_worker(feed, authority, writer).process_once())

    assert caught.value.claimed_count == 1
    assert feed.completed == []
    assert feed.failed[0].resolution.handles == ("1",)
    assert feed.failed[0].reason == "resource_projection_failed:RuntimeError"


def test_project_and_topic_identities_are_written_before_hierarchies() -> None:
    events: list[str] = []
    project_parent_resource = _resource(
        "project-parent",
        "project",
        source_version=7,
    )
    project_child_resource = _resource(
        "project-child",
        "project",
        source_version=4,
    )
    topic_parent_resource = _resource("topic-parent", "topic", source_version=6)
    topic_child_resource = _resource("topic-child", "topic", source_version=3)
    project_parent = ProjectSnapshot(resource=project_parent_resource)
    project_child = ProjectSnapshot(
        resource=project_child_resource,
        parent_project_resource_id=project_parent_resource.resource_id,
    )
    topic_parent = _topic_snapshot(topic_parent_resource)
    topic_child = _topic_snapshot(
        topic_child_resource,
        parent_resource_id=topic_parent_resource.resource_id,
    )
    feed = _ChangeFeed(
        claims=[
            _claim(
                _change("1", "project-child", "project", 3),
                _change("2", "topic-child", "topic", 3),
            )
        ]
    )
    authority = _Authority(
        resources={
            project_child_resource.resource_id: project_child_resource,
            topic_child_resource.resource_id: topic_child_resource,
        },
        domains={
            project_parent_resource.resource_id: project_parent,
            project_child_resource.resource_id: project_child,
            topic_parent_resource.resource_id: topic_parent,
            topic_child_resource.resource_id: topic_child,
        },
    )
    connections = _Connections(events=events)
    writer = _ProjectionWriter(events=events)

    result = asyncio.run(_worker(feed, authority, writer, connections).process_once())

    assert result.projected_resource_count == 2
    assert events == ["identities", "connections"]
    assert authority.domain_requests == [
        ("project-child", "topic-child"),
        ("project-parent", "topic-parent"),
    ]
    writes = connections.batches[0]
    assert [write.key.connection_type_resource_id for write in writes] == [
        PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
        TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    ]
    assert [(write.key.source_resource_id, write.key.target_resource_id) for write in writes] == [
        ("project-parent", "project-child"),
        ("topic-parent", "topic-child"),
    ]
    assert writes[0].source.source_version == 7
    assert writes[0].target.source_version == 4
    assert writes[1].source.source_version == 6
    assert writes[1].target.source_version == 3
    assert feed.completed[0].handles == ("1", "2")


def test_root_project_does_not_write_a_hierarchy_connection() -> None:
    resource = _resource("project-root", "project")
    feed = _ChangeFeed(claims=[_claim(_change("1", "project-root", "project", 1))])
    authority = _Authority(
        resources={resource.resource_id: resource},
        domains={resource.resource_id: ProjectSnapshot(resource=resource)},
    )
    connections = _Connections()
    writer = _ProjectionWriter()

    result = asyncio.run(_worker(feed, authority, writer, connections).process_once())

    assert result.projected_resource_count == 1
    assert connections.batches == []
    assert len(writer.identity_batches) == 1
    assert writer.card_batches == []


def test_identity_failure_prevents_hierarchy_write_and_retries_outbox() -> None:
    events: list[str] = []
    parent_resource = _resource("project-parent", "project", source_version=2)
    child_resource = _resource("project-child", "project", source_version=3)
    feed = _ChangeFeed(claims=[_claim(_change("1", "project-child", "project", 3))])
    authority = _Authority(
        resources={child_resource.resource_id: child_resource},
        domains={
            parent_resource.resource_id: ProjectSnapshot(resource=parent_resource),
            child_resource.resource_id: ProjectSnapshot(
                resource=child_resource,
                parent_project_resource_id=parent_resource.resource_id,
            ),
        },
    )
    connections = _Connections(events=events)
    writer = _ProjectionWriter(
        upsert_status=ProjectionWriteStatus.SOURCE_NOT_READY,
        events=events,
    )

    with pytest.raises(ResourceProjectionBatchError, match="RuntimeError"):
        asyncio.run(_worker(feed, authority, writer, connections).process_once())

    assert events == ["identities"]
    assert connections.batches == []
    assert feed.completed == []
    assert feed.failed[0].resolution.handles == ("1",)
    assert feed.failed[0].reason == "resource_projection_failed:RuntimeError"


def test_drain_stops_on_the_first_empty_claim() -> None:
    resource = _resource("project-1", "project")
    feed = _ChangeFeed(
        claims=[
            _claim(_change("1", "project-1", "project", 1)),
            ClaimedResourceChanges(claim_token=None, items=()),
        ]
    )
    authority = _Authority(resources={resource.resource_id: resource})
    authority.domains[resource.resource_id] = ProjectSnapshot(resource=resource)
    writer = _ProjectionWriter()

    result = asyncio.run(_worker(feed, authority, writer).drain())

    assert result.batch_count == 1
    assert result.claimed_count == 1
    assert result.projected_resource_count == 1
    assert result.reached_empty is True
    assert len(feed.claim_requests) == 2


def _worker(
    feed: _ChangeFeed,
    authority: _Authority,
    writer: _ProjectionWriter,
    connections: _Connections | None = None,
) -> ResourceProjectionWorker:
    return ResourceProjectionWorker(
        change_feed=feed,
        resource_registry=authority,
        domain_catalog=authority,  # type: ignore[arg-type]
        connection_commands=connections or _Connections(),  # type: ignore[arg-type]
        projection_writer=writer,  # type: ignore[arg-type]
        consumer="test-projector",
        batch_size=10,
        lease_seconds=30,
    )


def _topic_snapshot(
    resource: ResourceSnapshot,
    *,
    parent_resource_id: ResourceId | None = None,
) -> TopicSnapshot:
    return TopicSnapshot(
        resource=resource,
        template_ref=DefinitionRef(
            resource_id=ResourceId("template-1"),
            version=1,
        ),
        storage=SqlStorageBinding("property_store"),
        parent_topic_resource_id=parent_resource_id,
    )


def _claim(*changes: ResourceChange) -> ClaimedResourceChanges:
    return ClaimedResourceChanges(claim_token="claim-1", items=changes)


def _change(
    handle: str,
    resource_id: str,
    resource_type: str,
    source_version: int,
    kind: ResourceChangeKind = ResourceChangeKind.UPSERT,
) -> ResourceChange:
    return ResourceChange(
        handle=ResourceChangeHandle(handle),
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType(resource_type),
        source_version=source_version,
        kind=kind,
    )


def _resource(
    resource_id: str,
    resource_type: str,
    *,
    name: str | None = None,
    description: str = "",
    source_version: int = 1,
) -> ResourceSnapshot:
    return ResourceSnapshot(
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType(resource_type),
        name=name or resource_id,
        description=description,
        status=ResourceStatus("active"),
        source_version=source_version,
    )
