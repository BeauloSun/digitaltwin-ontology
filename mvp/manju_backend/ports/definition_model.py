"""Authoritative contracts for addressable, versioned Definitions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol

from .resource_registry import ResourceSnapshot
from .types import (
    DEFINITION_RESOURCE_TYPES,
    DOMAIN_RESOURCE_TYPES,
    ResourceId,
    ResourceStatus,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)


class StorageKind(StrEnum):
    SQL = "sql"


class PropertyKind(StrEnum):
    TEXT = "text"
    INTEGER = "integer"
    DECIMAL = "decimal"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"


@dataclass(frozen=True, slots=True)
class PropertyDefinition:
    key: str
    label: str
    kind: PropertyKind
    required: bool = False

    def __post_init__(self) -> None:
        require_non_empty_string(self.key, "key")
        require_non_empty_string(self.label, "label")
        if not isinstance(self.kind, PropertyKind):
            raise ValueError("kind must be a PropertyKind")
        if not isinstance(self.required, bool):
            raise ValueError("required must be a boolean")


@dataclass(frozen=True, slots=True)
class TopicTemplateSpec:
    """A closed Property schema for the MVP SQL storage kind."""

    storage_kind: StorageKind
    properties: tuple[PropertyDefinition, ...]

    def __post_init__(self) -> None:
        if self.storage_kind is not StorageKind.SQL:
            raise ValueError("the MVP currently supports only SQL Topic templates")
        if not isinstance(self.properties, tuple):
            raise ValueError("properties must be a tuple")
        if any(not isinstance(item, PropertyDefinition) for item in self.properties):
            raise ValueError("properties must contain only PropertyDefinition values")
        keys = [item.key for item in self.properties]
        if len(set(keys)) != len(keys):
            raise ValueError("properties must not contain duplicate keys")


class ConnectionDirectionality(StrEnum):
    DIRECTED = "directed"
    SYMMETRIC = "symmetric"


class ConnectionTypeStructure(StrEnum):
    """Closed endpoint signatures available when customers create ConnectionTypes."""

    DIRECTED_PROJECT_TO_PROJECT = "directed_project_to_project"
    DIRECTED_PROJECT_TO_TOPIC = "directed_project_to_topic"
    DIRECTED_PROJECT_TO_ENTITY = "directed_project_to_entity"
    DIRECTED_TOPIC_TO_PROJECT = "directed_topic_to_project"
    DIRECTED_TOPIC_TO_TOPIC = "directed_topic_to_topic"
    DIRECTED_TOPIC_TO_ENTITY = "directed_topic_to_entity"
    DIRECTED_ENTITY_TO_PROJECT = "directed_entity_to_project"
    DIRECTED_ENTITY_TO_TOPIC = "directed_entity_to_topic"
    DIRECTED_ENTITY_TO_ENTITY = "directed_entity_to_entity"
    SYMMETRIC_PROJECT_AND_PROJECT = "symmetric_project_and_project"
    SYMMETRIC_PROJECT_AND_TOPIC = "symmetric_project_and_topic"
    SYMMETRIC_PROJECT_AND_ENTITY = "symmetric_project_and_entity"
    SYMMETRIC_TOPIC_AND_TOPIC = "symmetric_topic_and_topic"
    SYMMETRIC_TOPIC_AND_ENTITY = "symmetric_topic_and_entity"
    SYMMETRIC_ENTITY_AND_ENTITY = "symmetric_entity_and_entity"


@dataclass(frozen=True, slots=True)
class ConnectionTypeSpec:
    directionality: ConnectionDirectionality
    allowed_source_types: frozenset[ResourceType]
    allowed_target_types: frozenset[ResourceType]

    def __post_init__(self) -> None:
        if not isinstance(self.directionality, ConnectionDirectionality):
            raise ValueError("directionality must be a ConnectionDirectionality")
        _validate_domain_type_scope(self.allowed_source_types, "allowed_source_types")
        _validate_domain_type_scope(self.allowed_target_types, "allowed_target_types")


_CONNECTION_TYPE_STRUCTURE_SIGNATURES: Final[
    dict[ConnectionTypeStructure, tuple[ConnectionDirectionality, ResourceType, ResourceType]]
] = {
    ConnectionTypeStructure.DIRECTED_PROJECT_TO_PROJECT: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("project"),
        ResourceType("project"),
    ),
    ConnectionTypeStructure.DIRECTED_PROJECT_TO_TOPIC: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("project"),
        ResourceType("topic"),
    ),
    ConnectionTypeStructure.DIRECTED_PROJECT_TO_ENTITY: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("project"),
        ResourceType("entity"),
    ),
    ConnectionTypeStructure.DIRECTED_TOPIC_TO_PROJECT: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("topic"),
        ResourceType("project"),
    ),
    ConnectionTypeStructure.DIRECTED_TOPIC_TO_TOPIC: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("topic"),
        ResourceType("topic"),
    ),
    ConnectionTypeStructure.DIRECTED_TOPIC_TO_ENTITY: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("topic"),
        ResourceType("entity"),
    ),
    ConnectionTypeStructure.DIRECTED_ENTITY_TO_PROJECT: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("entity"),
        ResourceType("project"),
    ),
    ConnectionTypeStructure.DIRECTED_ENTITY_TO_TOPIC: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("entity"),
        ResourceType("topic"),
    ),
    ConnectionTypeStructure.DIRECTED_ENTITY_TO_ENTITY: (
        ConnectionDirectionality.DIRECTED,
        ResourceType("entity"),
        ResourceType("entity"),
    ),
    ConnectionTypeStructure.SYMMETRIC_PROJECT_AND_PROJECT: (
        ConnectionDirectionality.SYMMETRIC,
        ResourceType("project"),
        ResourceType("project"),
    ),
    ConnectionTypeStructure.SYMMETRIC_PROJECT_AND_TOPIC: (
        ConnectionDirectionality.SYMMETRIC,
        ResourceType("project"),
        ResourceType("topic"),
    ),
    ConnectionTypeStructure.SYMMETRIC_PROJECT_AND_ENTITY: (
        ConnectionDirectionality.SYMMETRIC,
        ResourceType("project"),
        ResourceType("entity"),
    ),
    ConnectionTypeStructure.SYMMETRIC_TOPIC_AND_TOPIC: (
        ConnectionDirectionality.SYMMETRIC,
        ResourceType("topic"),
        ResourceType("topic"),
    ),
    ConnectionTypeStructure.SYMMETRIC_TOPIC_AND_ENTITY: (
        ConnectionDirectionality.SYMMETRIC,
        ResourceType("topic"),
        ResourceType("entity"),
    ),
    ConnectionTypeStructure.SYMMETRIC_ENTITY_AND_ENTITY: (
        ConnectionDirectionality.SYMMETRIC,
        ResourceType("entity"),
        ResourceType("entity"),
    ),
}


def connection_type_spec_for_structure(
    structure: ConnectionTypeStructure,
) -> ConnectionTypeSpec:
    """Resolve a controlled structure key to the persisted v2-compatible spec."""

    if not isinstance(structure, ConnectionTypeStructure):
        raise ValueError("structure must be a ConnectionTypeStructure")
    directionality, source_type, target_type = _CONNECTION_TYPE_STRUCTURE_SIGNATURES[structure]
    return ConnectionTypeSpec(
        directionality=directionality,
        allowed_source_types=frozenset({source_type}),
        allowed_target_types=frozenset({target_type}),
    )


def connection_type_structure_for_spec(
    spec: ConnectionTypeSpec,
) -> ConnectionTypeStructure | None:
    """Recognize a persisted spec without treating legacy multi-type specs as selectable."""

    if not isinstance(spec, ConnectionTypeSpec):
        raise ValueError("spec must be a ConnectionTypeSpec")
    if len(spec.allowed_source_types) != 1 or len(spec.allowed_target_types) != 1:
        return None
    source_type = next(iter(spec.allowed_source_types))
    target_type = next(iter(spec.allowed_target_types))
    for structure, signature in _CONNECTION_TYPE_STRUCTURE_SIGNATURES.items():
        directionality, expected_source, expected_target = signature
        if spec.directionality is not directionality:
            continue
        if spec.directionality is ConnectionDirectionality.DIRECTED:
            if (source_type, target_type) == (expected_source, expected_target):
                return structure
        elif {source_type, target_type} == {expected_source, expected_target}:
            return structure
    return None


class ViewSurface(StrEnum):
    DETAIL = "detail"
    LIST = "list"


class ViewLayout(StrEnum):
    AUTO = "auto"
    FORM = "form"
    TABLE = "table"
    CARDS = "cards"


@dataclass(frozen=True, slots=True)
class ViewField:
    property_key: str
    label: str | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.property_key, "property_key")
        if self.label is not None:
            require_non_empty_string(self.label, "label")


@dataclass(frozen=True, slots=True)
class ViewSpec:
    surface: ViewSurface
    layout: ViewLayout
    fields: tuple[ViewField, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.surface, ViewSurface):
            raise ValueError("surface must be a ViewSurface")
        if not isinstance(self.layout, ViewLayout):
            raise ValueError("layout must be a ViewLayout")
        if not isinstance(self.fields, tuple):
            raise ValueError("fields must be a tuple")
        if any(not isinstance(field, ViewField) for field in self.fields):
            raise ValueError("fields must contain only ViewField values")
        keys = [field.property_key for field in self.fields]
        if len(set(keys)) != len(keys):
            raise ValueError("fields must not contain duplicate property keys")


type DefinitionSpec = TopicTemplateSpec | ConnectionTypeSpec | ViewSpec


@dataclass(frozen=True, slots=True)
class DefinitionRef:
    resource_id: ResourceId
    version: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_positive_int(self.version, "version")


@dataclass(frozen=True, slots=True)
class DefinitionSnapshot:
    resource: ResourceSnapshot
    current_ref: DefinitionRef

    def __post_init__(self) -> None:
        if self.resource.resource_type not in DEFINITION_RESOURCE_TYPES:
            raise ValueError("resource must be a Definition")
        if self.current_ref.resource_id != self.resource.resource_id:
            raise ValueError("current_ref must address resource")


@dataclass(frozen=True, slots=True)
class DefinitionVersionSnapshot:
    ref: DefinitionRef
    resource_type: ResourceType
    spec: DefinitionSpec

    def __post_init__(self) -> None:
        expected_type = _resource_type_for_spec(self.spec)
        if self.resource_type != expected_type:
            raise ValueError("resource_type does not match spec")


@dataclass(frozen=True, slots=True)
class CreateTopicTemplate:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    spec: TopicTemplateSpec

    def __post_init__(self) -> None:
        _validate_create_definition(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.spec, TopicTemplateSpec):
            raise ValueError("spec must be a TopicTemplateSpec")


@dataclass(frozen=True, slots=True)
class CreateConnectionType:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    spec: ConnectionTypeSpec

    def __post_init__(self) -> None:
        _validate_create_definition(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.spec, ConnectionTypeSpec):
            raise ValueError("spec must be a ConnectionTypeSpec")


@dataclass(frozen=True, slots=True)
class CreateView:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    spec: ViewSpec

    def __post_init__(self) -> None:
        _validate_create_definition(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.spec, ViewSpec):
            raise ValueError("spec must be a ViewSpec")


@dataclass(frozen=True, slots=True)
class ReviseDefinition:
    resource_id: ResourceId
    expected_source_version: int
    spec: DefinitionSpec

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_negative_int(self.expected_source_version, "expected_source_version")
        _resource_type_for_spec(self.spec)


class DefinitionWriteStatus(StrEnum):
    CREATED = "created"
    REVISED = "revised"
    ALREADY_EXISTS = "already_exists"
    NOT_FOUND = "not_found"
    VERSION_CONFLICT = "version_conflict"
    TYPE_MISMATCH = "type_mismatch"
    NAME_CONFLICT = "name_conflict"


@dataclass(frozen=True, slots=True)
class DefinitionWriteOutcome:
    resource_id: ResourceId
    status: DefinitionWriteStatus
    snapshot: DefinitionSnapshot | None = None
    existing_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if not isinstance(self.status, DefinitionWriteStatus):
            raise ValueError("status must be a DefinitionWriteStatus")
        if self.snapshot is not None and self.snapshot.resource.resource_id != self.resource_id:
            raise ValueError("snapshot must address resource_id")
        if self.status is DefinitionWriteStatus.NAME_CONFLICT:
            if self.existing_resource_id is None:
                raise ValueError("NAME_CONFLICT requires existing_resource_id")
            require_non_empty_string(self.existing_resource_id, "existing_resource_id")
        elif self.existing_resource_id is not None:
            raise ValueError("existing_resource_id is valid only for NAME_CONFLICT")


class DefinitionCatalog(Protocol):
    async def get_definitions(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[DefinitionSnapshot, ...]: ...

    async def get_definition_versions(
        self,
        refs: tuple[DefinitionRef, ...],
    ) -> tuple[DefinitionVersionSnapshot, ...]: ...


class DefinitionCommands(Protocol):
    async def create_topic_template(
        self, command: CreateTopicTemplate
    ) -> DefinitionWriteOutcome: ...

    async def create_connection_type(
        self, command: CreateConnectionType
    ) -> DefinitionWriteOutcome: ...

    async def create_view(self, command: CreateView) -> DefinitionWriteOutcome: ...

    async def revise_definition(self, command: ReviseDefinition) -> DefinitionWriteOutcome: ...


def validate_definition_refs(refs: tuple[DefinitionRef, ...]) -> None:
    if not isinstance(refs, tuple) or not refs:
        raise ValueError("refs must be a non-empty tuple")
    if len(refs) > 500:
        raise ValueError("refs must not contain more than 500 values")
    if any(not isinstance(ref, DefinitionRef) for ref in refs):
        raise ValueError("refs must contain only DefinitionRef values")
    if len(set(refs)) != len(refs):
        raise ValueError("refs must not contain duplicates")


def _validate_domain_type_scope(values: frozenset[ResourceType], field_name: str) -> None:
    if not isinstance(values, frozenset) or not values:
        raise ValueError(f"{field_name} must be a non-empty frozenset")
    if any(value not in DOMAIN_RESOURCE_TYPES for value in values):
        raise ValueError(f"{field_name} may contain only Domain resource types")


def _resource_type_for_spec(spec: DefinitionSpec) -> ResourceType:
    if isinstance(spec, TopicTemplateSpec):
        return ResourceType("topic_template")
    if isinstance(spec, ConnectionTypeSpec):
        return ResourceType("connection_type")
    if isinstance(spec, ViewSpec):
        return ResourceType("view")
    raise ValueError("spec must be a supported Definition spec")


def _validate_create_definition(
    resource_id: ResourceId,
    name: str,
    description: str,
    status: ResourceStatus,
) -> None:
    require_non_empty_string(resource_id, "resource_id")
    require_non_empty_string(name, "name")
    if not isinstance(description, str):
        raise ValueError("description must be a string")
    require_non_empty_string(status, "status")
