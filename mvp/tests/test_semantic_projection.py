from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import pytest

from manju_backend.ports import (
    ClaimedSemanticProjections,
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    EmbeddingResult,
    FailSemanticProjectionClaim,
    ProjectionWriteOutcome,
    ProjectionWriteResult,
    ProjectionWriteStatus,
    ResolveSemanticProjectionClaim,
    ResourceId,
    SemanticProjectionClaimRequest,
    SemanticProjectionTask,
)
from manju_backend.semantic_projection_worker import (
    SemanticProjectionBatchError,
    SemanticProjectionWorker,
)
from manju_database.neo4j import Neo4jSemanticProjectionSource


def _claim(*, attempt_count: int = 1) -> ClaimedSemanticProjections:
    return ClaimedSemanticProjections(
        claim_token="lease-1",
        items=(
            SemanticProjectionTask(
                resource_id=ResourceId("entity-1"),
                source_version=2,
                search_text="entity-1\nPump 7",
                content_hash="sha256:card",
                projection_generation=2,
                attempt_count=attempt_count,
            ),
        ),
    )


@dataclass
class _Source:
    claimed: ClaimedSemanticProjections
    claim_calls: list[SemanticProjectionClaimRequest] = field(default_factory=list)
    completed: list[ResolveSemanticProjectionClaim] = field(default_factory=list)
    failed: list[FailSemanticProjectionClaim] = field(default_factory=list)

    async def claim(
        self, request: SemanticProjectionClaimRequest
    ) -> ClaimedSemanticProjections:
        self.claim_calls.append(request)
        return self.claimed

    async def complete(self, resolution: ResolveSemanticProjectionClaim) -> None:
        self.completed.append(resolution)

    async def fail(self, request: FailSemanticProjectionClaim) -> None:
        self.failed.append(request)


@dataclass
class _Provider:
    unavailable: bool = False
    calls: list[EmbeddingRequest] = field(default_factory=list)

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        self.calls.append(request)
        if self.unavailable:
            raise EmbeddingProviderUnavailable("offline")
        return EmbeddingResult("embed-v1", ((1.0, 0.0),))


@dataclass
class _Writer:
    status: ProjectionWriteStatus
    batches: list[Any] = field(default_factory=list)

    async def replace_embeddings(self, batch: Any) -> ProjectionWriteResult:
        self.batches.append(batch)
        return ProjectionWriteResult(
            (
                ProjectionWriteOutcome(
                    resource_id=batch.items[0].resource_id,
                    status=self.status,
                ),
            )
        )


def _worker(source: _Source, provider: _Provider, writer: _Writer) -> SemanticProjectionWorker:
    return SemanticProjectionWorker(
        source=source,
        provider=provider,
        projection_writer=writer,  # type: ignore[arg-type]
        model_version="embed-v1",
        retry_base_seconds=5,
        retry_max_seconds=60,
    )


def test_semantic_worker_backs_off_stale_guarded_writes_instead_of_hot_looping() -> None:
    source = _Source(_claim())
    writer = _Writer(ProjectionWriteStatus.STALE_REJECTED)

    with pytest.raises(SemanticProjectionBatchError):
        asyncio.run(_worker(source, _Provider(), writer).process_once())

    assert source.completed == []
    assert source.failed[0].resolution.resource_ids == (ResourceId("entity-1"),)
    assert source.failed[0].retry_after_seconds == 5
    projection = writer.batches[0].items[0]
    assert projection.content_hash == "sha256:card"
    assert projection.projection_generation == 2
    assert projection.claim_token == "lease-1"


def test_semantic_worker_writes_and_completes_with_the_current_claim_token() -> None:
    source = _Source(_claim())
    writer = _Writer(ProjectionWriteStatus.APPLIED)

    result = asyncio.run(_worker(source, _Provider(), writer).process_once())

    assert result.claimed_count == 1
    assert result.projected_count == 1
    assert source.completed[0].claim_token == "lease-1"
    assert source.failed == []
    assert writer.batches[0].items[0].claim_token == "lease-1"


def test_semantic_worker_persists_exponential_retry_after_provider_failure() -> None:
    source = _Source(_claim(attempt_count=3))

    with pytest.raises(SemanticProjectionBatchError):
        asyncio.run(
            _worker(
                source,
                _Provider(unavailable=True),
                _Writer(ProjectionWriteStatus.APPLIED),
            ).process_once()
        )

    assert source.completed == []
    assert source.failed[0].retry_after_seconds == 20
    assert source.failed[0].reason == (
        "semantic_projection_failed:EmbeddingProviderUnavailable"
    )


class _Runtime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute_write(
        self, query: str, parameters: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], ...]:
        values = dict(parameters or {})
        self.calls.append((query, values))
        if "RETURN resource.resource_id" in query:
            return (
                {
                    "resource_id": "entity-1",
                    "source_version": 2,
                    "search_text": "Pump",
                    "content_hash": "hash",
                    "projection_generation": 2,
                    "attempt_count": 1,
                },
            )
        return ({"completed_count": 1},)


def test_neo4j_semantic_source_leases_current_cards_without_postgresql_outbox() -> None:
    runtime = _Runtime()
    source = Neo4jSemanticProjectionSource(runtime)  # type: ignore[arg-type]

    claim = asyncio.run(
        source.claim(
            SemanticProjectionClaimRequest(
                model_version="embed-v1",
                limit=10,
                lease_seconds=30,
            )
        )
    )
    asyncio.run(
        source.complete(
            ResolveSemanticProjectionClaim(
                claim_token=claim.claim_token or "",
                resource_ids=(ResourceId("entity-1"),),
            )
        )
    )

    query, parameters = runtime.calls[0]
    assert query.count("resource.embedding_lease_until <= datetime()") == 2
    assert "coalesce(resource.embedding_model, '') <> $model_version" in query
    assert parameters["lease_seconds"] == 30
    assert "resource_change" not in query.casefold()
    assert "embedding_claim_token = $claim_token" in runtime.calls[1][0]
