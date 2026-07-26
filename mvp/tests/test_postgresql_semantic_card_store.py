from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import pytest

from manju_backend.ports.semantic_card import (
    ActivateSemanticCardGeneratorProfile,
    EnsureSemanticCardGenerationJobs,
    FailSemanticCardGenerations,
    PublishSemanticCard,
    ResolveSemanticCardGenerations,
    SemanticCardDraft,
    SemanticCardGenerationClaim,
    SemanticCardGenerationHandle,
    SemanticCardGeneratorProfileActivationStatus,
    SemanticCardGeneratorProfileInactiveError,
    SemanticCardProjectionClaim,
    SemanticCardPublishStatus,
    semantic_card_payload,
    semantic_card_source_input_hash,
)
from manju_backend.ports.types import (
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
)
from manju_database.postgresql.semantic_card_store import (
    PostgresqlSemanticCardStore,
)


class _StubTransaction:
    def __init__(self) -> None:
        self.execute_calls: list[tuple[str, Any]] = []
        self.fetch_all_calls: list[tuple[str, Any]] = []
        self.fetch_one_calls: list[tuple[str, Any]] = []
        self.execute_handler: Callable[[str, Any], int] = lambda _query, _parameters: 1
        self.fetch_all_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.fetch_one_handler: Callable[[str, Any], dict[str, Any] | None] = (
            lambda _query, _parameters: None
        )

    async def execute(self, query: object, parameters: Any = None) -> int:
        text = str(query)
        self.execute_calls.append((text, parameters))
        return self.execute_handler(text, parameters)

    async def fetch_all(
        self,
        query: object,
        parameters: Any = None,
    ) -> tuple[dict[str, Any], ...]:
        text = str(query)
        self.fetch_all_calls.append((text, parameters))
        return self.fetch_all_handler(text, parameters)

    async def fetch_one(
        self,
        query: object,
        parameters: Any = None,
    ) -> dict[str, Any] | None:
        text = str(query)
        self.fetch_one_calls.append((text, parameters))
        return self.fetch_one_handler(text, parameters)


class _StubRuntime:
    def __init__(self) -> None:
        self.transaction = _StubTransaction()
        self.write_calls: list[tuple[str, Any]] = []
        self.write_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.read_calls: list[tuple[str, Any]] = []
        self.read_handler: Callable[[str, Any], tuple[dict[str, Any], ...]] = (
            lambda _query, _parameters: ()
        )
        self.transaction_count = 0

    async def execute_read(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        text = str(query)
        self.read_calls.append((text, parameters))
        return self.read_handler(text, parameters)

    async def execute_write(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        text = str(query)
        self.write_calls.append((text, parameters))
        return self.write_handler(text, parameters)

    async def run_write(
        self,
        operation: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        self.transaction_count += 1
        return await operation(self.transaction)


def test_ensure_scans_all_resource_types_and_hashes_current_input_with_profile() -> None:
    runtime = _StubRuntime()
    candidate = _source_record()
    returned = iter(((candidate,), ()))
    runtime.transaction.fetch_all_handler = lambda _query, _parameters: next(returned)
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: (
        _active_profile_record()
    )
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]
    request = EnsureSemanticCardGenerationJobs(
        generator_profile_hash="sha256:profile-v1",
        limit=25,
    )

    inserted = asyncio.run(adapter.ensure_generation_jobs(request))
    unchanged = asyncio.run(adapter.ensure_generation_jobs(request))

    assert inserted == 1
    assert unchanged == 0
    insert_query, parameters = next(
        (query, parameters)
        for query, parameters in runtime.transaction.execute_calls
        if "INSERT INTO manju.semantic_card_generation_jobs" in query
    )
    assert "ON CONFLICT" in insert_query
    assert parameters["resource_id"] == "view-1"
    assert parameters["resource_source_version"] == 4
    assert parameters["generator_profile_hash"] == "sha256:profile-v1"
    assert parameters["activation_revision"] == 3
    assert parameters["source_input_hash"] == _source_hash()
    assert any(
        "job.activation_revision <> %(activation_revision)s" in query
        for query, _parameters in runtime.transaction.execute_calls
    )


def test_generator_profile_state_is_read_without_taking_a_write_lock() -> None:
    runtime = _StubRuntime()
    runtime.read_handler = lambda _query, _parameters: (
        _active_profile_record(),
    )
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]

    state = asyncio.run(adapter.get_generator_profile())

    assert state.generator_profile_hash == "sha256:profile-v1"
    assert state.activation_revision == 3
    assert len(runtime.read_calls) == 1
    assert "FOR UPDATE" not in runtime.read_calls[0][0]
    assert runtime.transaction_count == 0


def test_first_worker_auto_registers_profile_but_inactive_worker_cannot_supersede() -> None:
    first_runtime = _StubRuntime()
    first_runtime.transaction.fetch_one_handler = lambda _query, _parameters: {
        "generator_profile_hash": None,
        "activation_revision": 0,
    }
    first = PostgresqlSemanticCardStore(first_runtime)  # type: ignore[arg-type]

    assert (
        asyncio.run(
            first.ensure_generation_jobs(
                EnsureSemanticCardGenerationJobs("sha256:profile-v1")
            )
        )
        == 0
    )
    assert any(
        "activation_revision = 1" in query
        for query, _parameters in first_runtime.transaction.execute_calls
    )

    inactive_runtime = _StubRuntime()
    inactive_runtime.transaction.fetch_one_handler = lambda _query, _parameters: (
        _active_profile_record()
    )
    inactive = PostgresqlSemanticCardStore(
        inactive_runtime  # type: ignore[arg-type]
    )
    with pytest.raises(SemanticCardGeneratorProfileInactiveError):
        asyncio.run(
            inactive.ensure_generation_jobs(
                EnsureSemanticCardGenerationJobs("sha256:profile-v2")
            )
        )
    assert inactive_runtime.transaction.execute_calls == []


def test_explicit_profile_activation_is_cas_and_cancels_old_leases() -> None:
    runtime = _StubRuntime()
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: (
        _active_profile_record()
    )

    def execute(query: str, _parameters: Any) -> int:
        return 2 if "completion_reason = 'profile_deactivated'" in query else 1

    runtime.transaction.execute_handler = execute
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]
    outcome = asyncio.run(
        adapter.activate_generator_profile(
            ActivateSemanticCardGeneratorProfile(
                generator_profile_hash="sha256:profile-v2",
                expected_activation_revision=3,
                expected_generator_profile_hash="sha256:profile-v1",
            )
        )
    )

    assert outcome.status is SemanticCardGeneratorProfileActivationStatus.ACTIVATED
    assert outcome.state.generator_profile_hash == "sha256:profile-v2"
    assert outcome.state.activation_revision == 4
    assert outcome.cancelled_generation_count == 2
    statements = [query for query, _parameters in runtime.transaction.execute_calls]
    assert "UPDATE manju.semantic_card_generator_profile_state" in statements[0]
    assert "completion_reason = 'profile_deactivated'" in statements[1]

    conflict_runtime = _StubRuntime()
    conflict_runtime.transaction.fetch_one_handler = lambda _query, _parameters: (
        _active_profile_record()
    )
    conflict = asyncio.run(
        PostgresqlSemanticCardStore(
            conflict_runtime  # type: ignore[arg-type]
        ).activate_generator_profile(
            ActivateSemanticCardGeneratorProfile(
                generator_profile_hash="sha256:profile-v2",
                expected_activation_revision=2,
                expected_generator_profile_hash="sha256:profile-v0",
            )
        )
    )
    assert conflict.status is SemanticCardGeneratorProfileActivationStatus.CONFLICT
    assert conflict_runtime.transaction.execute_calls == []


def test_generation_claim_hydrates_authority_and_validates_source_hash() -> None:
    runtime = _StubRuntime()
    runtime.transaction.fetch_one_handler = lambda _query, _parameters: (
        _active_profile_record()
    )
    runtime.transaction.fetch_all_handler = lambda _query, _parameters: (
        {
            "generation_job_id": 41,
            "resource_id": "view-1",
            "resource_source_version": 4,
            "source_input_hash": _source_hash(),
            "generator_profile_hash": "sha256:profile-v1",
            "activation_revision": 3,
            "attempts": 2,
            **{
                key: value
                for key, value in _source_record().items()
                if key not in {"resource_id", "source_version"}
            },
        },
    )
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]

    claimed = asyncio.run(
        adapter.claim_generations(
            SemanticCardGenerationClaim(
                consumer="summary-worker",
                generator_profile_hash="sha256:profile-v1",
                limit=8,
                lease_seconds=240,
            )
        )
    )

    assert claimed.claim_token is not None
    assert claimed.claim_token.startswith("summary-worker:")
    assert claimed.items[0].handle == "41"
    assert claimed.items[0].resource_type == "view"
    assert claimed.items[0].name == "Pump view"
    assert claimed.items[0].activation_revision == 3
    assert claimed.items[0].attempt_count == 2
    query, parameters = runtime.transaction.fetch_all_calls[0]
    assert "prior.generation_job_id < job.generation_job_id" in query
    assert "resource.source_version = job.resource_source_version" in query
    assert parameters["generator_profile_hash"] == "sha256:profile-v1"


def test_publish_atomically_appends_version_advances_head_and_enqueues_projection() -> None:
    runtime = _StubRuntime()
    draft = _draft()
    generation = _generation_record(draft)

    def fetch_one(query: str, _parameters: Any) -> dict[str, Any] | None:
        if "semantic_card_generator_profile_state" in query:
            return _active_profile_record()
        if "FROM manju.semantic_card_generation_jobs AS job" in query:
            return generation
        if "MAX(card_version)" in query:
            return {"next_card_version": 7}
        raise AssertionError(f"unexpected fetch: {query}")

    runtime.transaction.fetch_one_handler = fetch_one
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]

    outcome = asyncio.run(
        adapter.publish(
            PublishSemanticCard(
                claim_token="summary-worker:claim",
                handle=SemanticCardGenerationHandle("41"),
                draft=draft,
            )
        )
    )

    assert outcome.status is SemanticCardPublishStatus.PUBLISHED
    assert outcome.card is not None
    assert outcome.card.card_version == 7
    assert runtime.transaction_count == 1
    assert "semantic_card_generator_profile_state" in (
        runtime.transaction.fetch_one_calls[0][0]
    )
    publish_lock_query = next(
        query
        for query, _parameters in runtime.transaction.fetch_one_calls
        if "FROM manju.semantic_card_generation_jobs AS job" in query
    )
    assert "FOR UPDATE OF job, resource" in publish_lock_query
    statements = [query for query, _parameters in runtime.transaction.execute_calls]
    assert any("pg_advisory_xact_lock" in query for query in statements)
    assert any("INSERT INTO manju.semantic_card_versions" in query for query in statements)
    assert any("INSERT INTO manju.semantic_card_heads" in query for query in statements)
    assert any("INSERT INTO manju.semantic_card_projection_outbox" in query for query in statements)
    assert any("completion_reason = 'published'" in query for query in statements)
    version_parameters = next(
        parameters
        for query, parameters in runtime.transaction.execute_calls
        if "INSERT INTO manju.semantic_card_versions" in query
    )
    assert version_parameters["card_content_hash"] == draft.card_content_hash
    assert version_parameters["embedding_content_hash"] == draft.embedding_content_hash


def test_publish_is_idempotent_after_commit_and_stale_cas_is_terminal() -> None:
    draft = _draft()
    committed_runtime = _StubRuntime()
    committed_record = {
        **_generation_record(draft),
        "completed_at": "now",
        "completion_reason": "published",
        "claim_token": None,
        "lease_active": False,
    }

    def committed_fetch(query: str, _parameters: Any) -> dict[str, Any] | None:
        if "semantic_card_generator_profile_state" in query:
            return _active_profile_record()
        if "FROM manju.semantic_card_generation_jobs AS job" in query:
            return committed_record
        if "FROM manju.semantic_card_versions" in query:
            return _stored_card_record(draft, card_version=6)
        raise AssertionError(f"unexpected fetch: {query}")

    committed_runtime.transaction.fetch_one_handler = committed_fetch
    adapter = PostgresqlSemanticCardStore(
        committed_runtime  # type: ignore[arg-type]
    )
    outcome = asyncio.run(
        adapter.publish(
            PublishSemanticCard(
                claim_token="summary-worker:claim",
                handle=SemanticCardGenerationHandle("41"),
                draft=draft,
            )
        )
    )
    assert outcome.status is SemanticCardPublishStatus.UNCHANGED
    assert outcome.card is not None and outcome.card.card_version == 6
    assert committed_runtime.transaction.execute_calls == []

    stale_runtime = _StubRuntime()

    def stale_fetch(query: str, _parameters: Any) -> dict[str, Any]:
        if "semantic_card_generator_profile_state" in query:
            return _active_profile_record()
        return {
            **_generation_record(draft),
            "current_source_version": 5,
        }

    stale_runtime.transaction.fetch_one_handler = stale_fetch
    stale_adapter = PostgresqlSemanticCardStore(
        stale_runtime  # type: ignore[arg-type]
    )
    stale = asyncio.run(
        stale_adapter.publish(
            PublishSemanticCard(
                claim_token="summary-worker:claim",
                handle=SemanticCardGenerationHandle("41"),
                draft=draft,
            )
        )
    )
    assert stale.status is SemanticCardPublishStatus.STALE_REJECTED
    assert stale.card is None
    assert any(
        "completion_reason = 'superseded'" in query
        for query, _parameters in stale_runtime.transaction.execute_calls
    )
    assert all(
        "INSERT INTO manju.semantic_card_versions" not in query
        for query, _parameters in stale_runtime.transaction.execute_calls
    )


def test_publish_rejects_an_old_lease_after_profile_activation() -> None:
    runtime = _StubRuntime()
    draft = _draft()

    def fetch_one(query: str, _parameters: Any) -> dict[str, Any]:
        if "semantic_card_generator_profile_state" in query:
            return {
                "generator_profile_hash": "sha256:profile-v2",
                "activation_revision": 4,
            }
        return _generation_record(draft)

    runtime.transaction.fetch_one_handler = fetch_one
    outcome = asyncio.run(
        PostgresqlSemanticCardStore(
            runtime  # type: ignore[arg-type]
        ).publish(
            PublishSemanticCard(
                claim_token="summary-worker:claim",
                handle=SemanticCardGenerationHandle("41"),
                draft=draft,
            )
        )
    )

    assert outcome.status is SemanticCardPublishStatus.STALE_REJECTED
    assert runtime.transaction.fetch_one_calls[0][0].find(
        "semantic_card_generator_profile_state"
    ) >= 0
    assert all(
        "semantic_card_versions" not in query
        for query, _parameters in runtime.transaction.execute_calls
    )


def test_projection_claim_hydrates_current_head_not_stale_event_payload() -> None:
    runtime = _StubRuntime()
    draft = _draft()
    runtime.write_handler = lambda _query, _parameters: (
        {
            "outbox_id": 81,
            "event_card_version": 5,
            "attempts": 3,
            **_stored_card_record(draft, card_version=6),
        },
    )
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]

    claim = asyncio.run(
        adapter.claim_projection_changes(
            SemanticCardProjectionClaim(
                consumer="neo4j-card-projector",
                limit=20,
                lease_seconds=60,
            )
        )
    )

    assert claim.claim_token is not None
    assert claim.items[0].handle == "81"
    assert claim.items[0].event_card_version == 5
    assert claim.items[0].attempt_count == 3
    assert claim.items[0].current.card_version == 6
    assert claim.items[0].current.card.summary == draft.summary
    query, _parameters = runtime.write_calls[0]
    assert "prior.outbox_id < change.outbox_id" in query
    assert "JOIN manju.semantic_card_heads AS head" in query
    assert "version.card_version = head.card_version" in query


def test_generation_complete_and_fail_are_idempotent_but_reject_foreign_claim() -> None:
    runtime = _StubRuntime()
    adapter = PostgresqlSemanticCardStore(runtime)  # type: ignore[arg-type]
    resolution = ResolveSemanticCardGenerations(
        claim_token="summary-worker:claim",
        handles=(SemanticCardGenerationHandle("41"),),
    )
    responses = iter(
        (
            (),
            ({"id": 41, "completed": True, "claim_token": None},),
            (),
            ({"id": 41, "completed": False, "claim_token": None},),
            (),
            ({"id": 41, "completed": False, "claim_token": "other:claim"},),
        )
    )
    runtime.transaction.fetch_all_handler = lambda _query, _parameters: next(responses)

    asyncio.run(adapter.complete_generations(resolution))
    asyncio.run(
        adapter.fail_generations(
            FailSemanticCardGenerations(
                resolution=resolution,
                retry_after_seconds=5,
                reason="temporary",
            )
        )
    )
    with pytest.raises(RuntimeError, match="claim is stale"):
        asyncio.run(adapter.complete_generations(resolution))


def _source_record() -> dict[str, Any]:
    return {
        "resource_id": "view-1",
        "resource_type": "view",
        "status": "active",
        "source_version": 4,
        "name": "Pump view",
        "description": "A compact pump view",
        "owning_topic_resource_id": None,
    }


def _active_profile_record() -> dict[str, Any]:
    return {
        "generator_profile_hash": "sha256:profile-v1",
        "activation_revision": 3,
    }


def _source_hash() -> str:
    return semantic_card_source_input_hash(
        resource_id=ResourceId("view-1"),
        resource_type=ResourceType("view"),
        status=ResourceStatus("active"),
        source_version=4,
        name="Pump view",
        description="A compact pump view",
        generator_profile_hash="sha256:profile-v1",
        owning_topic_resource_id=None,
    )


def _draft() -> SemanticCardDraft:
    return SemanticCardDraft(
        resource_id=ResourceId("view-1"),
        resource_type=ResourceType("view"),
        status=ResourceStatus("active"),
        source_version=4,
        name="Pump view",
        description="A compact pump view",
        summary="A primary cooling pump.",
        aliases=("primary pump",),
        keywords=("cooling", "pump"),
        search_text="view-1\nPump view\nA primary cooling pump.",
        embedding_text="Pump view\nA primary cooling pump.",
        schema_version=1,
        source_input_hash=_source_hash(),
        generator_profile_hash="sha256:profile-v1",
        generator_version="semantic-card-v1",
        provider="openai-compatible",
        model="summary-v1",
        prompt_version="prompt-v1",
        provenance_refs=(ProvenanceRef(ResourceId("view-1"), 4),),
    )


def _generation_record(draft: SemanticCardDraft) -> dict[str, Any]:
    return {
        "generation_job_id": 41,
        "resource_id": str(draft.resource_id),
        "resource_source_version": draft.source_version,
        "source_input_hash": draft.source_input_hash,
        "generator_profile_hash": draft.generator_profile_hash,
        "activation_revision": 3,
        "claim_token": "summary-worker:claim",
        "lease_active": True,
        "completed_at": None,
        "completion_reason": None,
        "resource_type": str(draft.resource_type),
        "status": str(draft.status),
        "current_source_version": draft.source_version,
        "name": draft.name,
        "description": draft.description,
        "owning_topic_resource_id": None,
    }


def _stored_card_record(
    draft: SemanticCardDraft,
    *,
    card_version: int,
) -> dict[str, Any]:
    return {
        "resource_id": str(draft.resource_id),
        "card_version": card_version,
        "resource_source_version": draft.source_version,
        "resource_type": str(draft.resource_type),
        "schema_version": draft.schema_version,
        "card": semantic_card_payload(draft),
        "source_input_hash": draft.source_input_hash,
        "card_content_hash": draft.card_content_hash,
        "embedding_content_hash": draft.embedding_content_hash,
        "generator_profile_hash": draft.generator_profile_hash,
        "generator_version": draft.generator_version,
        "provider": draft.provider,
        "model": draft.model,
        "prompt_version": draft.prompt_version,
    }
