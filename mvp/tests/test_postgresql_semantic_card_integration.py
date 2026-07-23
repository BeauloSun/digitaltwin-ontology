from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

import pytest

from manju_backend.ports import ProvenanceRef, ResourceId, ResourceStatus, ResourceType
from manju_backend.ports.semantic_card import (
    ActivateSemanticCardGeneratorProfile,
    PublishSemanticCard,
    ResolveSemanticCardProjectionChanges,
    SemanticCardDraft,
    SemanticCardGenerationClaim,
    SemanticCardGeneratorProfileActivationStatus,
    SemanticCardGeneratorProfileInactiveError,
    SemanticCardProjectionClaim,
    SemanticCardPublishStatus,
    semantic_card_source_input_hash,
)
from manju_database.config import PostgresqlSettings
from manju_database.postgresql import (
    PostgresqlRuntime,
    PostgresqlSchemaManager,
    PostgresqlSemanticCardStore,
    PostgresqlTransaction,
)

_DSN = os.environ.get("MANJU_POSTGRES_INTEGRATION_DSN")
pytestmark = pytest.mark.skipif(
    _DSN is None,
    reason="set MANJU_POSTGRES_INTEGRATION_DSN for PostgreSQL integration tests",
)


def test_semantic_card_authority_and_projection_outbox_end_to_end() -> None:
    asyncio.run(_exercise_semantic_card_store())


def test_semantic_card_publish_locks_resource_side_of_cas() -> None:
    asyncio.run(_exercise_publish_cas_lock())


def test_profile_activation_fences_an_already_claimed_generation() -> None:
    asyncio.run(_exercise_profile_activation_fence())


async def _exercise_semantic_card_store() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")
    resource_id = ResourceId(f"it-semantic-card-{uuid4().hex}")
    settings = PostgresqlSettings(
        connection_name="semantic-card-integration",
        dsn=_DSN,
    )

    async with PostgresqlRuntime(settings) as runtime:
        schema = PostgresqlSchemaManager(runtime)
        await schema.migrate()
        assert (await schema.verify()).ready
        store = PostgresqlSemanticCardStore(runtime)
        profile, activation_revision = await _active_profile(runtime)
        source_hash = semantic_card_source_input_hash(
            resource_id=resource_id,
            resource_type=ResourceType("view"),
            status=ResourceStatus("active"),
            source_version=1,
            name="Integration View",
            description="Semantic Card integration fixture",
            generator_profile_hash=profile,
            owning_topic_resource_id=None,
        )

        try:
            await runtime.execute_write(
                """
                INSERT INTO manju.resources (
                    resource_id, resource_type, name, description, status, source_version
                )
                VALUES (
                    %(resource_id)s, 'view', 'Integration View',
                    'Semantic Card integration fixture', 'active', 1
                )
                """,
                {"resource_id": str(resource_id)},
            )
            await runtime.execute_write(
                """
                INSERT INTO manju.semantic_card_generation_jobs (
                    resource_id,
                    resource_source_version,
                    source_input_hash,
                    generator_profile_hash,
                    activation_revision
                )
                VALUES (
                    %(resource_id)s,
                    1,
                    %(source_input_hash)s,
                    %(generator_profile_hash)s,
                    %(activation_revision)s
                )
                """,
                {
                    "resource_id": str(resource_id),
                    "source_input_hash": source_hash,
                    "generator_profile_hash": profile,
                    "activation_revision": activation_revision,
                },
            )

            generations = await store.claim_generations(
                SemanticCardGenerationClaim(
                    consumer="integration-generator",
                    generator_profile_hash=profile,
                    limit=1,
                    lease_seconds=60,
                )
            )
            assert generations.claim_token is not None
            assert len(generations.items) == 1
            job = generations.items[0]
            outcome = await store.publish(
                PublishSemanticCard(
                    claim_token=generations.claim_token,
                    handle=job.handle,
                    draft=SemanticCardDraft(
                        resource_id=resource_id,
                        resource_type=ResourceType("view"),
                        status=ResourceStatus("active"),
                        source_version=1,
                        name="Integration View",
                        description="Semantic Card integration fixture",
                        summary="A view used to verify Semantic Card persistence.",
                        aliases=(),
                        keywords=("integration",),
                        search_text=(
                            f"{resource_id}\nIntegration View\n"
                            "A view used to verify Semantic Card persistence."
                        ),
                        embedding_text=(
                            "Integration View\nA view used to verify Semantic Card persistence."
                        ),
                        schema_version=1,
                        source_input_hash=source_hash,
                        generator_profile_hash=profile,
                        generator_version="semantic-card-v1",
                        provider="integration",
                        model="integration-summary-v1",
                        prompt_version="integration-prompt-v1",
                        provenance_refs=(ProvenanceRef(resource_id, 1),),
                    ),
                )
            )
            assert outcome.status is SemanticCardPublishStatus.PUBLISHED
            assert outcome.card is not None and outcome.card.card_version == 1

            projection = await store.claim_projection_changes(
                SemanticCardProjectionClaim(
                    consumer="integration-projector",
                    limit=1,
                    lease_seconds=60,
                )
            )
            assert projection.claim_token is not None
            assert len(projection.items) == 1
            assert projection.items[0].current.card.summary == (
                "A view used to verify Semantic Card persistence."
            )
            await store.complete_projection_changes(
                ResolveSemanticCardProjectionChanges(
                    claim_token=projection.claim_token,
                    handles=(projection.items[0].handle,),
                )
            )
        finally:
            for table in (
                "semantic_card_projection_outbox",
                "semantic_card_heads",
                "semantic_card_versions",
                "semantic_card_generation_jobs",
                "resources",
            ):
                await runtime.execute_write(
                    f"DELETE FROM manju.{table} WHERE resource_id = %(resource_id)s",
                    {"resource_id": str(resource_id)},
                )


async def _exercise_publish_cas_lock() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")
    resource_id = ResourceId(f"it-semantic-card-cas-{uuid4().hex}")
    settings = PostgresqlSettings(
        connection_name="semantic-card-cas-integration",
        dsn=_DSN,
    )

    async with PostgresqlRuntime(settings) as runtime:
        await PostgresqlSchemaManager(runtime).migrate()
        store = PostgresqlSemanticCardStore(runtime)
        profile, activation_revision = await _active_profile(runtime)
        try:
            await runtime.execute_write(
                """
                INSERT INTO manju.resources (
                    resource_id, resource_type, name, description, status, source_version
                )
                VALUES (
                    %(resource_id)s, 'view', 'CAS View',
                    'Semantic Card CAS integration fixture', 'active', 1
                )
                """,
                {"resource_id": str(resource_id)},
            )
            source_hash = semantic_card_source_input_hash(
                resource_id=resource_id,
                resource_type=ResourceType("view"),
                status=ResourceStatus("active"),
                source_version=1,
                name="CAS View",
                description="Semantic Card CAS integration fixture",
                generator_profile_hash=profile,
                owning_topic_resource_id=None,
            )
            await runtime.execute_write(
                """
                INSERT INTO manju.semantic_card_generation_jobs (
                    resource_id,
                    resource_source_version,
                    source_input_hash,
                    generator_profile_hash,
                    activation_revision
                )
                VALUES (
                    %(resource_id)s,
                    1,
                    %(source_input_hash)s,
                    %(generator_profile_hash)s,
                    %(activation_revision)s
                )
                """,
                {
                    "resource_id": str(resource_id),
                    "source_input_hash": source_hash,
                    "generator_profile_hash": profile,
                    "activation_revision": activation_revision,
                },
            )
            generations = await store.claim_generations(
                SemanticCardGenerationClaim(
                    consumer="integration-cas-generator",
                    generator_profile_hash=profile,
                    limit=1,
                    lease_seconds=60,
                )
            )
            assert generations.claim_token is not None
            job = next(item for item in generations.items if item.resource_id == resource_id)
            draft = SemanticCardDraft(
                resource_id=resource_id,
                resource_type=ResourceType("view"),
                status=ResourceStatus("active"),
                source_version=1,
                name="CAS View",
                description="Semantic Card CAS integration fixture",
                summary="A view used to verify the publish lock.",
                aliases=(),
                keywords=(),
                search_text=f"{resource_id}\nCAS View\nA view used to verify the publish lock.",
                embedding_text="CAS View\nA view used to verify the publish lock.",
                schema_version=1,
                source_input_hash=job.source_input_hash,
                generator_profile_hash=profile,
                generator_version="semantic-card-v1",
                provider="integration",
                model="integration-summary-v1",
                prompt_version="integration-prompt-v1",
                provenance_refs=(ProvenanceRef(resource_id, 1),),
            )

            mutation_ready = asyncio.Event()
            allow_mutation_commit = asyncio.Event()

            async def mutate_resource(transaction: PostgresqlTransaction) -> None:
                locked = await transaction.fetch_one(
                    """
                    SELECT resource_id
                    FROM manju.resources
                    WHERE resource_id = %(resource_id)s
                    FOR UPDATE
                    """,
                    {"resource_id": str(resource_id)},
                )
                assert locked is not None
                await transaction.execute(
                    """
                    UPDATE manju.resources
                    SET source_version = 2,
                        updated_at = statement_timestamp()
                    WHERE resource_id = %(resource_id)s
                    """,
                    {"resource_id": str(resource_id)},
                )
                mutation_ready.set()
                await allow_mutation_commit.wait()

            mutation = asyncio.create_task(runtime.run_write(mutate_resource))
            await mutation_ready.wait()
            publish = asyncio.create_task(
                store.publish(
                    PublishSemanticCard(
                        claim_token=generations.claim_token,
                        handle=job.handle,
                        draft=draft,
                    )
                )
            )
            try:
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(asyncio.shield(publish), timeout=0.1)
            finally:
                allow_mutation_commit.set()
                await mutation
            outcome = await publish
            assert outcome.status is SemanticCardPublishStatus.STALE_REJECTED
            assert outcome.card is None
        finally:
            for table in (
                "semantic_card_projection_outbox",
                "semantic_card_heads",
                "semantic_card_versions",
                "semantic_card_generation_jobs",
                "resources",
            ):
                await runtime.execute_write(
                    f"DELETE FROM manju.{table} WHERE resource_id = %(resource_id)s",
                    {"resource_id": str(resource_id)},
                )


async def _exercise_profile_activation_fence() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")
    resource_id = ResourceId(f"it-semantic-card-profile-{uuid4().hex}")
    new_profile = f"sha256:integration-new-{uuid4().hex}"
    settings = PostgresqlSettings(
        connection_name="semantic-card-profile-integration",
        dsn=_DSN,
    )

    async with PostgresqlRuntime(settings) as runtime:
        await PostgresqlSchemaManager(runtime).migrate()
        old_profile, old_revision = await _active_profile(runtime)

        async def exercise(transaction: PostgresqlTransaction) -> None:
            store = PostgresqlSemanticCardStore(
                _TransactionBoundRuntime(transaction)  # type: ignore[arg-type]
            )
            await transaction.execute(
                """
                INSERT INTO manju.resources (
                    resource_id, resource_type, name, description, status, source_version
                )
                VALUES (
                    %(resource_id)s, 'view', 'Fenced View',
                    'Profile fence integration fixture', 'active', 1
                )
                """,
                {"resource_id": str(resource_id)},
            )
            source_hash = semantic_card_source_input_hash(
                resource_id=resource_id,
                resource_type=ResourceType("view"),
                status=ResourceStatus("active"),
                source_version=1,
                name="Fenced View",
                description="Profile fence integration fixture",
                generator_profile_hash=old_profile,
                owning_topic_resource_id=None,
            )
            await transaction.execute(
                """
                INSERT INTO manju.semantic_card_generation_jobs (
                    resource_id,
                    resource_source_version,
                    source_input_hash,
                    generator_profile_hash,
                    activation_revision
                )
                VALUES (
                    %(resource_id)s,
                    1,
                    %(source_input_hash)s,
                    %(generator_profile_hash)s,
                    %(activation_revision)s
                )
                """,
                {
                    "resource_id": str(resource_id),
                    "source_input_hash": source_hash,
                    "generator_profile_hash": old_profile,
                    "activation_revision": old_revision,
                },
            )
            generations = await store.claim_generations(
                SemanticCardGenerationClaim(
                    consumer="integration-old-profile",
                    generator_profile_hash=old_profile,
                    limit=1,
                    lease_seconds=60,
                )
            )
            assert generations.claim_token is not None
            job = next(item for item in generations.items if item.resource_id == resource_id)

            activation = await store.activate_generator_profile(
                ActivateSemanticCardGeneratorProfile(
                    generator_profile_hash=new_profile,
                    expected_activation_revision=old_revision,
                    expected_generator_profile_hash=old_profile,
                )
            )
            assert (
                activation.status
                is SemanticCardGeneratorProfileActivationStatus.ACTIVATED
            )
            assert activation.state.activation_revision == old_revision + 1
            assert activation.cancelled_generation_count >= 1

            outcome = await store.publish(
                PublishSemanticCard(
                    claim_token=generations.claim_token,
                    handle=job.handle,
                    draft=SemanticCardDraft(
                        resource_id=resource_id,
                        resource_type=ResourceType("view"),
                        status=ResourceStatus("active"),
                        source_version=1,
                        name="Fenced View",
                        description="Profile fence integration fixture",
                        summary="This draft must never become authoritative.",
                        aliases=(),
                        keywords=(),
                        search_text=f"{resource_id}\nFenced View",
                        embedding_text="Fenced View",
                        schema_version=1,
                        source_input_hash=source_hash,
                        generator_profile_hash=old_profile,
                        generator_version="semantic-card-v1",
                        provider="integration",
                        model="integration-summary-v1",
                        prompt_version="integration-prompt-v1",
                        provenance_refs=(ProvenanceRef(resource_id, 1),),
                    ),
                )
            )
            assert outcome.status is SemanticCardPublishStatus.STALE_REJECTED
            versions = await transaction.fetch_one(
                """
                SELECT COUNT(*) AS count
                FROM manju.semantic_card_versions
                WHERE resource_id = %(resource_id)s
                """,
                {"resource_id": str(resource_id)},
            )
            assert versions is not None and versions["count"] == 0
            with pytest.raises(SemanticCardGeneratorProfileInactiveError):
                await store.claim_generations(
                    SemanticCardGenerationClaim(
                        consumer="integration-stale-profile",
                        generator_profile_hash=old_profile,
                    )
                )

            # Keep the shared integration database unchanged, including its
            # singleton active-profile fence and any unrelated generation jobs.
            raise _RollbackProfileFence

        try:
            await runtime.run_write(exercise)
        except _RollbackProfileFence:
            pass


async def _active_profile(runtime: PostgresqlRuntime) -> tuple[str, int]:
    records = await runtime.execute_read(
        """
        SELECT generator_profile_hash,
               activation_revision
        FROM manju.semantic_card_generator_profile_state
        WHERE singleton
        """
    )
    assert len(records) == 1
    current = records[0]
    profile = current["generator_profile_hash"]
    revision = current["activation_revision"]
    if not isinstance(profile, str) or not profile:
        pytest.skip("initialize a Semantic Card generator profile before this integration test")
    assert isinstance(revision, int) and not isinstance(revision, bool) and revision > 0
    return profile, revision


class _RollbackProfileFence(RuntimeError):
    pass


class _TransactionBoundRuntime:
    """Let the store reuse one outer transaction that is rolled back by the test."""

    def __init__(self, transaction: PostgresqlTransaction) -> None:
        self._transaction = transaction

    async def run_write(
        self,
        operation: Callable[[PostgresqlTransaction], Awaitable[Any]],
    ) -> Any:
        return await operation(self._transaction)
