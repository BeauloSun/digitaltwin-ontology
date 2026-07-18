"""Mechanical PostgreSQL-to-Neo4j Resource Search Card projector."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from manju_backend.ports import (
    PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    ClaimedResourceChanges,
    ConnectionCommands,
    ConnectionEndpoint,
    ConnectionKey,
    ConnectionWrite,
    ConnectionWriteOutcome,
    ConnectionWriteStatus,
    DomainCatalog,
    EntitySnapshot,
    FailResourceChanges,
    ProjectionWriteResult,
    ProjectionWriteStatus,
    ProjectSnapshot,
    ResolveResourceChanges,
    ResourceChange,
    ResourceChangeClaim,
    ResourceChangeFeed,
    ResourceChangeKind,
    ResourceId,
    ResourceProjectionWriter,
    ResourceRegistry,
    ResourceSnapshot,
    SearchCardProjection,
    SearchCardProjectionBatch,
    SearchMaterialClear,
    SearchMaterialClearBatch,
    TopicSnapshot,
)

SEARCH_CARD_GENERATOR_VERSION = "mechanical-v1"

_SUCCESSFUL_UPSERT_STATUSES = frozenset(
    {
        ProjectionWriteStatus.APPLIED,
        ProjectionWriteStatus.UNCHANGED,
        # A newer projection has already made this outbox event obsolete.
        ProjectionWriteStatus.STALE_REJECTED,
    }
)
_SUCCESSFUL_CLEAR_STATUSES = _SUCCESSFUL_UPSERT_STATUSES | frozenset(
    {ProjectionWriteStatus.RESOURCE_NOT_PROJECTED}
)


class ResourceProjectionBatchError(RuntimeError):
    """Raised after a claimed batch has been returned to the retry queue."""

    def __init__(self, claimed_count: int, reason: str) -> None:
        if claimed_count <= 0:
            raise ValueError("claimed_count must be positive")
        if not reason:
            raise ValueError("reason must not be empty")
        self.claimed_count = claimed_count
        self.reason = reason
        super().__init__(f"Resource projection batch failed ({reason})")


@dataclass(frozen=True, slots=True)
class ResourceProjectionBatchResult:
    claimed_count: int
    projected_resource_count: int

    def __post_init__(self) -> None:
        _validate_counts(self.claimed_count, self.projected_resource_count)

    @property
    def empty(self) -> bool:
        return self.claimed_count == 0


@dataclass(frozen=True, slots=True)
class ResourceProjectionDrainResult:
    batch_count: int
    claimed_count: int
    projected_resource_count: int
    reached_empty: bool

    def __post_init__(self) -> None:
        if self.batch_count < 0:
            raise ValueError("batch_count must not be negative")
        _validate_counts(self.claimed_count, self.projected_resource_count)
        if not isinstance(self.reached_empty, bool):
            raise ValueError("reached_empty must be a boolean")


class ResourceProjectionWorker:
    """Consume committed Resource changes and maintain mechanical Search Cards.

    The worker deliberately owns neither embedding nor Summary generation.  Search
    Cards contain deterministic authoritative text only; later workers may derive
    guarded artifacts from their content hash and projection generation.
    """

    def __init__(
        self,
        *,
        change_feed: ResourceChangeFeed,
        resource_registry: ResourceRegistry,
        domain_catalog: DomainCatalog,
        connection_commands: ConnectionCommands,
        projection_writer: ResourceProjectionWriter,
        consumer: str = "neo4j-resource-projector",
        batch_size: int = 100,
        lease_seconds: int = 60,
    ) -> None:
        # Reuse the Port's validation so the worker cannot claim an invalid lease.
        ResourceChangeClaim(
            consumer=consumer,
            limit=batch_size,
            lease_seconds=lease_seconds,
        )
        self._change_feed = change_feed
        self._resource_registry = resource_registry
        self._domain_catalog = domain_catalog
        self._connection_commands = connection_commands
        self._projection_writer = projection_writer
        self._consumer = consumer
        self._batch_size = batch_size
        self._lease_seconds = lease_seconds

    async def process_once(self) -> ResourceProjectionBatchResult:
        claim = await self._change_feed.claim_changes(
            ResourceChangeClaim(
                consumer=self._consumer,
                limit=self._batch_size,
                lease_seconds=self._lease_seconds,
            )
        )
        if not claim.items:
            return ResourceProjectionBatchResult(0, 0)

        resolution = _resolution(claim)
        try:
            projected_count = await self._project(claim.items)
        except Exception as error:
            reason = type(error).__name__
            await self._change_feed.fail_changes(
                FailResourceChanges(
                    resolution=resolution,
                    # Keep database diagnostics useful without persisting exception
                    # messages that might contain credentials or backend details.
                    reason=f"resource_projection_failed:{reason}",
                )
            )
            raise ResourceProjectionBatchError(len(claim.items), reason) from error

        await self._change_feed.complete_changes(resolution)
        return ResourceProjectionBatchResult(
            claimed_count=len(claim.items),
            projected_resource_count=projected_count,
        )

    async def drain(
        self,
        *,
        max_batches: int | None = None,
    ) -> ResourceProjectionDrainResult:
        if max_batches is not None and (
            isinstance(max_batches, bool) or not isinstance(max_batches, int) or max_batches <= 0
        ):
            raise ValueError("max_batches must be a positive integer or None")

        batch_count = 0
        claimed_count = 0
        projected_count = 0
        while max_batches is None or batch_count < max_batches:
            result = await self.process_once()
            if result.empty:
                return ResourceProjectionDrainResult(
                    batch_count=batch_count,
                    claimed_count=claimed_count,
                    projected_resource_count=projected_count,
                    reached_empty=True,
                )
            batch_count += 1
            claimed_count += result.claimed_count
            projected_count += result.projected_resource_count

        return ResourceProjectionDrainResult(
            batch_count=batch_count,
            claimed_count=claimed_count,
            projected_resource_count=projected_count,
            reached_empty=False,
        )

    async def _project(self, changes: tuple[ResourceChange, ...]) -> int:
        selected = _latest_changes(changes)
        upserts = tuple(change for change in selected if change.kind is ResourceChangeKind.UPSERT)
        clears = tuple(change for change in selected if change.kind is ResourceChangeKind.CLEAR)

        if upserts:
            # Hierarchy is structural graph data, not Search Card material.  Read
            # the current PostgreSQL parent relation and establish its endpoint
            # stubs and Connection before attempting the independently rebuildable
            # Search Card.  If Search Card projection then fails, the outbox claim
            # is retried while this idempotent Connection remains usable.
            hierarchy_connections = await self._hierarchy_connections(upserts)
            if hierarchy_connections:
                outcomes = await self._connection_commands.ensure_connections(hierarchy_connections)
                _require_connection_outcomes(outcomes, hierarchy_connections)

            cards = await self._search_cards(upserts)
            result = await self._projection_writer.upsert_search_cards(
                SearchCardProjectionBatch(items=cards)
            )
            _require_outcomes(result, cards, accepted=_SUCCESSFUL_UPSERT_STATUSES)

        if clears:
            clear_items = tuple(
                SearchMaterialClear(
                    resource_id=change.resource_id,
                    source_version=change.source_version,
                    projection_generation=change.source_version,
                )
                for change in clears
            )
            result = await self._projection_writer.clear_search_material(
                SearchMaterialClearBatch(items=clear_items)
            )
            _require_outcomes(result, clear_items, accepted=_SUCCESSFUL_CLEAR_STATUSES)

        return len(selected)

    async def _hierarchy_connections(
        self,
        changes: tuple[ResourceChange, ...],
    ) -> tuple[ConnectionWrite, ...]:
        hierarchy_changes = tuple(
            change for change in changes if change.resource_type in ("project", "topic")
        )
        if not hierarchy_changes:
            return ()

        child_ids = tuple(change.resource_id for change in hierarchy_changes)
        child_domains = await self._domain_catalog.get_domains(child_ids)
        children_by_id = {domain.resource.resource_id: domain for domain in child_domains}
        if len(children_by_id) != len(child_ids):
            raise RuntimeError("a hierarchy projection is missing its child Domain")

        pending: list[tuple[ProjectSnapshot | TopicSnapshot, ResourceId, ResourceId]] = []
        for change in hierarchy_changes:
            child = children_by_id[change.resource_id]
            _validate_current_resource(change, child.resource)
            if change.resource_type == "project":
                if not isinstance(child, ProjectSnapshot):
                    raise RuntimeError("Project hierarchy routing returned a non-Project Domain")
                parent_id = child.parent_project_resource_id
                connection_type_id = PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID
            else:
                if not isinstance(child, TopicSnapshot):
                    raise RuntimeError("Topic hierarchy routing returned a non-Topic Domain")
                parent_id = child.parent_topic_resource_id
                connection_type_id = TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID

            # Root Projects and Topics have no hierarchy Connection.
            if parent_id is not None:
                pending.append((child, parent_id, connection_type_id))

        if not pending:
            return ()

        parent_ids = tuple(dict.fromkeys(item[1] for item in pending))
        parent_domains = await self._domain_catalog.get_domains(parent_ids)
        parents_by_id = {domain.resource.resource_id: domain for domain in parent_domains}
        if len(parents_by_id) != len(parent_ids):
            raise RuntimeError("a hierarchy projection is missing its current parent Domain")

        connections: list[ConnectionWrite] = []
        for child, parent_id, connection_type_id in pending:
            parent = parents_by_id[parent_id]
            if isinstance(child, ProjectSnapshot):
                if not isinstance(parent, ProjectSnapshot):
                    raise RuntimeError("a Project hierarchy parent must be a Project")
            elif not isinstance(parent, TopicSnapshot):
                raise RuntimeError("a Topic hierarchy parent must be a Topic")

            key = ConnectionKey(
                source_resource_id=parent.resource.resource_id,
                connection_type_resource_id=connection_type_id,
                target_resource_id=child.resource.resource_id,
            )
            connections.append(
                ConnectionWrite(
                    key=key,
                    source=_connection_endpoint(parent),
                    target=_connection_endpoint(child),
                )
            )
        return tuple(connections)

    async def _search_cards(
        self,
        changes: tuple[ResourceChange, ...],
    ) -> tuple[SearchCardProjection, ...]:
        resource_ids = tuple(change.resource_id for change in changes)
        resources = await self._resource_registry.get_resources(resource_ids)
        resources_by_id = {resource.resource_id: resource for resource in resources}
        if len(resources_by_id) != len(resource_ids):
            raise RuntimeError("authoritative Resource metadata is missing")

        entity_ids = tuple(
            change.resource_id for change in changes if change.resource_type == "entity"
        )
        entities_by_id: dict[ResourceId, EntitySnapshot] = {}
        if entity_ids:
            domains = await self._domain_catalog.get_domains(entity_ids)
            for domain in domains:
                if not isinstance(domain, EntitySnapshot):
                    raise RuntimeError("Entity projection routing returned a non-Entity Domain")
                entities_by_id[domain.resource.resource_id] = domain
            if len(entities_by_id) != len(entity_ids):
                raise RuntimeError("an Entity projection is missing owning Topic routing")

        cards: list[SearchCardProjection] = []
        for change in changes:
            resource = resources_by_id[change.resource_id]
            _validate_current_resource(change, resource)
            owning_topic_resource_id = None
            if resource.resource_type == "entity":
                entity = entities_by_id[change.resource_id]
                if entity.resource.source_version != resource.source_version:
                    raise RuntimeError("Entity routing and Resource metadata versions disagree")
                owning_topic_resource_id = entity.owning_topic_resource_id

            search_text = _search_text(resource)
            cards.append(
                SearchCardProjection(
                    resource_id=resource.resource_id,
                    resource_type=resource.resource_type,
                    status=resource.status,
                    source_version=resource.source_version,
                    search_text=search_text,
                    content_hash=_content_hash(search_text),
                    generator_version=SEARCH_CARD_GENERATOR_VERSION,
                    projection_generation=resource.source_version,
                    owning_topic_resource_id=owning_topic_resource_id,
                )
            )
        return tuple(cards)


def _latest_changes(changes: tuple[ResourceChange, ...]) -> tuple[ResourceChange, ...]:
    """Coalesce a claim while preserving the selected events' outbox order."""

    selected: dict[ResourceId, tuple[int, ResourceChange]] = {}
    for index, change in enumerate(changes):
        current = selected.get(change.resource_id)
        if current is None or (change.source_version, index) > (
            current[1].source_version,
            current[0],
        ):
            selected[change.resource_id] = (index, change)
    return tuple(item[1] for item in sorted(selected.values(), key=lambda item: item[0]))


def _validate_current_resource(change: ResourceChange, resource: ResourceSnapshot) -> None:
    if resource.resource_id != change.resource_id:
        raise RuntimeError("Resource Registry returned an unexpected identity")
    if resource.resource_type != change.resource_type:
        raise RuntimeError("Resource type changed between outbox and authority")
    if resource.source_version < change.source_version:
        raise RuntimeError("Resource authority is older than its committed outbox event")


def _search_text(resource: ResourceSnapshot) -> str:
    values = (
        str(resource.resource_id),
        resource.name.strip(),
        resource.description.strip(),
    )
    return "\n".join(value for value in values if value)


def _content_hash(search_text: str) -> str:
    return "sha256:" + hashlib.sha256(search_text.encode("utf-8")).hexdigest()


def _resolution(claim: ClaimedResourceChanges) -> ResolveResourceChanges:
    if claim.claim_token is None:
        raise RuntimeError("a non-empty change claim is missing its token")
    return ResolveResourceChanges(
        claim_token=claim.claim_token,
        handles=tuple(change.handle for change in claim.items),
    )


def _require_outcomes(
    result: ProjectionWriteResult,
    requested: tuple[SearchCardProjection, ...] | tuple[SearchMaterialClear, ...],
    *,
    accepted: frozenset[ProjectionWriteStatus],
) -> None:
    expected_ids = {item.resource_id for item in requested}
    outcomes_by_id = {outcome.resource_id: outcome for outcome in result.outcomes}
    if outcomes_by_id.keys() != expected_ids:
        raise RuntimeError("projection writer outcomes do not match the requested Resources")
    rejected = tuple(outcome for outcome in result.outcomes if outcome.status not in accepted)
    if rejected:
        statuses = ",".join(sorted({str(outcome.status) for outcome in rejected}))
        raise RuntimeError(f"projection writer could not apply Search Cards: {statuses}")


def _connection_endpoint(domain: ProjectSnapshot | TopicSnapshot) -> ConnectionEndpoint:
    resource = domain.resource
    return ConnectionEndpoint(
        resource_id=resource.resource_id,
        resource_type=resource.resource_type,
        source_version=resource.source_version,
    )


def _require_connection_outcomes(
    outcomes: tuple[ConnectionWriteOutcome, ...],
    requested: tuple[ConnectionWrite, ...],
) -> None:
    expected_keys = tuple(item.key for item in requested)
    returned_keys = tuple(item.key for item in outcomes)
    if returned_keys != expected_keys:
        raise RuntimeError(
            "Connection commands did not return exactly one ordered hierarchy outcome"
        )
    if any(
        outcome.status not in (ConnectionWriteStatus.CREATED, ConnectionWriteStatus.ALREADY_EXISTS)
        for outcome in outcomes
    ):
        raise RuntimeError("Connection commands returned an unsupported hierarchy status")


def _validate_counts(claimed_count: int, projected_resource_count: int) -> None:
    if claimed_count < 0 or projected_resource_count < 0:
        raise ValueError("projection counts must not be negative")
    if projected_resource_count > claimed_count:
        raise ValueError("projected_resource_count must not exceed claimed_count")
