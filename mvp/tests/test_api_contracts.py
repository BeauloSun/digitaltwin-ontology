from __future__ import annotations

import pytest
from pydantic import ValidationError

from manju_backend.api.contracts import (
    CreateConnectionRequest,
    CreateConnectionTypeRequest,
    CreateEntityRequest,
    CreateTopicRequest,
    CreateTopicTemplateRequest,
    DefinitionSpecResponse,
    RemoveConnectionRequest,
    ReplaceConnectionRequest,
    SetViewBindingRequest,
    UpdateEntityPropertiesRequest,
)
from manju_backend.api.errors import APPLICATION_ERROR_HTTP
from manju_backend.application import (
    ApplicationError,
    ApplicationValidationError,
    ConnectionTypeNameConflictError,
    InvalidPropertiesError,
    InvalidReferenceError,
    ResourceAlreadyExistsError,
    ResourceNotFoundError,
    VersionConflictError,
    ViewBindingVersionConflictError,
)
from manju_backend.ports import (
    ConnectionDirectionality,
    ConnectionTypeSpec,
    ResourceType,
)


def test_http_contracts_reject_unknown_fields_and_non_active_status() -> None:
    topic = {
        "resource_id": "topic-1",
        "name": "Employees",
        "description": "",
        "status": "active",
        "template_ref": {"resource_id": "template-1", "version": 1},
    }

    with pytest.raises(ValidationError, match="storage_role"):
        CreateTopicRequest.model_validate({**topic, "storage_role": "secret-database-role"})
    with pytest.raises(ValidationError, match="status"):
        CreateTopicRequest.model_validate({**topic, "status": "draft"})


@pytest.mark.parametrize("version", [True, 1.0, "1", -1])
def test_optimistic_versions_are_strict_non_negative_integers(version: object) -> None:
    with pytest.raises(ValidationError, match="expected_source_version"):
        UpdateEntityPropertiesRequest.model_validate(
            {"expected_source_version": version, "set_values": {"age": 37}}
        )


def test_exact_definition_and_binding_versions_reject_booleans() -> None:
    with pytest.raises(ValidationError, match="version"):
        SetViewBindingRequest.model_validate(
            {
                "target_kind": "domain",
                "view_ref": {"resource_id": "view-1", "version": True},
            }
        )
    with pytest.raises(ValidationError, match="expected_binding_version"):
        SetViewBindingRequest.model_validate(
            {
                "target_kind": "domain",
                "view_ref": {"resource_id": "view-1", "version": 1},
                "expected_binding_version": True,
            }
        )


def test_entity_properties_are_a_json_scalar_map_at_the_http_boundary() -> None:
    request = CreateEntityRequest.model_validate(
        {
            "resource_id": "entity-1",
            "topic_resource_id": "topic-1",
            "name": "Ada",
            "property_values": {"name": "Ada", "age": 36, "active": True},
        }
    )

    application_input = request.to_application()

    assert dict(application_input.property_values) == {
        "name": "Ada",
        "age": 36,
        "active": True,
    }
    with pytest.raises(ValidationError, match="property_values"):
        CreateEntityRequest.model_validate(
            {
                "resource_id": "entity-1",
                "topic_resource_id": "topic-1",
                "name": "Ada",
                "property_values": [{"key": "name", "value": "Ada"}],
            }
        )


def test_topic_template_rejects_duplicate_property_keys() -> None:
    with pytest.raises(ValidationError, match="duplicate keys"):
        CreateTopicTemplateRequest.model_validate(
            {
                "resource_id": "template-1",
                "name": "Employees",
                "properties": [
                    {"key": "name", "label": "Name", "kind": "text"},
                    {"key": "name", "label": "Other name", "kind": "text"},
                ],
            }
        )


def test_connection_contract_is_structural_and_domain_scoped() -> None:
    request = CreateConnectionRequest.model_validate(
        {
            "source_resource_id": "entity-1",
            "connection_type_resource_id": "connection-type-member",
            "target_resource_id": "project-1",
        }
    )
    assert request.to_application().source_resource_id == "entity-1"

    connection_type = CreateConnectionTypeRequest.model_validate(
        {
            "resource_id": "connection-type-member",
            "name": "Member of",
            "structure_key": "directed_entity_to_project",
        }
    )
    assert connection_type.to_application().spec().allowed_target_types == frozenset({"project"})

    with pytest.raises(ValidationError, match="project_resource_id"):
        CreateConnectionRequest.model_validate(
            {
                "source_resource_id": "entity-1",
                "connection_type_resource_id": "connection-type-member",
                "target_resource_id": "project-1",
                "project_resource_id": "project-1",
            }
        )
    with pytest.raises(ValidationError, match="structure_key"):
        CreateConnectionTypeRequest.model_validate(
            {
                "resource_id": "connection-type-member",
                "name": "Member of",
                "structure_key": "directed_view_to_project",
            }
        )
    with pytest.raises(ValidationError, match="directionality"):
        CreateConnectionTypeRequest.model_validate(
            {
                "resource_id": "connection-type-legacy-shape",
                "name": "Legacy shape",
                "structure_key": "directed_entity_to_project",
                "directionality": "directed",
                "allowed_source_types": ["entity"],
                "allowed_target_types": ["project"],
            }
        )

    removal = RemoveConnectionRequest.model_validate(
        {
            "source_resource_id": "entity-1",
            "connection_type_resource_id": "connection-type-member",
            "target_resource_id": "project-1",
        }
    )
    replacement = ReplaceConnectionRequest.model_validate(
        {
            "current": removal.model_dump(),
            "replacement": {
                "source_resource_id": "entity-2",
                "connection_type_resource_id": "connection-type-member",
                "target_resource_id": "project-1",
            },
        }
    ).to_application()
    assert replacement.current.source_resource_id == "entity-1"
    assert replacement.replacement.source_resource_id == "entity-2"


@pytest.mark.parametrize(
    "resource_id",
    ["project/one", ".", "two words", "line\nbreak", "x" * 129],
)
def test_resource_ids_must_round_trip_through_one_url_segment(resource_id: str) -> None:
    with pytest.raises(ValidationError, match="URL-safe ASCII"):
        CreateTopicRequest.model_validate(
            {
                "resource_id": resource_id,
                "name": "Employees",
                "template_ref": {"resource_id": "template-1", "version": 1},
            }
        )


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"set_values": {"age": 37}, "unset_property_keys": ["age"]},
    ],
)
def test_property_update_requires_one_unambiguous_change(
    changes: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        UpdateEntityPropertiesRequest.model_validate({"expected_source_version": 1, **changes})


def test_application_error_http_mapping_covers_the_public_safe_vocabulary() -> None:
    expected = {
        ApplicationError: 400,
        ApplicationValidationError: 422,
        InvalidPropertiesError: 422,
        InvalidReferenceError: 422,
        ResourceAlreadyExistsError: 409,
        ConnectionTypeNameConflictError: 409,
        ResourceNotFoundError: 404,
        VersionConflictError: 409,
        ViewBindingVersionConflictError: 409,
    }

    assert APPLICATION_ERROR_HTTP == expected


def test_definition_spec_exposes_recognized_structure_key_but_preserves_legacy_spec() -> None:
    recognized = DefinitionSpecResponse.from_port(
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        )
    )
    assert recognized.structure_key == "directed_entity_to_project"

    legacy = DefinitionSpecResponse.from_port(
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity"), ResourceType("topic")}),
            frozenset({ResourceType("project")}),
        )
    )
    assert legacy.structure_key is None
    assert legacy.allowed_source_types == ("entity", "topic")
