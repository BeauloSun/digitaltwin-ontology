from __future__ import annotations

from dataclasses import replace

import pytest

from manju_backend.ports.semantic_card import (
    ActivateSemanticCardGeneratorProfile,
    SemanticCardDraft,
    SemanticCardGeneratorProfileState,
    semantic_card_payload,
    semantic_card_source_input_hash,
)
from manju_backend.ports.types import (
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
)


def test_semantic_card_hashes_have_distinct_audit_boundaries() -> None:
    draft = _draft()

    same_embedding = replace(
        draft,
        description="A revised authoritative description",
    )
    changed_embedding = replace(
        draft,
        embedding_text="Pump\nA different embedding summary",
    )

    assert draft.card_content_hash.startswith("sha256:")
    assert draft.embedding_content_hash.startswith("sha256:")
    assert same_embedding.card_content_hash != draft.card_content_hash
    assert same_embedding.embedding_content_hash == draft.embedding_content_hash
    assert changed_embedding.embedding_content_hash != draft.embedding_content_hash
    assert semantic_card_payload(draft)["summary"] == "A primary cooling pump."


def test_source_input_hash_covers_generator_profile_and_current_authority() -> None:
    values = {
        "resource_id": ResourceId("view-1"),
        "resource_type": ResourceType("view"),
        "status": ResourceStatus("active"),
        "source_version": 4,
        "name": "Pump view",
        "description": "A compact pump view",
        "owning_topic_resource_id": None,
    }
    first = semantic_card_source_input_hash(
        **values,
        generator_profile_hash="sha256:profile-1",
    )
    changed_profile = semantic_card_source_input_hash(
        **values,
        generator_profile_hash="sha256:profile-2",
    )
    changed_version = semantic_card_source_input_hash(
        **{**values, "source_version": 5},
        generator_profile_hash="sha256:profile-1",
    )

    assert first != changed_profile
    assert first != changed_version


def test_semantic_cards_support_definition_resources_and_validate_entity_routing() -> None:
    assert _draft().resource_type == "view"

    with pytest.raises(ValueError, match="requires owning_topic_resource_id"):
        replace(
            _draft(),
            resource_id=ResourceId("entity-1"),
            resource_type=ResourceType("entity"),
        )


def test_generator_profile_cas_requires_a_consistent_expected_state() -> None:
    uninitialized = SemanticCardGeneratorProfileState(None, 0)
    active = SemanticCardGeneratorProfileState("sha256:active", 3)
    command = ActivateSemanticCardGeneratorProfile(
        generator_profile_hash="sha256:next",
        expected_activation_revision=active.activation_revision,
        expected_generator_profile_hash=active.generator_profile_hash,
    )

    assert uninitialized.activation_revision == 0
    assert command.expected_generator_profile_hash == "sha256:active"
    with pytest.raises(ValueError, match="absent at revision zero"):
        ActivateSemanticCardGeneratorProfile(
            generator_profile_hash="sha256:next",
            expected_activation_revision=0,
            expected_generator_profile_hash="sha256:impossible",
        )
    with pytest.raises(ValueError, match="must not carry"):
        SemanticCardGeneratorProfileState("sha256:impossible", 0)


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
        source_input_hash="sha256:source",
        generator_profile_hash="sha256:profile",
        generator_version="semantic-card-v1",
        provider="openai-compatible",
        model="summary-v1",
        prompt_version="prompt-v1",
        provenance_refs=(ProvenanceRef(ResourceId("view-1"), 4),),
    )
