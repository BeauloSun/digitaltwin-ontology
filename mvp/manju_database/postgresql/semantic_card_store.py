"""PostgreSQL authority for audited Semantic Cards and their work queues."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from manju_backend.ports.semantic_card import (
    ActivateSemanticCardGeneratorProfile,
    ClaimedSemanticCardGenerations,
    ClaimedSemanticCardProjectionChanges,
    EnsureSemanticCardGenerationJobs,
    FailSemanticCardGenerations,
    FailSemanticCardProjectionChanges,
    PublishSemanticCard,
    ResolveSemanticCardGenerations,
    ResolveSemanticCardProjectionChanges,
    SemanticCardDraft,
    SemanticCardGenerationClaim,
    SemanticCardGenerationHandle,
    SemanticCardGenerationJob,
    SemanticCardGeneratorProfileActivationOutcome,
    SemanticCardGeneratorProfileActivationStatus,
    SemanticCardGeneratorProfileInactiveError,
    SemanticCardGeneratorProfileState,
    SemanticCardProjectionChange,
    SemanticCardProjectionClaim,
    SemanticCardProjectionHandle,
    SemanticCardPublishOutcome,
    SemanticCardPublishStatus,
    SemanticCardSnapshot,
    SemanticCardStore,
    semantic_card_payload,
    semantic_card_source_input_hash,
)
from manju_backend.ports.types import (
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
)
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

_LOCK_GENERATOR_PROFILE_STATE = """
SELECT generator_profile_hash,
       activation_revision
FROM manju.semantic_card_generator_profile_state
WHERE singleton
FOR UPDATE
"""

_READ_GENERATOR_PROFILE_STATE = """
SELECT generator_profile_hash,
       activation_revision
FROM manju.semantic_card_generator_profile_state
WHERE singleton
"""

_INITIALIZE_GENERATOR_PROFILE = """
UPDATE manju.semantic_card_generator_profile_state
SET generator_profile_hash = %(generator_profile_hash)s,
    activation_revision = 1,
    activated_at = statement_timestamp()
WHERE singleton
  AND activation_revision = 0
"""

_ACTIVATE_GENERATOR_PROFILE = """
UPDATE manju.semantic_card_generator_profile_state
SET generator_profile_hash = %(generator_profile_hash)s,
    activation_revision = %(activation_revision)s,
    activated_at = statement_timestamp()
WHERE singleton
  AND activation_revision = %(expected_activation_revision)s
  AND generator_profile_hash IS NOT DISTINCT FROM %(expected_generator_profile_hash)s
"""

_CANCEL_INACTIVE_PROFILE_GENERATIONS = """
UPDATE manju.semantic_card_generation_jobs
SET completed_at = statement_timestamp(),
    completion_reason = 'profile_deactivated',
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = NULL
WHERE completed_at IS NULL
  AND (
      activation_revision <> %(activation_revision)s
      OR generator_profile_hash <> %(generator_profile_hash)s
  )
"""

_SUPERSEDE_STALE_GENERATIONS = """
UPDATE manju.semantic_card_generation_jobs AS job
SET completed_at = statement_timestamp(),
    completion_reason = 'superseded',
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = NULL
FROM manju.resources AS resource
WHERE job.resource_id = resource.resource_id
  AND job.completed_at IS NULL
  AND (
      job.resource_source_version <> resource.source_version
      OR job.generator_profile_hash <> %(generator_profile_hash)s
      OR job.activation_revision <> %(activation_revision)s
  )
"""

_FIND_GENERATION_CANDIDATES = """
SELECT resource.resource_id,
       resource.resource_type,
       resource.status,
       resource.source_version,
       resource.name,
       resource.description,
       entity.owning_topic_resource_id
FROM manju.resources AS resource
LEFT JOIN manju.entities AS entity
  ON entity.resource_id = resource.resource_id
WHERE NOT EXISTS (
    SELECT 1
    FROM manju.semantic_card_generation_jobs AS job
    WHERE job.resource_id = resource.resource_id
      AND job.resource_source_version = resource.source_version
      AND job.generator_profile_hash = %(generator_profile_hash)s
      AND job.activation_revision = %(activation_revision)s
)
ORDER BY resource.resource_id
LIMIT %(limit)s
"""

_INSERT_GENERATION_JOB = """
INSERT INTO manju.semantic_card_generation_jobs (
    resource_id,
    resource_source_version,
    source_input_hash,
    generator_profile_hash,
    activation_revision
)
VALUES (
    %(resource_id)s,
    %(resource_source_version)s,
    %(source_input_hash)s,
    %(generator_profile_hash)s,
    %(activation_revision)s
)
ON CONFLICT (
    resource_id,
    resource_source_version,
    source_input_hash,
    generator_profile_hash,
    activation_revision
) DO NOTHING
"""

_CLAIM_GENERATIONS = """
WITH candidates AS (
    SELECT job.generation_job_id
    FROM manju.semantic_card_generation_jobs AS job
    JOIN manju.resources AS resource
      ON resource.resource_id = job.resource_id
     AND resource.source_version = job.resource_source_version
    WHERE job.completed_at IS NULL
      AND job.generator_profile_hash = %(generator_profile_hash)s
      AND job.activation_revision = %(activation_revision)s
      AND job.available_at <= statement_timestamp()
      AND (
          job.claim_token IS NULL
          OR job.lease_expires_at <= statement_timestamp()
      )
      AND NOT EXISTS (
          SELECT 1
          FROM manju.semantic_card_generation_jobs AS prior
          WHERE prior.resource_id = job.resource_id
            AND prior.completed_at IS NULL
            AND prior.activation_revision = job.activation_revision
            AND prior.generation_job_id < job.generation_job_id
      )
    ORDER BY job.available_at, job.generation_job_id
    FOR UPDATE OF job SKIP LOCKED
    LIMIT %(limit)s
), claimed AS (
    UPDATE manju.semantic_card_generation_jobs AS job
    SET claimed_at = statement_timestamp(),
        lease_expires_at = statement_timestamp()
            + make_interval(secs => %(lease_seconds)s),
        claim_token = %(claim_token)s,
        attempts = job.attempts + 1
    FROM candidates
    WHERE job.generation_job_id = candidates.generation_job_id
    RETURNING job.generation_job_id,
              job.resource_id,
              job.resource_source_version,
              job.source_input_hash,
              job.generator_profile_hash,
              job.activation_revision,
              job.attempts
)
SELECT claimed.generation_job_id,
       claimed.resource_id,
       claimed.resource_source_version,
       claimed.source_input_hash,
       claimed.generator_profile_hash,
       claimed.activation_revision,
       claimed.attempts,
       resource.resource_type,
       resource.status,
       resource.name,
       resource.description,
       entity.owning_topic_resource_id
FROM claimed
JOIN manju.resources AS resource
  ON resource.resource_id = claimed.resource_id
 AND resource.source_version = claimed.resource_source_version
LEFT JOIN manju.entities AS entity
  ON entity.resource_id = resource.resource_id
ORDER BY claimed.generation_job_id
"""

_GET_GENERATION_FOR_UPDATE = """
SELECT job.generation_job_id,
       job.resource_id,
       job.resource_source_version,
       job.source_input_hash,
       job.generator_profile_hash,
       job.activation_revision,
       job.claim_token,
       job.lease_expires_at > statement_timestamp() AS lease_active,
       job.completed_at,
       job.completion_reason,
       resource.resource_type,
       resource.status,
       resource.source_version AS current_source_version,
       resource.name,
       resource.description,
       entity.owning_topic_resource_id
FROM manju.semantic_card_generation_jobs AS job
JOIN manju.resources AS resource
  ON resource.resource_id = job.resource_id
LEFT JOIN manju.entities AS entity
  ON entity.resource_id = resource.resource_id
WHERE job.generation_job_id = %(generation_job_id)s
-- Lock both halves of the publish CAS. Resource mutations also lock this row,
-- so an authoritative revision cannot commit between validation and Card publish.
FOR UPDATE OF job, resource
"""

_LOCK_CARD_RESOURCE = """
SELECT pg_advisory_xact_lock(%(lock_id)s)
"""

_GET_NEXT_CARD_VERSION = """
SELECT COALESCE(MAX(card_version), 0) + 1 AS next_card_version
FROM manju.semantic_card_versions
WHERE resource_id = %(resource_id)s
"""

_INSERT_CARD_VERSION = """
INSERT INTO manju.semantic_card_versions (
    resource_id,
    card_version,
    generation_job_id,
    resource_source_version,
    resource_type,
    schema_version,
    card,
    source_input_hash,
    card_content_hash,
    embedding_content_hash,
    generator_profile_hash,
    generator_version,
    provider,
    model,
    prompt_version
)
VALUES (
    %(resource_id)s,
    %(card_version)s,
    %(generation_job_id)s,
    %(resource_source_version)s,
    %(resource_type)s,
    %(schema_version)s,
    %(card_json)s::jsonb,
    %(source_input_hash)s,
    %(card_content_hash)s,
    %(embedding_content_hash)s,
    %(generator_profile_hash)s,
    %(generator_version)s,
    %(provider)s,
    %(model)s,
    %(prompt_version)s
)
"""

_UPSERT_CARD_HEAD = """
INSERT INTO manju.semantic_card_heads (
    resource_id,
    card_version
)
VALUES (
    %(resource_id)s,
    %(card_version)s
)
ON CONFLICT (resource_id) DO UPDATE
SET card_version = EXCLUDED.card_version,
    updated_at = statement_timestamp()
"""

_INSERT_PROJECTION_EVENT = """
INSERT INTO manju.semantic_card_projection_outbox (
    resource_id,
    card_version
)
VALUES (
    %(resource_id)s,
    %(card_version)s
)
"""

_COMPLETE_PUBLISHED_GENERATION = """
UPDATE manju.semantic_card_generation_jobs
SET completed_at = statement_timestamp(),
    completion_reason = 'published',
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = NULL
WHERE generation_job_id = %(generation_job_id)s
  AND claim_token = %(claim_token)s
  AND completed_at IS NULL
"""

_COMPLETE_STALE_GENERATION = """
UPDATE manju.semantic_card_generation_jobs
SET completed_at = statement_timestamp(),
    completion_reason = 'superseded',
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = NULL
WHERE generation_job_id = %(generation_job_id)s
  AND claim_token = %(claim_token)s
  AND completed_at IS NULL
"""

_GET_CARD_BY_GENERATION = """
SELECT resource_id,
       card_version,
       resource_source_version,
       resource_type,
       schema_version,
       card,
       source_input_hash,
       card_content_hash,
       embedding_content_hash,
       generator_profile_hash,
       generator_version,
       provider,
       model,
       prompt_version
FROM manju.semantic_card_versions
WHERE generation_job_id = %(generation_job_id)s
"""

_COMPLETE_GENERATIONS = """
UPDATE manju.semantic_card_generation_jobs
SET completed_at = statement_timestamp(),
    completion_reason = 'completed_without_card',
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = NULL
WHERE claim_token = %(claim_token)s
  AND generation_job_id = ANY(%(ids)s::bigint[])
  AND completed_at IS NULL
RETURNING generation_job_id AS id
"""

_FAIL_GENERATIONS = """
UPDATE manju.semantic_card_generation_jobs
SET available_at = statement_timestamp()
        + make_interval(secs => %(retry_after_seconds)s),
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = %(reason)s
WHERE claim_token = %(claim_token)s
  AND generation_job_id = ANY(%(ids)s::bigint[])
  AND completed_at IS NULL
RETURNING generation_job_id AS id
"""

_READ_GENERATION_RESOLUTION_STATE = """
SELECT generation_job_id AS id,
       completed_at IS NOT NULL AS completed,
       claim_token
FROM manju.semantic_card_generation_jobs
WHERE generation_job_id = ANY(%(ids)s::bigint[])
"""

_CLAIM_PROJECTION_CHANGES = """
WITH candidates AS (
    SELECT change.outbox_id
    FROM manju.semantic_card_projection_outbox AS change
    WHERE change.completed_at IS NULL
      AND change.available_at <= statement_timestamp()
      AND (
          change.claim_token IS NULL
          OR change.lease_expires_at <= statement_timestamp()
      )
      AND NOT EXISTS (
          SELECT 1
          FROM manju.semantic_card_projection_outbox AS prior
          WHERE prior.resource_id = change.resource_id
            AND prior.completed_at IS NULL
            AND prior.outbox_id < change.outbox_id
      )
    ORDER BY change.available_at, change.outbox_id
    FOR UPDATE OF change SKIP LOCKED
    LIMIT %(limit)s
), claimed AS (
    UPDATE manju.semantic_card_projection_outbox AS change
    SET claimed_at = statement_timestamp(),
        lease_expires_at = statement_timestamp()
            + make_interval(secs => %(lease_seconds)s),
        claim_token = %(claim_token)s,
        attempts = change.attempts + 1
    FROM candidates
    WHERE change.outbox_id = candidates.outbox_id
    RETURNING change.outbox_id,
              change.resource_id,
              change.card_version AS event_card_version,
              change.attempts
)
SELECT claimed.outbox_id,
       claimed.event_card_version,
       claimed.attempts,
       version.resource_id,
       version.card_version,
       version.resource_source_version,
       version.resource_type,
       version.schema_version,
       version.card,
       version.source_input_hash,
       version.card_content_hash,
       version.embedding_content_hash,
       version.generator_profile_hash,
       version.generator_version,
       version.provider,
       version.model,
       version.prompt_version
FROM claimed
JOIN manju.semantic_card_heads AS head
  ON head.resource_id = claimed.resource_id
JOIN manju.semantic_card_versions AS version
  ON version.resource_id = head.resource_id
 AND version.card_version = head.card_version
ORDER BY claimed.outbox_id
"""

_COMPLETE_PROJECTION_CHANGES = """
UPDATE manju.semantic_card_projection_outbox
SET completed_at = statement_timestamp(),
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = NULL
WHERE claim_token = %(claim_token)s
  AND outbox_id = ANY(%(ids)s::bigint[])
  AND completed_at IS NULL
RETURNING outbox_id AS id
"""

_FAIL_PROJECTION_CHANGES = """
UPDATE manju.semantic_card_projection_outbox
SET available_at = statement_timestamp()
        + make_interval(secs => %(retry_after_seconds)s),
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    last_error = %(reason)s
WHERE claim_token = %(claim_token)s
  AND outbox_id = ANY(%(ids)s::bigint[])
  AND completed_at IS NULL
RETURNING outbox_id AS id
"""

_READ_PROJECTION_RESOLUTION_STATE = """
SELECT outbox_id AS id,
       completed_at IS NOT NULL AS completed,
       claim_token
FROM manju.semantic_card_projection_outbox
WHERE outbox_id = ANY(%(ids)s::bigint[])
"""


class PostgresqlSemanticCardStore(SemanticCardStore):
    """Persist generation state, immutable cards, heads, and projection events."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def get_generator_profile(
        self,
    ) -> SemanticCardGeneratorProfileState:
        records = await self._runtime.execute_read(_READ_GENERATOR_PROFILE_STATE)
        if len(records) != 1:
            raise RuntimeError(
                "PostgreSQL Semantic Card generator profile state is missing"
            )
        return _generator_profile_state(records[0])

    async def activate_generator_profile(
        self,
        command: ActivateSemanticCardGeneratorProfile,
    ) -> SemanticCardGeneratorProfileActivationOutcome:
        if not isinstance(command, ActivateSemanticCardGeneratorProfile):
            raise ValueError("command must be ActivateSemanticCardGeneratorProfile")

        async def activate(
            transaction: PostgresqlTransaction,
        ) -> SemanticCardGeneratorProfileActivationOutcome:
            current = await _lock_generator_profile_state(transaction)
            if (
                current.activation_revision != command.expected_activation_revision
                or current.generator_profile_hash
                != command.expected_generator_profile_hash
            ):
                return SemanticCardGeneratorProfileActivationOutcome(
                    status=SemanticCardGeneratorProfileActivationStatus.CONFLICT,
                    state=current,
                    cancelled_generation_count=0,
                )
            if current.generator_profile_hash == command.generator_profile_hash:
                return SemanticCardGeneratorProfileActivationOutcome(
                    status=SemanticCardGeneratorProfileActivationStatus.UNCHANGED,
                    state=current,
                    cancelled_generation_count=0,
                )

            activated = SemanticCardGeneratorProfileState(
                generator_profile_hash=command.generator_profile_hash,
                activation_revision=current.activation_revision + 1,
            )
            updated = await transaction.execute(
                _ACTIVATE_GENERATOR_PROFILE,
                {
                    "generator_profile_hash": activated.generator_profile_hash,
                    "activation_revision": activated.activation_revision,
                    "expected_generator_profile_hash": (
                        command.expected_generator_profile_hash
                    ),
                    "expected_activation_revision": (
                        command.expected_activation_revision
                    ),
                },
            )
            if updated != 1:
                raise RuntimeError("Semantic Card generator profile CAS lost its row lock")
            cancelled = await transaction.execute(
                _CANCEL_INACTIVE_PROFILE_GENERATIONS,
                {
                    "generator_profile_hash": activated.generator_profile_hash,
                    "activation_revision": activated.activation_revision,
                },
            )
            return SemanticCardGeneratorProfileActivationOutcome(
                status=SemanticCardGeneratorProfileActivationStatus.ACTIVATED,
                state=activated,
                cancelled_generation_count=cancelled,
            )

        return await self._runtime.run_write(activate)

    async def ensure_generation_jobs(
        self,
        request: EnsureSemanticCardGenerationJobs,
    ) -> int:
        if not isinstance(request, EnsureSemanticCardGenerationJobs):
            raise ValueError("request must be EnsureSemanticCardGenerationJobs")

        async def ensure(transaction: PostgresqlTransaction) -> int:
            profile = await _lock_or_initialize_generator_profile(
                transaction,
                request.generator_profile_hash,
            )
            parameters = {
                "generator_profile_hash": request.generator_profile_hash,
                "activation_revision": profile.activation_revision,
            }
            await transaction.execute(
                _SUPERSEDE_STALE_GENERATIONS,
                parameters,
            )
            records = await transaction.fetch_all(
                _FIND_GENERATION_CANDIDATES,
                {
                    **parameters,
                    "limit": request.limit,
                },
            )
            inserted = 0
            for record in records:
                source = _source_values(
                    record,
                    request.generator_profile_hash,
                    profile.activation_revision,
                )
                inserted += await transaction.execute(
                    _INSERT_GENERATION_JOB,
                    {
                        "resource_id": str(source.resource_id),
                        "resource_source_version": source.source_version,
                        "source_input_hash": source.source_input_hash,
                        "generator_profile_hash": source.generator_profile_hash,
                        "activation_revision": source.activation_revision,
                    },
                )
            return inserted

        return await self._runtime.run_write(ensure)

    async def claim_generations(
        self,
        claim: SemanticCardGenerationClaim,
    ) -> ClaimedSemanticCardGenerations:
        if not isinstance(claim, SemanticCardGenerationClaim):
            raise ValueError("claim must be SemanticCardGenerationClaim")
        claim_token = f"{claim.consumer}:{uuid4()}"

        async def claim_active(
            transaction: PostgresqlTransaction,
        ) -> tuple[dict[str, Any], ...]:
            profile = await _lock_or_initialize_generator_profile(
                transaction,
                claim.generator_profile_hash,
            )
            return await transaction.fetch_all(
                _CLAIM_GENERATIONS,
                {
                    "claim_token": claim_token,
                    "generator_profile_hash": claim.generator_profile_hash,
                    "activation_revision": profile.activation_revision,
                    "limit": claim.limit,
                    "lease_seconds": claim.lease_seconds,
                },
            )

        records = await self._runtime.run_write(claim_active)
        items = tuple(_generation_job(record) for record in records)
        return ClaimedSemanticCardGenerations(
            claim_token=claim_token if items else None,
            items=items,
        )

    async def publish(
        self,
        request: PublishSemanticCard,
    ) -> SemanticCardPublishOutcome:
        if not isinstance(request, PublishSemanticCard):
            raise ValueError("request must be PublishSemanticCard")
        generation_job_id = _positive_handle(request.handle, "generation handle")

        async def publish(
            transaction: PostgresqlTransaction,
        ) -> SemanticCardPublishOutcome:
            active_profile = await _lock_generator_profile_state(transaction)
            record = await transaction.fetch_one(
                _GET_GENERATION_FOR_UPDATE,
                {"generation_job_id": generation_job_id},
            )
            if record is None:
                raise RuntimeError("Semantic Card generation job does not exist")

            if not _generation_matches_active_profile(record, active_profile):
                return SemanticCardPublishOutcome(
                    status=SemanticCardPublishStatus.STALE_REJECTED,
                    card=None,
                )

            if record.get("completed_at") is not None:
                if record.get("completion_reason") != "published":
                    return SemanticCardPublishOutcome(
                        status=SemanticCardPublishStatus.STALE_REJECTED,
                        card=None,
                    )
                stored = await transaction.fetch_one(
                    _GET_CARD_BY_GENERATION,
                    {"generation_job_id": generation_job_id},
                )
                if stored is None:
                    raise RuntimeError(
                        "published Semantic Card generation is missing its audited version"
                    )
                snapshot = _card_snapshot(stored)
                if (
                    snapshot.card.card_content_hash != request.draft.card_content_hash
                    or semantic_card_payload(snapshot.card) != semantic_card_payload(request.draft)
                ):
                    raise RuntimeError(
                        "Semantic Card generation was already published with different content"
                    )
                return SemanticCardPublishOutcome(
                    status=SemanticCardPublishStatus.UNCHANGED,
                    card=snapshot,
                )

            if (
                record.get("claim_token") != request.claim_token
                or record.get("lease_active") is not True
            ):
                raise RuntimeError("Semantic Card generation claim is stale")

            if not _publish_cas_matches(record, request.draft):
                if (
                    await transaction.execute(
                        _COMPLETE_STALE_GENERATION,
                        {
                            "generation_job_id": generation_job_id,
                            "claim_token": request.claim_token,
                        },
                    )
                    != 1
                ):
                    raise RuntimeError("Semantic Card generation claim became stale")
                return SemanticCardPublishOutcome(
                    status=SemanticCardPublishStatus.STALE_REJECTED,
                    card=None,
                )

            await transaction.execute(
                _LOCK_CARD_RESOURCE,
                {"lock_id": _resource_lock_id(request.draft.resource_id)},
            )
            next_record = await transaction.fetch_one(
                _GET_NEXT_CARD_VERSION,
                {"resource_id": str(request.draft.resource_id)},
            )
            if next_record is None:
                raise RuntimeError("PostgreSQL did not allocate a Semantic Card version")
            card_version = _positive_int(
                next_record.get("next_card_version"),
                "next_card_version",
            )
            parameters = _card_parameters(
                request.draft,
                generation_job_id=generation_job_id,
                card_version=card_version,
            )
            if await transaction.execute(_INSERT_CARD_VERSION, parameters) != 1:
                raise RuntimeError("PostgreSQL did not insert a Semantic Card version")
            if await transaction.execute(_UPSERT_CARD_HEAD, parameters) != 1:
                raise RuntimeError("PostgreSQL did not advance the Semantic Card head")
            if await transaction.execute(_INSERT_PROJECTION_EVENT, parameters) != 1:
                raise RuntimeError("PostgreSQL did not enqueue the Semantic Card projection")
            if (
                await transaction.execute(
                    _COMPLETE_PUBLISHED_GENERATION,
                    {
                        "generation_job_id": generation_job_id,
                        "claim_token": request.claim_token,
                    },
                )
                != 1
            ):
                raise RuntimeError("Semantic Card generation claim became stale")
            return SemanticCardPublishOutcome(
                status=SemanticCardPublishStatus.PUBLISHED,
                card=SemanticCardSnapshot(
                    card_version=card_version,
                    card=request.draft,
                ),
            )

        return await self._runtime.run_write(publish)

    async def complete_generations(
        self,
        resolution: ResolveSemanticCardGenerations,
    ) -> None:
        if not isinstance(resolution, ResolveSemanticCardGenerations):
            raise ValueError("resolution must be ResolveSemanticCardGenerations")
        await self._resolve(
            update_query=_COMPLETE_GENERATIONS,
            state_query=_READ_GENERATION_RESOLUTION_STATE,
            claim_token=resolution.claim_token,
            ids=_handles(resolution.handles, "generation handle"),
            retry_after_seconds=None,
            reason=None,
            allow_unclaimed=False,
        )

    async def fail_generations(
        self,
        failure: FailSemanticCardGenerations,
    ) -> None:
        if not isinstance(failure, FailSemanticCardGenerations):
            raise ValueError("failure must be FailSemanticCardGenerations")
        await self._resolve(
            update_query=_FAIL_GENERATIONS,
            state_query=_READ_GENERATION_RESOLUTION_STATE,
            claim_token=failure.resolution.claim_token,
            ids=_handles(failure.resolution.handles, "generation handle"),
            retry_after_seconds=failure.retry_after_seconds,
            reason=failure.reason[:4_000],
            allow_unclaimed=True,
        )

    async def claim_projection_changes(
        self,
        claim: SemanticCardProjectionClaim,
    ) -> ClaimedSemanticCardProjectionChanges:
        if not isinstance(claim, SemanticCardProjectionClaim):
            raise ValueError("claim must be SemanticCardProjectionClaim")
        claim_token = f"{claim.consumer}:{uuid4()}"
        records = await self._runtime.execute_write(
            _CLAIM_PROJECTION_CHANGES,
            {
                "claim_token": claim_token,
                "limit": claim.limit,
                "lease_seconds": claim.lease_seconds,
            },
        )
        items = tuple(_projection_change(record) for record in records)
        return ClaimedSemanticCardProjectionChanges(
            claim_token=claim_token if items else None,
            items=items,
        )

    async def complete_projection_changes(
        self,
        resolution: ResolveSemanticCardProjectionChanges,
    ) -> None:
        if not isinstance(resolution, ResolveSemanticCardProjectionChanges):
            raise ValueError("resolution must be ResolveSemanticCardProjectionChanges")
        await self._resolve(
            update_query=_COMPLETE_PROJECTION_CHANGES,
            state_query=_READ_PROJECTION_RESOLUTION_STATE,
            claim_token=resolution.claim_token,
            ids=_handles(resolution.handles, "projection handle"),
            retry_after_seconds=None,
            reason=None,
            allow_unclaimed=False,
        )

    async def fail_projection_changes(
        self,
        failure: FailSemanticCardProjectionChanges,
    ) -> None:
        if not isinstance(failure, FailSemanticCardProjectionChanges):
            raise ValueError("failure must be FailSemanticCardProjectionChanges")
        await self._resolve(
            update_query=_FAIL_PROJECTION_CHANGES,
            state_query=_READ_PROJECTION_RESOLUTION_STATE,
            claim_token=failure.resolution.claim_token,
            ids=_handles(failure.resolution.handles, "projection handle"),
            retry_after_seconds=failure.retry_after_seconds,
            reason=failure.reason[:4_000],
            allow_unclaimed=True,
        )

    async def _resolve(
        self,
        *,
        update_query: str,
        state_query: str,
        claim_token: str,
        ids: list[int],
        retry_after_seconds: int | None,
        reason: str | None,
        allow_unclaimed: bool,
    ) -> None:
        async def resolve(transaction: PostgresqlTransaction) -> None:
            parameters = {
                "claim_token": claim_token,
                "ids": ids,
                "retry_after_seconds": retry_after_seconds,
                "reason": reason,
            }
            records = await transaction.fetch_all(update_query, parameters)
            resolved_ids = {_positive_int(record.get("id"), "resolved id") for record in records}
            if resolved_ids == set(ids):
                return
            states = await transaction.fetch_all(state_query, {"ids": ids})
            if len(states) != len(ids):
                raise RuntimeError("Semantic Card work resolution contains unknown handles")
            state_by_id = {
                _positive_int(record.get("id"), "resolution state id"): record for record in states
            }
            if set(state_by_id) != set(ids):
                raise RuntimeError("Semantic Card work resolution returned duplicate handles")
            for item_id in ids:
                state = state_by_id[item_id]
                if state.get("completed") is True:
                    continue
                if allow_unclaimed and state.get("claim_token") is None:
                    continue
                raise RuntimeError("Semantic Card work claim is stale")

        await self._runtime.run_write(resolve)


async def _lock_generator_profile_state(
    transaction: PostgresqlTransaction,
) -> SemanticCardGeneratorProfileState:
    record = await transaction.fetch_one(_LOCK_GENERATOR_PROFILE_STATE)
    if record is None:
        raise RuntimeError("PostgreSQL Semantic Card generator profile state is missing")
    return _generator_profile_state(record)


async def _lock_or_initialize_generator_profile(
    transaction: PostgresqlTransaction,
    generator_profile_hash: str,
) -> SemanticCardGeneratorProfileState:
    current = await _lock_generator_profile_state(transaction)
    if current.activation_revision == 0:
        if (
            await transaction.execute(
                _INITIALIZE_GENERATOR_PROFILE,
                {"generator_profile_hash": generator_profile_hash},
            )
            != 1
        ):
            raise RuntimeError("PostgreSQL did not initialize the generator profile")
        return SemanticCardGeneratorProfileState(
            generator_profile_hash=generator_profile_hash,
            activation_revision=1,
        )
    if current.generator_profile_hash != generator_profile_hash:
        raise SemanticCardGeneratorProfileInactiveError(
            generator_profile_hash,
            current,
        )
    return current


def _generator_profile_state(
    record: Mapping[str, Any],
) -> SemanticCardGeneratorProfileState:
    activation_revision = _non_negative_int(
        record.get("activation_revision"),
        "activation_revision",
    )
    raw_hash = record.get("generator_profile_hash")
    if raw_hash is None:
        generator_profile_hash = None
    else:
        generator_profile_hash = _required_string(record, "generator_profile_hash")
    return SemanticCardGeneratorProfileState(
        generator_profile_hash=generator_profile_hash,
        activation_revision=activation_revision,
    )


def _generation_matches_active_profile(
    record: Mapping[str, Any],
    active_profile: SemanticCardGeneratorProfileState,
) -> bool:
    return (
        active_profile.activation_revision > 0
        and record.get("activation_revision") == active_profile.activation_revision
        and record.get("generator_profile_hash")
        == active_profile.generator_profile_hash
    )


def _source_values(
    record: Mapping[str, Any],
    generator_profile_hash: str,
    activation_revision: int,
) -> SemanticCardGenerationJob:
    """Reuse the generation job value type to validate a source candidate."""

    resource_id = ResourceId(_required_string(record, "resource_id"))
    resource_type = ResourceType(_required_string(record, "resource_type"))
    status = ResourceStatus(_required_string(record, "status"))
    source_version = _non_negative_int(record.get("source_version"), "source_version")
    name = _required_string(record, "name")
    description = _description(record.get("description"))
    owning_topic = _optional_resource_id(record.get("owning_topic_resource_id"))
    source_hash = semantic_card_source_input_hash(
        resource_id=resource_id,
        resource_type=resource_type,
        status=status,
        source_version=source_version,
        name=name,
        description=description,
        generator_profile_hash=generator_profile_hash,
        owning_topic_resource_id=owning_topic,
    )
    return SemanticCardGenerationJob(
        handle=SemanticCardGenerationHandle("candidate"),
        resource_id=resource_id,
        resource_type=resource_type,
        status=status,
        source_version=source_version,
        name=name,
        description=description,
        source_input_hash=source_hash,
        generator_profile_hash=generator_profile_hash,
        activation_revision=activation_revision,
        attempt_count=1,
        owning_topic_resource_id=owning_topic,
    )


def _generation_job(record: Mapping[str, Any]) -> SemanticCardGenerationJob:
    source = _source_values(
        {
            **record,
            "source_version": record.get("resource_source_version"),
        },
        _required_string(record, "generator_profile_hash"),
        _positive_int(record.get("activation_revision"), "activation_revision"),
    )
    stored_hash = _required_string(record, "source_input_hash")
    if stored_hash != source.source_input_hash:
        raise RuntimeError("Semantic Card generation source hash does not match current authority")
    return SemanticCardGenerationJob(
        handle=SemanticCardGenerationHandle(
            str(_positive_int(record.get("generation_job_id"), "generation_job_id"))
        ),
        resource_id=source.resource_id,
        resource_type=source.resource_type,
        status=source.status,
        source_version=source.source_version,
        name=source.name,
        description=source.description,
        source_input_hash=stored_hash,
        generator_profile_hash=source.generator_profile_hash,
        activation_revision=source.activation_revision,
        attempt_count=_positive_int(record.get("attempts"), "attempts"),
        owning_topic_resource_id=source.owning_topic_resource_id,
    )


def _publish_cas_matches(
    record: Mapping[str, Any],
    draft: SemanticCardDraft,
) -> bool:
    try:
        current_source = _source_values(
            {
                "resource_id": record.get("resource_id"),
                "resource_type": record.get("resource_type"),
                "status": record.get("status"),
                "source_version": record.get("current_source_version"),
                "name": record.get("name"),
                "description": record.get("description"),
                "owning_topic_resource_id": record.get("owning_topic_resource_id"),
            },
            _required_string(record, "generator_profile_hash"),
            _positive_int(record.get("activation_revision"), "activation_revision"),
        )
    except (RuntimeError, ValueError):
        return False
    return (
        _non_negative_int(
            record.get("resource_source_version"),
            "resource_source_version",
        )
        == current_source.source_version
        == draft.source_version
        and _required_string(record, "resource_id") == str(draft.resource_id)
        and current_source.resource_type == draft.resource_type
        and current_source.status == draft.status
        and current_source.name == draft.name
        and current_source.description == draft.description
        and current_source.owning_topic_resource_id == draft.owning_topic_resource_id
        and _required_string(record, "source_input_hash")
        == current_source.source_input_hash
        == draft.source_input_hash
        and current_source.generator_profile_hash == draft.generator_profile_hash
    )


def _card_parameters(
    draft: SemanticCardDraft,
    *,
    generation_job_id: int,
    card_version: int,
) -> dict[str, Any]:
    return {
        "resource_id": str(draft.resource_id),
        "card_version": card_version,
        "generation_job_id": generation_job_id,
        "resource_source_version": draft.source_version,
        "resource_type": str(draft.resource_type),
        "schema_version": draft.schema_version,
        "card_json": json.dumps(
            semantic_card_payload(draft),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ),
        "source_input_hash": draft.source_input_hash,
        "card_content_hash": draft.card_content_hash,
        "embedding_content_hash": draft.embedding_content_hash,
        "generator_profile_hash": draft.generator_profile_hash,
        "generator_version": draft.generator_version,
        "provider": draft.provider,
        "model": draft.model,
        "prompt_version": draft.prompt_version,
    }


def _projection_change(record: Mapping[str, Any]) -> SemanticCardProjectionChange:
    return SemanticCardProjectionChange(
        handle=SemanticCardProjectionHandle(
            str(_positive_int(record.get("outbox_id"), "outbox_id"))
        ),
        event_card_version=_positive_int(
            record.get("event_card_version"),
            "event_card_version",
        ),
        attempt_count=_positive_int(record.get("attempts"), "attempts"),
        current=_card_snapshot(record),
    )


def _card_snapshot(record: Mapping[str, Any]) -> SemanticCardSnapshot:
    raw_card = record.get("card")
    if isinstance(raw_card, str | bytes | bytearray):
        try:
            raw_card = json.loads(raw_card)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise RuntimeError("stored Semantic Card is invalid JSON") from error
    if not isinstance(raw_card, Mapping):
        raise RuntimeError("stored Semantic Card must be a JSON object")
    try:
        generation = raw_card["generation"]
        if not isinstance(generation, Mapping):
            raise ValueError("generation must be an object")
        raw_provenance = raw_card["provenance_refs"]
        if not isinstance(raw_provenance, list):
            raise ValueError("provenance_refs must be an array")
        draft = SemanticCardDraft(
            resource_id=ResourceId(str(raw_card["resource_id"])),
            resource_type=ResourceType(str(raw_card["resource_type"])),
            status=ResourceStatus(str(raw_card["status"])),
            source_version=raw_card["source_version"],
            name=str(raw_card["name"]),
            description=str(raw_card["description"]),
            summary=str(raw_card["summary"]),
            aliases=_string_array(raw_card["aliases"], "aliases"),
            keywords=_string_array(raw_card["keywords"], "keywords"),
            search_text=str(raw_card["search_text"]),
            embedding_text=str(raw_card["embedding_text"]),
            schema_version=raw_card["schema_version"],
            source_input_hash=str(generation["source_input_hash"]),
            generator_profile_hash=str(generation["generator_profile_hash"]),
            generator_version=str(generation["generator_version"]),
            provider=str(generation["provider"]),
            model=str(generation["model"]),
            prompt_version=str(generation["prompt_version"]),
            provenance_refs=tuple(_provenance_ref(item) for item in raw_provenance),
            owning_topic_resource_id=_optional_resource_id(
                raw_card.get("owning_topic_resource_id")
            ),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("stored Semantic Card has an invalid canonical shape") from error

    comparisons = {
        "resource_id": (str(draft.resource_id), str(record.get("resource_id"))),
        "resource_type": (str(draft.resource_type), str(record.get("resource_type"))),
        "source_version": (
            draft.source_version,
            record.get("resource_source_version"),
        ),
        "schema_version": (draft.schema_version, record.get("schema_version")),
        "source_input_hash": (
            draft.source_input_hash,
            record.get("source_input_hash"),
        ),
        "card_content_hash": (
            draft.card_content_hash,
            record.get("card_content_hash"),
        ),
        "embedding_content_hash": (
            draft.embedding_content_hash,
            record.get("embedding_content_hash"),
        ),
        "generator_profile_hash": (
            draft.generator_profile_hash,
            record.get("generator_profile_hash"),
        ),
        "generator_version": (
            draft.generator_version,
            record.get("generator_version"),
        ),
        "provider": (draft.provider, record.get("provider")),
        "model": (draft.model, record.get("model")),
        "prompt_version": (draft.prompt_version, record.get("prompt_version")),
    }
    mismatches = tuple(name for name, values in comparisons.items() if values[0] != values[1])
    if mismatches:
        raise RuntimeError(
            "stored Semantic Card columns disagree with its canonical JSON: " + ",".join(mismatches)
        )
    return SemanticCardSnapshot(
        card_version=_positive_int(record.get("card_version"), "card_version"),
        card=draft,
    )


def _provenance_ref(value: Any) -> ProvenanceRef:
    if not isinstance(value, Mapping):
        raise ValueError("provenance reference must be an object")
    resource_id = value.get("resource_id")
    if not isinstance(resource_id, str):
        raise ValueError("provenance reference resource_id must be a string")
    return ProvenanceRef(
        resource_id=ResourceId(resource_id),
        source_version=value.get("source_version"),
        locator=value.get("locator"),
    )


def _string_array(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{name} must be an array of strings")
    return tuple(value)


def _description(value: Any) -> str:
    if not isinstance(value, str):
        raise RuntimeError("PostgreSQL Semantic Card description is invalid")
    return value


def _optional_resource_id(value: Any) -> ResourceId | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("PostgreSQL Semantic Card owning Topic is invalid")
    return ResourceId(value)


def _required_string(record: Mapping[str, Any], name: str) -> str:
    value = record.get(name)
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"PostgreSQL Semantic Card {name} is invalid")
    return value


def _non_negative_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"PostgreSQL Semantic Card {name} is invalid")
    return value


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise RuntimeError(f"PostgreSQL Semantic Card {name} is invalid")
    return value


def _positive_handle(value: str, name: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} is invalid") from error
    if parsed <= 0 or str(parsed) != str(value):
        raise ValueError(f"{name} is invalid")
    return parsed


def _handles(values: tuple[str, ...], name: str) -> list[int]:
    return [_positive_handle(value, name) for value in values]


def _resource_lock_id(resource_id: ResourceId) -> int:
    digest = hashlib.sha256(str(resource_id).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)
