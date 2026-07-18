"""Independent Worker that derives embeddings from current Neo4j Search Cards."""

from __future__ import annotations

from dataclasses import dataclass

from manju_backend.ports import (
    EmbeddingProjection,
    EmbeddingProjectionBatch,
    EmbeddingProvider,
    EmbeddingRequest,
    FailSemanticProjectionClaim,
    ProjectionWriteStatus,
    ResolveSemanticProjectionClaim,
    ResourceProjectionWriter,
    SemanticProjectionClaimRequest,
    SemanticProjectionSource,
)

_SUCCESSFUL_WRITE_STATUSES = frozenset(
    {ProjectionWriteStatus.APPLIED, ProjectionWriteStatus.UNCHANGED}
)


class SemanticProjectionBatchError(RuntimeError):
    def __init__(self, claimed_count: int, reason: str) -> None:
        self.claimed_count = claimed_count
        self.reason = reason
        super().__init__(f"semantic projection failed for {claimed_count} items: {reason}")


@dataclass(frozen=True, slots=True)
class SemanticProjectionBatchResult:
    claimed_count: int
    projected_count: int

    @property
    def empty(self) -> bool:
        return self.claimed_count == 0


class SemanticProjectionWorker:
    def __init__(
        self,
        *,
        source: SemanticProjectionSource,
        provider: EmbeddingProvider,
        projection_writer: ResourceProjectionWriter,
        model_version: str,
        batch_size: int = 64,
        lease_seconds: int = 60,
        retry_base_seconds: int = 5,
        retry_max_seconds: int = 900,
    ) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be blank")
        for value, name in (
            (batch_size, "batch_size"),
            (lease_seconds, "lease_seconds"),
            (retry_base_seconds, "retry_base_seconds"),
            (retry_max_seconds, "retry_max_seconds"),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if retry_max_seconds < retry_base_seconds:
            raise ValueError("retry_max_seconds must be at least retry_base_seconds")
        self._source = source
        self._provider = provider
        self._projection_writer = projection_writer
        self._model_version = model_version
        self._batch_size = batch_size
        self._lease_seconds = lease_seconds
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds

    async def process_once(self) -> SemanticProjectionBatchResult:
        claim = await self._source.claim(
            SemanticProjectionClaimRequest(
                model_version=self._model_version,
                limit=self._batch_size,
                lease_seconds=self._lease_seconds,
            )
        )
        if not claim.items:
            return SemanticProjectionBatchResult(0, 0)
        if claim.claim_token is None:
            raise RuntimeError("a non-empty semantic claim is missing its token")
        resolution = ResolveSemanticProjectionClaim(
            claim_token=claim.claim_token,
            resource_ids=tuple(item.resource_id for item in claim.items),
        )

        try:
            embedded = await self._provider.embed(
                EmbeddingRequest(tuple(item.search_text for item in claim.items))
            )
            if embedded.model_version != self._model_version:
                raise RuntimeError("embedding provider returned an unexpected model version")
            if len(embedded.embeddings) != len(claim.items):
                raise RuntimeError("embedding provider returned an unexpected item count")
            projections = tuple(
                EmbeddingProjection(
                    resource_id=item.resource_id,
                    source_version=item.source_version,
                    embedding=embedding,
                    model_version=embedded.model_version,
                    content_hash=item.content_hash,
                    projection_generation=item.projection_generation,
                    claim_token=claim.claim_token,
                )
                for item, embedding in zip(
                    claim.items,
                    embedded.embeddings,
                    strict=True,
                )
            )
            write_result = await self._projection_writer.replace_embeddings(
                EmbeddingProjectionBatch(projections)
            )
            requested_ids = {projection.resource_id for projection in projections}
            outcomes_by_id = {
                outcome.resource_id: outcome for outcome in write_result.outcomes
            }
            if outcomes_by_id.keys() != requested_ids or any(
                outcome.status not in _SUCCESSFUL_WRITE_STATUSES
                for outcome in write_result.outcomes
            ):
                raise RuntimeError("embedding projection returned invalid outcomes")
        except Exception as error:
            attempt = max(item.attempt_count for item in claim.items)
            delay = min(
                self._retry_max_seconds,
                self._retry_base_seconds * (2 ** min(attempt - 1, 20)),
            )
            reason = f"semantic_projection_failed:{type(error).__name__}"
            await self._source.fail(
                FailSemanticProjectionClaim(
                    resolution=resolution,
                    retry_after_seconds=delay,
                    reason=reason,
                )
            )
            raise SemanticProjectionBatchError(len(claim.items), reason) from error

        await self._source.complete(resolution)
        projected_count = sum(
            outcome.status in _SUCCESSFUL_WRITE_STATUSES
            for outcome in write_result.outcomes
        )
        return SemanticProjectionBatchResult(len(claim.items), projected_count)
