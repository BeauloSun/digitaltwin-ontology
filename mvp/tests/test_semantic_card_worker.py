from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace

import pytest

from manju_backend.ports import (
    ProjectionWriteOutcome,
    ProjectionWriteResult,
    ProjectionWriteStatus,
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
)
from manju_backend.ports.semantic_card import (
    ActivateSemanticCardGeneratorProfile,
    ClaimedSemanticCardGenerations,
    ClaimedSemanticCardProjectionChanges,
    PublishSemanticCard,
    SemanticCardDraft,
    SemanticCardGenerationHandle,
    SemanticCardGenerationJob,
    SemanticCardGeneratorProfileActivationOutcome,
    SemanticCardGeneratorProfileActivationStatus,
    SemanticCardGeneratorProfileState,
    SemanticCardProjectionChange,
    SemanticCardProjectionHandle,
    SemanticCardPublishOutcome,
    SemanticCardPublishStatus,
    SemanticCardSnapshot,
)
from manju_backend.ports.summary_provider import (
    SummaryLengthUnit,
    SummaryProviderFailureReason,
    SummaryProviderRejected,
    SummaryProviderUnavailable,
    SummaryRequest,
    SummaryResult,
)
from manju_backend.semantic_card_worker import (
    SemanticCardGenerationWorker,
    SemanticCardProjectionBatchError,
    SemanticCardProjectionWorker,
    SummaryLengthPolicy,
)


@dataclass
class _Store:
    generation_claim: ClaimedSemanticCardGenerations = field(
        default_factory=lambda: ClaimedSemanticCardGenerations(None, ())
    )
    projection_claim: ClaimedSemanticCardProjectionChanges = field(
        default_factory=lambda: ClaimedSemanticCardProjectionChanges(None, ())
    )
    ensured: list[object] = field(default_factory=list)
    publishes: list[PublishSemanticCard] = field(default_factory=list)
    completed_generations: list[object] = field(default_factory=list)
    failed_generations: list[object] = field(default_factory=list)
    completed_projections: list[object] = field(default_factory=list)
    failed_projections: list[object] = field(default_factory=list)
    activations: list[object] = field(default_factory=list)

    async def get_generator_profile(
        self,
    ) -> SemanticCardGeneratorProfileState:
        return SemanticCardGeneratorProfileState(
            generator_profile_hash="sha256:active",
            activation_revision=4,
        )

    async def activate_generator_profile(
        self,
        command: ActivateSemanticCardGeneratorProfile,
    ) -> SemanticCardGeneratorProfileActivationOutcome:
        self.activations.append(command)
        return SemanticCardGeneratorProfileActivationOutcome(
            status=SemanticCardGeneratorProfileActivationStatus.ACTIVATED,
            state=SemanticCardGeneratorProfileState(
                generator_profile_hash=command.generator_profile_hash,
                activation_revision=command.expected_activation_revision + 1,
            ),
            cancelled_generation_count=2,
        )

    async def ensure_generation_jobs(self, request: object) -> int:
        self.ensured.append(request)
        return 1

    async def claim_generations(self, _claim: object) -> ClaimedSemanticCardGenerations:
        return self.generation_claim

    async def publish(self, request: PublishSemanticCard) -> SemanticCardPublishOutcome:
        self.publishes.append(request)
        return SemanticCardPublishOutcome(
            SemanticCardPublishStatus.PUBLISHED,
            SemanticCardSnapshot(card_version=4, card=request.draft),
        )

    async def complete_generations(self, resolution: object) -> None:
        self.completed_generations.append(resolution)

    async def fail_generations(self, failure: object) -> None:
        self.failed_generations.append(failure)

    async def claim_projection_changes(
        self,
        _claim: object,
    ) -> ClaimedSemanticCardProjectionChanges:
        return self.projection_claim

    async def complete_projection_changes(self, resolution: object) -> None:
        self.completed_projections.append(resolution)

    async def fail_projection_changes(self, failure: object) -> None:
        self.failed_projections.append(failure)


@dataclass
class _Provider:
    outcomes: list[SummaryResult | Exception]
    requests: list[SummaryRequest] = field(default_factory=list)

    async def summarize(self, request: SummaryRequest) -> SummaryResult:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@dataclass
class _ConcurrentProvider:
    release: asyncio.Event
    entered: int = 0
    active: int = 0
    max_active: int = 0

    async def summarize(self, _request: SummaryRequest) -> SummaryResult:
        self.entered += 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        if self.entered == 2:
            self.release.set()
        await self.release.wait()
        self.active -= 1
        return SummaryResult("Concurrent summary.", "summary-v1")


@dataclass
class _Writer:
    status: ProjectionWriteStatus = ProjectionWriteStatus.APPLIED
    statuses: dict[ResourceId, ProjectionWriteStatus] = field(default_factory=dict)
    batches: list[object] = field(default_factory=list)
    error: Exception | None = None

    async def upsert_semantic_cards(self, batch: object) -> ProjectionWriteResult:
        self.batches.append(batch)
        if self.error is not None:
            raise self.error
        return ProjectionWriteResult(
            tuple(
                ProjectionWriteOutcome(
                    item.resource_id,
                    self.statuses.get(item.resource_id, self.status),
                )
                for item in batch.items
            )
        )


def test_generation_publishes_summary_inside_one_authoritative_card() -> None:
    store = _Store()
    provider = _Provider([SummaryResult("用于冷却水循环的设备。", "summary-v1")])
    worker = SemanticCardGenerationWorker(
        store=store,  # type: ignore[arg-type]
        provider=provider,
        model_version="summary-v1",
        prompt_version="semantic-card-summary-v1",
        target_length=100,
    )
    store.generation_claim = ClaimedSemanticCardGenerations(
        claim_token="claim-1",
        items=(
            _job(
                name="冷却泵",
                description="用于冷却水循环。",
                generator_profile_hash=worker.generator_profile_hash,
            ),
        ),
    )

    result = asyncio.run(worker.process_once())

    assert result.published_count == 1
    assert result.retry_count == result.rejected_count == 0
    assert provider.requests[0].length_unit is SummaryLengthUnit.CHARACTERS
    assert "resource_id" not in provider.requests[0].source_text
    publish = store.publishes[0]
    card = publish.draft
    assert card.summary == "用于冷却水循环的设备。"
    assert card.search_text.startswith("entity-1\n冷却泵")
    assert card.embedding_text == "冷却泵\n用于冷却水循环的设备。"
    assert card.provenance_refs == (ProvenanceRef(ResourceId("entity-1"), 3),)
    assert card.generator_profile_hash == worker.generator_profile_hash


def test_generation_worker_explicitly_activates_its_computed_profile() -> None:
    store = _Store()
    worker = SemanticCardGenerationWorker(
        store=store,  # type: ignore[arg-type]
        provider=_Provider([]),
        model_version="summary-v2",
        prompt_version="semantic-card-summary-v2",
    )

    outcome = asyncio.run(
        worker.activate_profile(
            expected_activation_revision=4,
            expected_generator_profile_hash="sha256:old",
        )
    )

    command = store.activations[0]
    assert command.generator_profile_hash == worker.generator_profile_hash
    assert command.expected_activation_revision == 4
    assert command.expected_generator_profile_hash == "sha256:old"
    assert outcome.state.activation_revision == 5


def test_generation_worker_reads_the_authoritative_profile_fence() -> None:
    worker = SemanticCardGenerationWorker(
        store=_Store(),  # type: ignore[arg-type]
        provider=_Provider([]),
        model_version="summary-v2",
        prompt_version="semantic-card-summary-v2",
    )

    state = asyncio.run(worker.get_profile())

    assert state == SemanticCardGeneratorProfileState(
        generator_profile_hash="sha256:active",
        activation_revision=4,
    )


def test_generation_isolates_retryable_and_terminal_provider_failures() -> None:
    store = _Store()
    provider = _Provider(
        [
            SummaryProviderUnavailable(
                SummaryProviderFailureReason.RATE_LIMITED,
                retry_after_seconds=7.2,
            ),
            SummaryProviderRejected(SummaryProviderFailureReason.REFUSED),
        ]
    )
    worker = SemanticCardGenerationWorker(
        store=store,  # type: ignore[arg-type]
        provider=provider,
        model_version="summary-v1",
        prompt_version="semantic-card-summary-v1",
        length_policy=SummaryLengthPolicy.WORDS,
    )
    store.generation_claim = ClaimedSemanticCardGenerations(
        claim_token="claim-1",
        items=(
            _job(
                handle="1",
                resource_id="entity-1",
                generator_profile_hash=worker.generator_profile_hash,
            ),
            _job(
                handle="2",
                resource_id="entity-2",
                generator_profile_hash=worker.generator_profile_hash,
            ),
        ),
    )

    result = asyncio.run(worker.process_once())

    assert result.retry_count == 1
    assert result.rejected_count == 1
    assert len(store.failed_generations) == 2
    assert store.failed_generations[0].retry_after_seconds == 8
    assert store.failed_generations[0].reason == "summary_provider_unavailable:rate_limited"
    assert store.failed_generations[1].retry_after_seconds == 5
    assert store.failed_generations[1].reason == "summary_provider_rejected:refused"
    assert store.completed_generations == []
    assert store.publishes == []


def test_generation_can_recover_after_authentication_is_fixed() -> None:
    store = _Store()
    provider = _Provider(
        [
            SummaryProviderRejected(
                SummaryProviderFailureReason.AUTHENTICATION_FAILED,
            ),
            SummaryResult("Recovered summary.", "summary-v1"),
        ]
    )
    worker = SemanticCardGenerationWorker(
        store=store,  # type: ignore[arg-type]
        provider=provider,
        model_version="summary-v1",
        prompt_version="semantic-card-summary-v1",
    )
    store.generation_claim = ClaimedSemanticCardGenerations(
        claim_token="claim-1",
        items=(_job(generator_profile_hash=worker.generator_profile_hash),),
    )

    rejected = asyncio.run(worker.process_once())
    recovered = asyncio.run(worker.process_once())

    assert rejected.rejected_count == 1
    assert store.failed_generations[0].reason == ("summary_provider_rejected:authentication_failed")
    assert recovered.published_count == 1
    assert store.publishes[0].draft.summary == "Recovered summary."


def test_generation_starts_claimed_provider_requests_concurrently() -> None:
    async def scenario() -> tuple[object, _ConcurrentProvider]:
        store = _Store()
        provider = _ConcurrentProvider(asyncio.Event())
        worker = SemanticCardGenerationWorker(
            store=store,  # type: ignore[arg-type]
            provider=provider,
            model_version="summary-v1",
            prompt_version="semantic-card-summary-v1",
            batch_size=2,
        )
        store.generation_claim = ClaimedSemanticCardGenerations(
            claim_token="claim-1",
            items=(
                _job(
                    handle="1",
                    resource_id="entity-1",
                    generator_profile_hash=worker.generator_profile_hash,
                ),
                _job(
                    handle="2",
                    resource_id="entity-2",
                    generator_profile_hash=worker.generator_profile_hash,
                ),
            ),
        )
        result = await asyncio.wait_for(worker.process_once(), timeout=1)
        return result, provider

    result, provider = asyncio.run(scenario())

    assert result.published_count == 2
    assert provider.max_active == 2


def test_projection_maps_current_authority_and_acknowledges_outbox() -> None:
    card = _card()
    store = _Store(
        projection_claim=ClaimedSemanticCardProjectionChanges(
            claim_token="projection-claim",
            items=(
                SemanticCardProjectionChange(
                    handle=SemanticCardProjectionHandle("9"),
                    event_card_version=4,
                    attempt_count=1,
                    current=SemanticCardSnapshot(card_version=4, card=card),
                ),
            ),
        )
    )
    writer = _Writer()
    worker = SemanticCardProjectionWorker(
        store=store,  # type: ignore[arg-type]
        projection_writer=writer,  # type: ignore[arg-type]
    )

    result = asyncio.run(worker.process_once())

    assert result.projected_count == 1
    projection = writer.batches[0].items[0]
    assert projection.card_version == 4
    assert projection.summary == card.summary
    assert projection.card_content_hash == card.card_content_hash
    assert projection.embedding_content_hash == card.embedding_content_hash
    assert len(store.completed_projections) == 1
    assert store.failed_projections == []


def test_projection_failure_returns_owned_outbox_claim_for_retry() -> None:
    card = _card()
    store = _Store(
        projection_claim=ClaimedSemanticCardProjectionChanges(
            claim_token="projection-claim",
            items=(
                SemanticCardProjectionChange(
                    handle=SemanticCardProjectionHandle("9"),
                    event_card_version=4,
                    attempt_count=1,
                    current=SemanticCardSnapshot(card_version=4, card=card),
                ),
            ),
        )
    )
    writer = _Writer(error=RuntimeError("secret backend detail"))
    worker = SemanticCardProjectionWorker(
        store=store,  # type: ignore[arg-type]
        projection_writer=writer,  # type: ignore[arg-type]
    )

    with pytest.raises(SemanticCardProjectionBatchError, match="RuntimeError"):
        asyncio.run(worker.process_once())

    assert store.completed_projections == []
    assert len(store.failed_projections) == 1
    assert store.failed_projections[0].reason == ("semantic_card_projection_failed:RuntimeError")
    assert "secret backend detail" not in store.failed_projections[0].reason


def test_projection_resolves_successes_and_backs_off_only_rejected_items() -> None:
    first = _card()
    second = replace(
        first,
        resource_id=ResourceId("view-2"),
        search_text="view-2\nCooling Pump\nCooling-water circulation pump.",
        source_input_hash="sha256:source-view-2",
        provenance_refs=(ProvenanceRef(ResourceId("view-2"), 3),),
    )
    store = _Store(
        projection_claim=ClaimedSemanticCardProjectionChanges(
            claim_token="projection-claim",
            items=(
                SemanticCardProjectionChange(
                    handle=SemanticCardProjectionHandle("9"),
                    event_card_version=4,
                    attempt_count=1,
                    current=SemanticCardSnapshot(card_version=4, card=first),
                ),
                SemanticCardProjectionChange(
                    handle=SemanticCardProjectionHandle("10"),
                    event_card_version=5,
                    attempt_count=3,
                    current=SemanticCardSnapshot(card_version=5, card=second),
                ),
            ),
        )
    )
    writer = _Writer(
        statuses={
            ResourceId("view-2"): ProjectionWriteStatus.IDENTITY_CONFLICT,
        }
    )
    worker = SemanticCardProjectionWorker(
        store=store,  # type: ignore[arg-type]
        projection_writer=writer,  # type: ignore[arg-type]
        retry_base_seconds=5,
        retry_max_seconds=900,
    )

    with pytest.raises(SemanticCardProjectionBatchError) as raised:
        asyncio.run(worker.process_once())

    assert raised.value.claimed_count == 1
    assert store.completed_projections[0].handles == ("9",)
    assert store.failed_projections[0].resolution.handles == ("10",)
    assert store.failed_projections[0].retry_after_seconds == 20
    assert store.failed_projections[0].reason == (
        "semantic_card_projection_rejected:identity_conflict"
    )


def _job(
    *,
    handle: str = "1",
    resource_id: str = "entity-1",
    name: str = "Cooling Pump",
    description: str = "Circulates cooling water.",
    generator_profile_hash: str = "sha256:profile",
) -> SemanticCardGenerationJob:
    return SemanticCardGenerationJob(
        handle=SemanticCardGenerationHandle(handle),
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType("entity"),
        status=ResourceStatus("active"),
        source_version=3,
        name=name,
        description=description,
        source_input_hash=f"sha256:source-{resource_id}",
        generator_profile_hash=generator_profile_hash,
        activation_revision=3,
        attempt_count=1,
        owning_topic_resource_id=ResourceId("topic-1"),
    )


def _card() -> SemanticCardDraft:
    return SemanticCardDraft(
        resource_id=ResourceId("entity-1"),
        resource_type=ResourceType("entity"),
        status=ResourceStatus("active"),
        source_version=3,
        name="Cooling Pump",
        description="Circulates cooling water.",
        summary="Cooling-water circulation pump.",
        aliases=(),
        keywords=(),
        search_text="entity-1\nCooling Pump\nCooling-water circulation pump.",
        embedding_text="Cooling Pump\nCooling-water circulation pump.",
        schema_version=1,
        source_input_hash="sha256:source",
        generator_profile_hash="sha256:profile",
        generator_version="semantic-card-v1",
        provider="openai-compatible-chat-completions",
        model="summary-v1",
        prompt_version="semantic-card-summary-v1",
        provenance_refs=(ProvenanceRef(ResourceId("entity-1"), 3),),
        owning_topic_resource_id=ResourceId("topic-1"),
    )
