"""Neo4j-backed lease source for Search Cards that need embeddings."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from manju_backend.ports.semantic_projection import (
    ClaimedSemanticProjections,
    FailSemanticProjectionClaim,
    ResolveSemanticProjectionClaim,
    SemanticProjectionClaimRequest,
    SemanticProjectionSource,
    SemanticProjectionTask,
)
from manju_backend.ports.types import ResourceId
from manju_database.neo4j.runtime import Neo4jRuntime

_NEEDS_EMBEDDING = """
resource.search_card_source_version = resource.source_version
AND resource.embedding_text IS NOT NULL
AND resource.search_card_content_hash IS NOT NULL
AND resource.search_card_projection_generation IS NOT NULL
AND (
    resource.embedding IS NULL
    OR coalesce(resource.embedding_source_version, -1) <> resource.source_version
    OR coalesce(resource.embedding_content_hash, '') <>
       resource.search_card_content_hash
    OR coalesce(resource.embedding_projection_generation, -1) <>
       resource.search_card_projection_generation
    OR coalesce(resource.embedding_model, '') <> $model_version
)
"""

# The first predicate limits the candidate scan.  The dependent serial update then
# takes the node write lock; predicates after it are intentionally repeated so a
# claimant that waited behind another transaction observes the newer lease.
_CLAIM = f"""
CYPHER 25
MATCH (resource:SearchableResource)
WHERE {_NEEDS_EMBEDDING}
  AND (resource.embedding_error_model IS NULL
       OR resource.embedding_error_model <> $model_version
       OR resource.embedding_retry_after IS NULL
       OR resource.embedding_retry_after <= datetime())
  AND (resource.embedding_lease_until IS NULL
       OR resource.embedding_lease_until <= datetime())
WITH resource
ORDER BY coalesce(resource.embedding_retry_after, datetime({{epochMillis: 0}})),
         resource.resource_id
LIMIT $limit
SET resource._embedding_claim_serial =
    coalesce(resource._embedding_claim_serial, 0) + 1
WITH resource
WHERE {_NEEDS_EMBEDDING}
  AND (resource.embedding_error_model IS NULL
       OR resource.embedding_error_model <> $model_version
       OR resource.embedding_retry_after IS NULL
       OR resource.embedding_retry_after <= datetime())
  AND (resource.embedding_lease_until IS NULL
       OR resource.embedding_lease_until <= datetime())
SET resource.embedding_claim_token = $claim_token,
    resource.embedding_claim_model = $model_version,
    resource.embedding_lease_until =
        datetime() + duration({{seconds: $lease_seconds}}),
    resource.embedding_attempt_count =
        CASE
          WHEN resource.embedding_error_model = $model_version
            THEN coalesce(resource.embedding_attempt_count, 0) + 1
          ELSE 1
        END
RETURN resource.resource_id AS resource_id,
       resource.source_version AS source_version,
       resource.embedding_text AS embedding_text,
       resource.search_card_content_hash AS content_hash,
       resource.search_card_projection_generation AS projection_generation,
       resource.embedding_attempt_count AS attempt_count
ORDER BY resource.resource_id
"""

_COMPLETE = """
CYPHER 25
UNWIND $resource_ids AS resource_id
MATCH (resource:SearchableResource {resource_id: resource_id})
WHERE resource.embedding_claim_token = $claim_token
REMOVE resource.embedding_claim_token,
       resource.embedding_claim_model,
       resource.embedding_lease_until,
       resource.embedding_retry_after,
       resource.embedding_attempt_count,
       resource.embedding_error_reason,
       resource.embedding_error_model
RETURN count(resource) AS completed_count
"""

_FAIL = """
CYPHER 25
UNWIND $resource_ids AS resource_id
MATCH (resource:SearchableResource {resource_id: resource_id})
WHERE resource.embedding_claim_token = $claim_token
SET resource.embedding_retry_after =
        datetime() + duration({seconds: $retry_after_seconds}),
    resource.embedding_error_reason = $reason,
    resource.embedding_error_model = resource.embedding_claim_model
REMOVE resource.embedding_claim_token,
       resource.embedding_claim_model,
       resource.embedding_lease_until
RETURN count(resource) AS failed_count
"""


class Neo4jSemanticProjectionSource(SemanticProjectionSource):
    """Claim rebuild work directly from Neo4j; PostgreSQL outbox is not consumed."""

    def __init__(self, runtime: Neo4jRuntime, *, max_batch_size: int = 500) -> None:
        if (
            isinstance(max_batch_size, bool)
            or not isinstance(max_batch_size, int)
            or max_batch_size <= 0
        ):
            raise ValueError("max_batch_size must be a positive integer")
        self._runtime = runtime
        self._max_batch_size = max_batch_size

    async def claim(
        self,
        request: SemanticProjectionClaimRequest,
    ) -> ClaimedSemanticProjections:
        if not isinstance(request, SemanticProjectionClaimRequest):
            raise ValueError("request must be a SemanticProjectionClaimRequest")
        if request.limit > self._max_batch_size:
            raise ValueError(f"limit exceeds adapter limit {self._max_batch_size}")
        token = str(uuid4())
        records = await self._runtime.execute_write(
            _CLAIM,
            {
                "claim_token": token,
                "model_version": request.model_version,
                "limit": request.limit,
                "lease_seconds": request.lease_seconds,
            },
        )
        items = tuple(_task(record) for record in records)
        return ClaimedSemanticProjections(
            claim_token=token if items else None,
            items=items,
        )

    async def complete(self, resolution: ResolveSemanticProjectionClaim) -> None:
        if not isinstance(resolution, ResolveSemanticProjectionClaim):
            raise ValueError("resolution must be a ResolveSemanticProjectionClaim")
        await self._runtime.execute_write(
            _COMPLETE,
            {
                "claim_token": resolution.claim_token,
                "resource_ids": [str(value) for value in resolution.resource_ids],
            },
        )

    async def fail(self, request: FailSemanticProjectionClaim) -> None:
        if not isinstance(request, FailSemanticProjectionClaim):
            raise ValueError("request must be a FailSemanticProjectionClaim")
        await self._runtime.execute_write(
            _FAIL,
            {
                "claim_token": request.resolution.claim_token,
                "resource_ids": [str(value) for value in request.resolution.resource_ids],
                "retry_after_seconds": request.retry_after_seconds,
                "reason": request.reason,
            },
        )


def _task(record: Mapping[str, Any]) -> SemanticProjectionTask:
    try:
        return SemanticProjectionTask(
            resource_id=ResourceId(record["resource_id"]),
            source_version=record["source_version"],
            embedding_text=record["embedding_text"],
            content_hash=record["content_hash"],
            projection_generation=record["projection_generation"],
            attempt_count=record["attempt_count"],
        )
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("Neo4j semantic projection claim returned invalid data") from error
