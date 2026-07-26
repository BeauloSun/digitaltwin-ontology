from __future__ import annotations

import pytest

from manju_backend.ports import (
    ConnectionDirectionality,
    ConnectionTypeSpec,
    ConnectionTypeStructure,
    CreateProject,
    CreateTopicTemplate,
    DefinitionRef,
    EntityPropertyRead,
    PropertyDefinition,
    PropertyKind,
    ResourceChangeClaim,
    ResourceId,
    ResourceRegistry,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    StorageKind,
    TopicTemplateSpec,
    UpdateEntityProperties,
    connection_type_spec_for_structure,
    connection_type_structure_for_spec,
)


def test_resource_registry_has_no_generic_create_command() -> None:
    assert not hasattr(ResourceRegistry, "create_resource")


def test_resource_snapshot_requires_a_concrete_resource_type() -> None:
    with pytest.raises(ValueError, match="unknown concrete resource_type"):
        ResourceSnapshot(
            resource_id=ResourceId("resource-1"),
            resource_type=ResourceType("domain"),
            name="Not concrete",
            description="",
            status=ResourceStatus("active"),
            source_version=1,
        )


def test_topic_template_is_a_closed_unique_property_schema() -> None:
    duplicate = PropertyDefinition("name", "Name", PropertyKind.TEXT, required=True)
    with pytest.raises(ValueError, match="duplicate keys"):
        TopicTemplateSpec(StorageKind.SQL, (duplicate, duplicate))


def test_connection_type_endpoints_must_be_domain_types() -> None:
    with pytest.raises(ValueError, match="Domain resource types"):
        ConnectionTypeSpec(
            directionality=ConnectionDirectionality.DIRECTED,
            allowed_source_types=frozenset({ResourceType("entity")}),
            allowed_target_types=frozenset({ResourceType("view")}),
        )


def test_connection_type_structures_are_closed_single_endpoint_signatures() -> None:
    assert len(ConnectionTypeStructure) == 15
    for structure in ConnectionTypeStructure:
        spec = connection_type_spec_for_structure(structure)
        assert len(spec.allowed_source_types) == 1
        assert len(spec.allowed_target_types) == 1
        assert connection_type_structure_for_spec(spec) is structure

    reverse_symmetric = ConnectionTypeSpec(
        ConnectionDirectionality.SYMMETRIC,
        frozenset({ResourceType("topic")}),
        frozenset({ResourceType("project")}),
    )
    assert (
        connection_type_structure_for_spec(reverse_symmetric)
        is ConnectionTypeStructure.SYMMETRIC_PROJECT_AND_TOPIC
    )
    legacy = ConnectionTypeSpec(
        ConnectionDirectionality.DIRECTED,
        frozenset({ResourceType("project"), ResourceType("topic")}),
        frozenset({ResourceType("entity")}),
    )
    assert connection_type_structure_for_spec(legacy) is None


def test_create_definition_rejects_runtime_spec_type_mismatch() -> None:
    wrong_spec = ConnectionTypeSpec(
        directionality=ConnectionDirectionality.DIRECTED,
        allowed_source_types=frozenset({ResourceType("entity")}),
        allowed_target_types=frozenset({ResourceType("project")}),
    )
    with pytest.raises(ValueError, match="TopicTemplateSpec"):
        CreateTopicTemplate(
            resource_id=ResourceId("template-1"),
            name="Employees",
            description="",
            status=ResourceStatus("active"),
            spec=wrong_spec,  # type: ignore[arg-type]
        )


def test_project_cannot_be_its_own_parent() -> None:
    with pytest.raises(ValueError, match="own parent"):
        CreateProject(
            resource_id=ResourceId("project-1"),
            name="Project",
            description="",
            status=ResourceStatus("active"),
            parent_project_resource_id=ResourceId("project-1"),
        )


def test_property_update_requires_an_actual_change() -> None:
    with pytest.raises(ValueError, match="at least one Property change"):
        UpdateEntityProperties(
            entity_resource_id=ResourceId("entity-1"),
            expected_source_version=3,
        )


def test_structured_batch_reads_are_bounded() -> None:
    with pytest.raises(ValueError, match="more than 500"):
        EntityPropertyRead(
            resource_ids=tuple(ResourceId(f"entity-{index}") for index in range(501))
        )


def test_change_claim_is_bounded() -> None:
    with pytest.raises(ValueError, match="must not exceed 500"):
        ResourceChangeClaim(consumer="neo4j-projector", limit=501)


def test_definition_ref_requires_an_exact_positive_version() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        DefinitionRef(resource_id=ResourceId("template-1"), version=0)
