from __future__ import annotations

import pytest

from manju_backend.ports import (
    AuthorizedGraphContextRequest,
    ConnectionKey,
    DomainSummaryProjection,
    ProvenanceRef,
    ResourceId,
    ResourceSearchRequest,
    ResourceSearchScopeRequest,
    ResourceStatus,
    ResourceType,
    SearchCardProjection,
)


def test_resource_search_requires_text_or_embedding() -> None:
    with pytest.raises(ValueError, match="text or embedding"):
        ResourceSearchRequest()


def test_embedding_search_requires_its_model_version() -> None:
    with pytest.raises(ValueError, match="embedding_model"):
        ResourceSearchRequest(embedding=(0.1, 0.2))


def test_domain_category_is_not_a_concrete_resource_type() -> None:
    with pytest.raises(ValueError, match="unknown concrete resource_type"):
        ResourceSearchRequest(
            text="pump",
            resource_types=frozenset({ResourceType("domain")}),
        )


def test_graph_scope_and_explicit_candidate_ids_are_alternative_constraints() -> None:
    with pytest.raises(ValueError, match="cannot be combined"):
        ResourceSearchRequest(
            text="pump",
            scope=ResourceSearchScopeRequest(
                ResourceId("project-1"),
                ResourceType("project"),
            ),
            candidate_resource_ids=frozenset({ResourceId("entity-1")}),
        )


def test_entity_search_card_requires_owning_topic() -> None:
    with pytest.raises(ValueError, match="owning_topic_resource_id"):
        SearchCardProjection(
            resource_id=ResourceId("entity-1"),
            resource_type=ResourceType("entity"),
            status=ResourceStatus("active"),
            source_version=1,
            search_text="Pump 1",
            content_hash="sha256:card",
            generator_version="mechanical-v1",
            projection_generation=1,
        )


def test_definition_cannot_be_written_as_domain_summary() -> None:
    with pytest.raises(ValueError, match="Domain resource_type"):
        DomainSummaryProjection(
            resource_id=ResourceId("view-1"),
            resource_type=ResourceType("view"),
            source_version=1,
            summary="A presentation definition",
            content_hash="sha256:summary",
            model_version="model-v1",
            projection_generation=1,
            provenance_refs=(ProvenanceRef(resource_id=ResourceId("view-1"), source_version=1),),
        )


def test_graph_context_request_rejects_unauthorized_endpoint() -> None:
    with pytest.raises(ValueError, match="endpoint must already be authorized"):
        AuthorizedGraphContextRequest(
            authorized_domain_resource_ids=frozenset({ResourceId("project-1")}),
            connection_keys=(
                ConnectionKey(
                    source_resource_id=ResourceId("project-1"),
                    connection_type_resource_id=ResourceId("contains-type"),
                    target_resource_id=ResourceId("entity-1"),
                ),
            ),
        )
