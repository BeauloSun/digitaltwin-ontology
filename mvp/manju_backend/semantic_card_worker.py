"""Generate authoritative Semantic Cards and project them into Neo4j."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from dataclasses import dataclass
from enum import StrEnum

from manju_backend.ports.resource_projection import (
    ProjectionWriteStatus,
    ResourceProjectionWriter,
    SemanticCardProjection,
    SemanticCardProjectionBatch,
)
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
    SemanticCardGenerationJob,
    SemanticCardGeneratorProfileActivationOutcome,
    SemanticCardGeneratorProfileState,
    SemanticCardProjectionChange,
    SemanticCardProjectionClaim,
    SemanticCardPublishStatus,
    SemanticCardStore,
)
from manju_backend.ports.summary_provider import (
    SummaryLengthUnit,
    SummaryProvider,
    SummaryProviderRejected,
    SummaryProviderUnavailable,
    SummaryRequest,
)
from manju_backend.ports.types import ProvenanceRef

SEMANTIC_CARD_SCHEMA_VERSION = 1
SEMANTIC_CARD_GENERATOR_VERSION = "semantic-card-v1"
SEMANTIC_CARD_PROVIDER_NAME = "openai-compatible-chat-completions"

_SUCCESSFUL_PROJECTION_STATUSES = frozenset(
    {
        ProjectionWriteStatus.APPLIED,
        ProjectionWriteStatus.UNCHANGED,
        # The graph already reflects a later Resource/card epoch.
        ProjectionWriteStatus.STALE_REJECTED,
    }
)


class SummaryLengthPolicy(StrEnum):
    AUTO = "auto"
    CHARACTERS = "characters"
    WORDS = "words"


class _GenerationItemStatus(StrEnum):
    PUBLISHED = "published"
    STALE = "stale"
    RETRY = "retry"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class SemanticCardGenerationBatchResult:
    ensured_count: int
    claimed_count: int
    published_count: int
    stale_count: int
    retry_count: int
    rejected_count: int

    @property
    def empty(self) -> bool:
        return self.claimed_count == 0


@dataclass(frozen=True, slots=True)
class SemanticCardProjectionBatchResult:
    claimed_count: int
    projected_count: int

    @property
    def empty(self) -> bool:
        return self.claimed_count == 0


class SemanticCardProjectionBatchError(RuntimeError):
    """Raised after a projection claim has been safely returned for retry."""

    def __init__(self, claimed_count: int, reason: str) -> None:
        self.claimed_count = claimed_count
        self.reason = reason
        super().__init__(f"Semantic Card projection failed ({reason})")


class SemanticCardGenerationWorker:
    """Call the external Summary provider outside PostgreSQL transactions."""

    def __init__(
        self,
        *,
        store: SemanticCardStore,
        provider: SummaryProvider,
        model_version: str,
        prompt_version: str,
        consumer: str = "semantic-card-generator",
        batch_size: int = 8,
        lease_seconds: int = 240,
        target_length: int = 100,
        length_policy: SummaryLengthPolicy = SummaryLengthPolicy.AUTO,
        retry_base_seconds: int = 5,
        retry_max_seconds: int = 3_600,
        ensure_limit: int = 100,
    ) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be blank")
        if not prompt_version.strip():
            raise ValueError("prompt_version must not be blank")
        if not consumer.strip():
            raise ValueError("consumer must not be blank")
        for value, name, maximum in (
            (batch_size, "batch_size", 500),
            (lease_seconds, "lease_seconds", 3_600),
            (target_length, "target_length", 500),
            (retry_base_seconds, "retry_base_seconds", 86_400),
            (retry_max_seconds, "retry_max_seconds", 86_400),
            (ensure_limit, "ensure_limit", 500),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be between 1 and {maximum}")
        if retry_max_seconds < retry_base_seconds:
            raise ValueError("retry_max_seconds must be at least retry_base_seconds")
        if not isinstance(length_policy, SummaryLengthPolicy):
            raise ValueError("length_policy must be a SummaryLengthPolicy")

        self._store = store
        self._provider = provider
        self._model_version = model_version
        self._prompt_version = prompt_version
        self._consumer = consumer
        self._batch_size = batch_size
        self._lease_seconds = lease_seconds
        self._target_length = target_length
        self._length_policy = length_policy
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds
        self._ensure_limit = ensure_limit
        self.generator_profile_hash = semantic_card_generator_profile_hash(
            model_version=model_version,
            prompt_version=prompt_version,
            target_length=target_length,
            length_policy=length_policy,
        )

    async def get_profile(self) -> SemanticCardGeneratorProfileState:
        """Read the PostgreSQL-owned active generator profile fence."""

        return await self._store.get_generator_profile()

    async def activate_profile(
        self,
        *,
        expected_activation_revision: int,
        expected_generator_profile_hash: str | None,
    ) -> SemanticCardGeneratorProfileActivationOutcome:
        """Explicitly activate this worker's configured generator profile."""

        return await self._store.activate_generator_profile(
            ActivateSemanticCardGeneratorProfile(
                generator_profile_hash=self.generator_profile_hash,
                expected_activation_revision=expected_activation_revision,
                expected_generator_profile_hash=expected_generator_profile_hash,
            )
        )

    async def process_once(self) -> SemanticCardGenerationBatchResult:
        ensured_count = await self._store.ensure_generation_jobs(
            EnsureSemanticCardGenerationJobs(
                generator_profile_hash=self.generator_profile_hash,
                limit=self._ensure_limit,
            )
        )
        claim = await self._store.claim_generations(
            SemanticCardGenerationClaim(
                consumer=self._consumer,
                generator_profile_hash=self.generator_profile_hash,
                limit=self._batch_size,
                lease_seconds=self._lease_seconds,
            )
        )
        if not claim.items:
            return SemanticCardGenerationBatchResult(
                ensured_count=ensured_count,
                claimed_count=0,
                published_count=0,
                stale_count=0,
                retry_count=0,
                rejected_count=0,
            )
        if claim.claim_token is None:
            raise RuntimeError("a non-empty Semantic Card generation claim has no token")

        # A claimed batch is also the provider concurrency boundary. Starting all
        # requests together keeps a later item from waiting behind the complete
        # timeout/retry budget of every earlier item while its lease counts down.
        statuses = await asyncio.gather(*(self._process_job(claim, job) for job in claim.items))

        return SemanticCardGenerationBatchResult(
            ensured_count=ensured_count,
            claimed_count=len(claim.items),
            published_count=statuses.count(_GenerationItemStatus.PUBLISHED),
            stale_count=statuses.count(_GenerationItemStatus.STALE),
            retry_count=statuses.count(_GenerationItemStatus.RETRY),
            rejected_count=statuses.count(_GenerationItemStatus.REJECTED),
        )

    async def _process_job(
        self,
        claim: ClaimedSemanticCardGenerations,
        job: SemanticCardGenerationJob,
    ) -> _GenerationItemStatus:
        resolution = _generation_resolution(claim, job)
        if job.generator_profile_hash != self.generator_profile_hash:
            await self._store.complete_generations(resolution)
            return _GenerationItemStatus.STALE

        try:
            summary = await self._provider.summarize(
                SummaryRequest(
                    source_text=_summary_source_text(job),
                    target_length=self._target_length,
                    length_unit=_summary_length_unit(
                        job,
                        policy=self._length_policy,
                    ),
                )
            )
        except SummaryProviderRejected as error:
            # Keep rejected work recoverable. Credentials, provider policy, and
            # endpoint capabilities can change without changing the Resource or
            # generator profile, so terminal completion here would strand it
            # forever without a Card.
            await self._store.fail_generations(
                FailSemanticCardGenerations(
                    resolution=resolution,
                    retry_after_seconds=_retry_delay(
                        job.attempt_count,
                        base=self._retry_base_seconds,
                        maximum=self._retry_max_seconds,
                    ),
                    reason=f"summary_provider_rejected:{error.reason.value}",
                )
            )
            return _GenerationItemStatus.REJECTED
        except ValueError as error:
            await self._fail_job(resolution, job=job, error=error)
            return _GenerationItemStatus.RETRY
        except SummaryProviderUnavailable as error:
            await self._store.fail_generations(
                FailSemanticCardGenerations(
                    resolution=resolution,
                    retry_after_seconds=_provider_retry_delay(
                        error,
                        job=job,
                        base=self._retry_base_seconds,
                        maximum=self._retry_max_seconds,
                    ),
                    reason=f"summary_provider_unavailable:{error.reason.value}",
                )
            )
            return _GenerationItemStatus.RETRY
        except Exception as error:
            await self._fail_job(resolution, job=job, error=error)
            return _GenerationItemStatus.RETRY

        try:
            if summary.model_version != self._model_version:
                raise RuntimeError("Summary provider returned an unexpected model version")
            outcome = await self._store.publish(
                PublishSemanticCard(
                    claim_token=claim.claim_token,
                    handle=job.handle,
                    draft=_semantic_card_draft(
                        job,
                        summary=summary.summary,
                        model_version=summary.model_version,
                        prompt_version=self._prompt_version,
                    ),
                )
            )
        except Exception as error:
            await self._fail_job(resolution, job=job, error=error)
            return _GenerationItemStatus.RETRY

        if outcome.status in (
            SemanticCardPublishStatus.PUBLISHED,
            SemanticCardPublishStatus.UNCHANGED,
        ):
            return _GenerationItemStatus.PUBLISHED

        # The Resource changed while the external request was in flight.
        await self._store.complete_generations(resolution)
        return _GenerationItemStatus.STALE

    async def _fail_job(
        self,
        resolution: ResolveSemanticCardGenerations,
        *,
        job: SemanticCardGenerationJob,
        error: Exception,
    ) -> None:
        await self._store.fail_generations(
            FailSemanticCardGenerations(
                resolution=resolution,
                retry_after_seconds=_retry_delay(
                    job.attempt_count,
                    base=self._retry_base_seconds,
                    maximum=self._retry_max_seconds,
                ),
                # Persist only a stable class name, never model output,
                # source text, endpoints, or credential-bearing errors.
                reason=f"semantic_card_generation_failed:{type(error).__name__}",
            )
        )


class SemanticCardProjectionWorker:
    """Project only PostgreSQL-published Semantic Cards into Neo4j."""

    def __init__(
        self,
        *,
        store: SemanticCardStore,
        projection_writer: ResourceProjectionWriter,
        consumer: str = "neo4j-semantic-card-projector",
        batch_size: int = 100,
        lease_seconds: int = 60,
        retry_base_seconds: int = 5,
        retry_max_seconds: int = 900,
    ) -> None:
        SemanticCardProjectionClaim(
            consumer=consumer,
            limit=batch_size,
            lease_seconds=lease_seconds,
        )
        if (
            isinstance(retry_base_seconds, bool)
            or not isinstance(retry_base_seconds, int)
            or retry_base_seconds <= 0
        ):
            raise ValueError("retry_base_seconds must be a positive integer")
        if (
            isinstance(retry_max_seconds, bool)
            or not isinstance(retry_max_seconds, int)
            or retry_max_seconds < retry_base_seconds
            or retry_max_seconds > 86_400
        ):
            raise ValueError("retry_max_seconds must be between retry_base_seconds and 86400")
        self._store = store
        self._projection_writer = projection_writer
        self._consumer = consumer
        self._batch_size = batch_size
        self._lease_seconds = lease_seconds
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds

    async def process_once(self) -> SemanticCardProjectionBatchResult:
        claim = await self._store.claim_projection_changes(
            SemanticCardProjectionClaim(
                consumer=self._consumer,
                limit=self._batch_size,
                lease_seconds=self._lease_seconds,
            )
        )
        if not claim.items:
            return SemanticCardProjectionBatchResult(0, 0)
        projections = tuple(_semantic_card_projection(item) for item in claim.items)
        try:
            result = await self._projection_writer.upsert_semantic_cards(
                SemanticCardProjectionBatch(projections)
            )
            expected_ids = {item.resource_id for item in projections}
            outcomes_by_id = {item.resource_id: item for item in result.outcomes}
            if outcomes_by_id.keys() != expected_ids:
                raise RuntimeError("Semantic Card projection returned invalid outcomes")
        except Exception as error:
            await self._return_for_retry(
                claim,
                claim.items,
                reason=f"semantic_card_projection_failed:{type(error).__name__}",
            )
            raise SemanticCardProjectionBatchError(
                len(claim.items),
                type(error).__name__,
            ) from error

        successful = tuple(
            change
            for change in claim.items
            if outcomes_by_id[change.current.card.resource_id].status
            in _SUCCESSFUL_PROJECTION_STATUSES
        )
        failed = tuple(
            change
            for change in claim.items
            if outcomes_by_id[change.current.card.resource_id].status
            not in _SUCCESSFUL_PROJECTION_STATUSES
        )

        # Resolve by outcome so one conflicting Resource cannot poison every
        # otherwise valid event in the same PostgreSQL outbox claim.
        if successful:
            await self._store.complete_projection_changes(_projection_resolution(claim, successful))
        if failed:
            statuses = ",".join(
                sorted(
                    {
                        outcomes_by_id[change.current.card.resource_id].status.value
                        for change in failed
                    }
                )
            )
            reason = f"semantic_card_projection_rejected:{statuses}"
            await self._return_for_retry(claim, failed, reason=reason)
            raise SemanticCardProjectionBatchError(len(failed), reason)

        return SemanticCardProjectionBatchResult(
            claimed_count=len(claim.items),
            projected_count=len(claim.items),
        )

    async def _return_for_retry(
        self,
        claim: ClaimedSemanticCardProjectionChanges,
        changes: tuple[SemanticCardProjectionChange, ...],
        *,
        reason: str,
    ) -> None:
        by_delay: dict[int, list[SemanticCardProjectionChange]] = {}
        for change in changes:
            delay = _retry_delay(
                change.attempt_count,
                base=self._retry_base_seconds,
                maximum=self._retry_max_seconds,
            )
            by_delay.setdefault(delay, []).append(change)
        for delay, grouped_changes in by_delay.items():
            await self._store.fail_projection_changes(
                FailSemanticCardProjectionChanges(
                    resolution=_projection_resolution(
                        claim,
                        tuple(grouped_changes),
                    ),
                    retry_after_seconds=delay,
                    reason=reason,
                )
            )


def semantic_card_generator_profile_hash(
    *,
    model_version: str,
    prompt_version: str,
    target_length: int,
    length_policy: SummaryLengthPolicy,
) -> str:
    if not model_version.strip() or not prompt_version.strip():
        raise ValueError("model_version and prompt_version must not be blank")
    if (
        isinstance(target_length, bool)
        or not isinstance(target_length, int)
        or not 1 <= target_length <= 500
    ):
        raise ValueError("target_length must be between 1 and 500")
    if not isinstance(length_policy, SummaryLengthPolicy):
        raise ValueError("length_policy must be a SummaryLengthPolicy")
    canonical = json.dumps(
        {
            "generator_version": SEMANTIC_CARD_GENERATOR_VERSION,
            "length_policy": length_policy.value,
            "model_version": model_version,
            "prompt_version": prompt_version,
            "provider": SEMANTIC_CARD_PROVIDER_NAME,
            "schema_version": SEMANTIC_CARD_SCHEMA_VERSION,
            "target_length": target_length,
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


def _summary_source_text(job: SemanticCardGenerationJob) -> str:
    return json.dumps(
        {
            "description": job.description,
            "name": job.name,
            "resource_type": str(job.resource_type),
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _summary_length_unit(
    job: SemanticCardGenerationJob,
    *,
    policy: SummaryLengthPolicy,
) -> SummaryLengthUnit:
    if policy is SummaryLengthPolicy.CHARACTERS:
        return SummaryLengthUnit.CHARACTERS
    if policy is SummaryLengthPolicy.WORDS:
        return SummaryLengthUnit.WORDS
    source = f"{job.name}\n{job.description}"
    return (
        SummaryLengthUnit.CHARACTERS
        if any(_is_cjk(character) for character in source)
        else SummaryLengthUnit.WORDS
    )


def _is_cjk(character: str) -> bool:
    codepoint = ord(character)
    return (
        0x3400 <= codepoint <= 0x4DBF
        or 0x4E00 <= codepoint <= 0x9FFF
        or 0xF900 <= codepoint <= 0xFAFF
    )


def _semantic_card_draft(
    job: SemanticCardGenerationJob,
    *,
    summary: str,
    model_version: str,
    prompt_version: str,
) -> SemanticCardDraft:
    search_text = _joined_unique(
        str(job.resource_id),
        job.name,
        job.description,
        summary,
    )
    embedding_text = _joined_unique(job.name, summary)
    return SemanticCardDraft(
        resource_id=job.resource_id,
        resource_type=job.resource_type,
        status=job.status,
        source_version=job.source_version,
        name=job.name,
        description=job.description,
        summary=summary,
        aliases=(),
        keywords=(),
        search_text=search_text,
        embedding_text=embedding_text,
        schema_version=SEMANTIC_CARD_SCHEMA_VERSION,
        source_input_hash=job.source_input_hash,
        generator_profile_hash=job.generator_profile_hash,
        generator_version=SEMANTIC_CARD_GENERATOR_VERSION,
        provider=SEMANTIC_CARD_PROVIDER_NAME,
        model=model_version,
        prompt_version=prompt_version,
        provenance_refs=(
            ProvenanceRef(
                resource_id=job.resource_id,
                source_version=job.source_version,
            ),
        ),
        owning_topic_resource_id=job.owning_topic_resource_id,
    )


def _semantic_card_projection(
    change: SemanticCardProjectionChange,
) -> SemanticCardProjection:
    snapshot = change.current
    card = snapshot.card
    return SemanticCardProjection(
        resource_id=card.resource_id,
        resource_type=card.resource_type,
        status=card.status,
        source_version=card.source_version,
        card_version=snapshot.card_version,
        schema_version=card.schema_version,
        name=card.name,
        summary=card.summary,
        aliases=card.aliases,
        keywords=card.keywords,
        search_text=card.search_text,
        embedding_text=card.embedding_text,
        source_input_hash=card.source_input_hash,
        card_content_hash=card.card_content_hash,
        embedding_content_hash=card.embedding_content_hash,
        generator_profile_hash=card.generator_profile_hash,
        generator_version=card.generator_version,
        provider=card.provider,
        model=card.model,
        prompt_version=card.prompt_version,
        provenance_refs=card.provenance_refs,
        owning_topic_resource_id=card.owning_topic_resource_id,
    )


def _joined_unique(*values: str) -> str:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = value.strip()
        if normalized and normalized not in seen:
            result.append(normalized)
            seen.add(normalized)
    return "\n".join(result)


def _generation_resolution(
    claim: ClaimedSemanticCardGenerations,
    job: SemanticCardGenerationJob,
) -> ResolveSemanticCardGenerations:
    if claim.claim_token is None:
        raise RuntimeError("a non-empty Semantic Card generation claim has no token")
    return ResolveSemanticCardGenerations(
        claim_token=claim.claim_token,
        handles=(job.handle,),
    )


def _projection_resolution(
    claim: ClaimedSemanticCardProjectionChanges,
    changes: tuple[SemanticCardProjectionChange, ...] | None = None,
) -> ResolveSemanticCardProjectionChanges:
    if claim.claim_token is None:
        raise RuntimeError("a non-empty Semantic Card projection claim has no token")
    selected = claim.items if changes is None else changes
    return ResolveSemanticCardProjectionChanges(
        claim_token=claim.claim_token,
        handles=tuple(item.handle for item in selected),
    )


def _provider_retry_delay(
    error: SummaryProviderUnavailable,
    *,
    job: SemanticCardGenerationJob,
    base: int,
    maximum: int,
) -> int:
    if error.retry_after_seconds is not None:
        return max(1, min(maximum, math.ceil(error.retry_after_seconds)))
    return _retry_delay(job.attempt_count, base=base, maximum=maximum)


def _retry_delay(attempt_count: int, *, base: int, maximum: int) -> int:
    return min(maximum, base * (2 ** min(max(0, attempt_count - 1), 20)))
