"""Lease-based source contract for independently rebuildable embeddings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .types import (
    ResourceId,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)


@dataclass(frozen=True, slots=True)
class SemanticProjectionTask:
    resource_id: ResourceId
    source_version: int
    embedding_text: str
    content_hash: str
    projection_generation: int
    attempt_count: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_negative_int(self.source_version, "source_version")
        require_non_empty_string(self.embedding_text, "embedding_text")
        require_non_empty_string(self.content_hash, "content_hash")
        require_non_negative_int(self.projection_generation, "projection_generation")
        require_positive_int(self.attempt_count, "attempt_count")


@dataclass(frozen=True, slots=True)
class SemanticProjectionClaimRequest:
    model_version: str
    limit: int
    lease_seconds: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.model_version, "model_version")
        require_positive_int(self.limit, "limit")
        require_positive_int(self.lease_seconds, "lease_seconds")


@dataclass(frozen=True, slots=True)
class ClaimedSemanticProjections:
    claim_token: str | None
    items: tuple[SemanticProjectionTask, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, SemanticProjectionTask) for item in self.items
        ):
            raise ValueError("items must contain only SemanticProjectionTask values")
        if self.items:
            require_non_empty_string(self.claim_token, "claim_token")
        elif self.claim_token is not None:
            raise ValueError("an empty claim cannot carry a claim_token")


@dataclass(frozen=True, slots=True)
class ResolveSemanticProjectionClaim:
    claim_token: str
    resource_ids: tuple[ResourceId, ...]

    def __post_init__(self) -> None:
        require_non_empty_string(self.claim_token, "claim_token")
        if not isinstance(self.resource_ids, tuple) or not self.resource_ids:
            raise ValueError("resource_ids must be a non-empty tuple")
        for resource_id in self.resource_ids:
            require_non_empty_string(resource_id, "resource_ids item")
        if len(set(self.resource_ids)) != len(self.resource_ids):
            raise ValueError("resource_ids must not contain duplicates")


@dataclass(frozen=True, slots=True)
class FailSemanticProjectionClaim:
    resolution: ResolveSemanticProjectionClaim
    retry_after_seconds: int
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.resolution, ResolveSemanticProjectionClaim):
            raise ValueError("resolution must be a ResolveSemanticProjectionClaim")
        require_positive_int(self.retry_after_seconds, "retry_after_seconds")
        require_non_empty_string(self.reason, "reason")


class SemanticProjectionSource(Protocol):
    """Lease Search Cards that need an embedding, independently of the PG outbox."""

    async def claim(
        self,
        request: SemanticProjectionClaimRequest,
    ) -> ClaimedSemanticProjections: ...

    async def complete(self, resolution: ResolveSemanticProjectionClaim) -> None: ...

    async def fail(self, request: FailSemanticProjectionClaim) -> None: ...
