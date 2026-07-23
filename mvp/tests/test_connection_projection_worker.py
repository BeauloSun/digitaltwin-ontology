from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import pytest

from manju_backend.connection_projection_worker import (
    ConnectionProjectionBatchError,
    ConnectionProjectionWorker,
)
from manju_backend.ports.connection_commands import (
    ConnectionEndpoint,
    ConnectionWrite,
)
from manju_backend.ports.connection_graph import ConnectionKey
from manju_backend.ports.connection_projection import (
    ClaimedConnectionProjectionChanges,
    ConnectionAuthorityState,
    ConnectionProjectionChange,
    ConnectionProjectionClaim,
    ConnectionProjectionHandle,
    FailConnectionProjectionChanges,
    ResolveConnectionProjectionChanges,
)
from manju_backend.ports.types import ProvenanceRef, ResourceId, ResourceType


@dataclass
class _ChangeFeed:
    claims: list[ClaimedConnectionProjectionChanges]
    claim_requests: list[ConnectionProjectionClaim] = field(default_factory=list)
    completed: list[ResolveConnectionProjectionChanges] = field(default_factory=list)
    failed: list[FailConnectionProjectionChanges] = field(default_factory=list)

    async def claim_changes(
        self,
        request: ConnectionProjectionClaim,
    ) -> ClaimedConnectionProjectionChanges:
        self.claim_requests.append(request)
        return self.claims.pop(0)

    async def complete_changes(
        self,
        resolution: ResolveConnectionProjectionChanges,
    ) -> None:
        self.completed.append(resolution)

    async def fail_changes(
        self,
        failure: FailConnectionProjectionChanges,
    ) -> None:
        self.failed.append(failure)


@dataclass
class _ProjectionWriter:
    fail: bool = False
    batches: list[tuple[ConnectionProjectionChange, ...]] = field(
        default_factory=list
    )

    async def project_connections(
        self,
        changes: tuple[ConnectionProjectionChange, ...],
    ) -> None:
        self.batches.append(changes)
        if self.fail:
            raise RuntimeError("projection rejected")


def test_worker_reconciles_current_active_and_deleted_states_idempotently() -> None:
    active = _change(
        "11",
        "project-a",
        "contains",
        "topic-a",
        state=ConnectionAuthorityState.ACTIVE,
        authority_revision=3,
    )
    deleted = _change(
        "12",
        "entity-a",
        "related-to",
        "entity-b",
        state=ConnectionAuthorityState.DELETED,
        authority_revision=7,
    )
    feed = _ChangeFeed(claims=[_claim(active, deleted)])
    writer = _ProjectionWriter()

    result = asyncio.run(_worker(feed, writer).process_once())

    assert result.claimed_count == 2
    assert result.projected_connection_count == 2
    assert writer.batches == [(active, deleted)]
    assert tuple(item.authority_revision for item in writer.batches[0]) == (3, 7)
    assert tuple(item.state for item in writer.batches[0]) == (
        ConnectionAuthorityState.ACTIVE,
        ConnectionAuthorityState.DELETED,
    )
    assert feed.completed[0].handles == ("11", "12")
    assert feed.failed == []
    assert writer.batches[0][0].current.provenance_refs == (
        ProvenanceRef(ResourceId("document-1"), source_version=2, locator="page:4"),
    )


def test_worker_fails_entire_claim_when_revision_fenced_projection_fails() -> None:
    change = _change(
        "21",
        "entity-a",
        "related-to",
        "entity-b",
        state=ConnectionAuthorityState.ACTIVE,
        authority_revision=2,
    )
    feed = _ChangeFeed(claims=[_claim(change)])
    writer = _ProjectionWriter(fail=True)

    with pytest.raises(ConnectionProjectionBatchError, match="RuntimeError") as caught:
        asyncio.run(_worker(feed, writer).process_once())

    assert caught.value.claimed_count == 1
    assert feed.completed == []
    assert feed.failed[0].resolution.handles == ("21",)
    assert feed.failed[0].reason == "connection_projection_failed:RuntimeError"


def test_worker_drain_stops_after_first_empty_claim() -> None:
    change = _change(
        "31",
        "project-a",
        "contains",
        "topic-a",
        state=ConnectionAuthorityState.ACTIVE,
        authority_revision=1,
    )
    feed = _ChangeFeed(
        claims=[
            _claim(change),
            ClaimedConnectionProjectionChanges(claim_token=None, items=()),
        ]
    )
    writer = _ProjectionWriter()

    result = asyncio.run(_worker(feed, writer).drain())

    assert result.batch_count == 1
    assert result.claimed_count == 1
    assert result.projected_connection_count == 1
    assert result.reached_empty is True
    assert len(feed.claim_requests) == 2


def test_claim_contract_rejects_duplicate_connection_keys() -> None:
    first = _change(
        "41",
        "entity-a",
        "related-to",
        "entity-b",
        state=ConnectionAuthorityState.ACTIVE,
        authority_revision=1,
    )
    second = ConnectionProjectionChange(
        handle=ConnectionProjectionHandle("42"),
        authority_revision=2,
        state=ConnectionAuthorityState.DELETED,
        current=first.current,
    )

    with pytest.raises(ValueError, match="duplicate Connection keys"):
        _claim(first, second)


def _worker(
    feed: _ChangeFeed,
    writer: _ProjectionWriter,
) -> ConnectionProjectionWorker:
    return ConnectionProjectionWorker(
        change_feed=feed,  # type: ignore[arg-type]
        projection_writer=writer,  # type: ignore[arg-type]
        consumer="test-connection-projector",
        batch_size=10,
        lease_seconds=30,
    )


def _claim(
    *changes: ConnectionProjectionChange,
) -> ClaimedConnectionProjectionChanges:
    return ClaimedConnectionProjectionChanges(
        claim_token="connection-claim-1",
        items=changes,
    )


def _change(
    handle: str,
    source: str,
    connection_type: str,
    target: str,
    *,
    state: ConnectionAuthorityState,
    authority_revision: int,
) -> ConnectionProjectionChange:
    key = ConnectionKey(
        source_resource_id=ResourceId(source),
        connection_type_resource_id=ResourceId(connection_type),
        target_resource_id=ResourceId(target),
    )
    write = ConnectionWrite(
        key=key,
        source=ConnectionEndpoint(
            resource_id=key.source_resource_id,
            resource_type=ResourceType(
                "project" if source.startswith("project") else "entity"
            ),
            source_version=4,
        ),
        target=ConnectionEndpoint(
            resource_id=key.target_resource_id,
            resource_type=ResourceType(
                "topic" if target.startswith("topic") else "entity"
            ),
            source_version=5,
        ),
        provenance_refs=(
            ProvenanceRef(
                ResourceId("document-1"),
                source_version=2,
                locator="page:4",
            ),
        ),
    )
    return ConnectionProjectionChange(
        handle=ConnectionProjectionHandle(handle),
        authority_revision=authority_revision,
        state=state,
        current=write,
    )
