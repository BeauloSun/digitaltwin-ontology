"""Versioned HTTP contracts for the MVP modeling API.

The request models are deliberately separate from the backend Port dataclasses.
This keeps JSON concerns at the inbound boundary and makes every conversion into
an Application Service input explicit.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)

from manju_backend.application import (
    ConnectionPage,
    ConnectionTypeCatalogItem,
    ConnectionTypeCatalogPage,
    CreateConnectionInput,
    CreateConnectionResult,
    CreateConnectionTypeInput,
    CreateEntityInput,
    CreateProjectInput,
    CreateTopicInput,
    CreateTopicTemplateInput,
    CreateViewInput,
    DefinitionDetail,
    DomainGraphNode,
    DomainGraphResult,
    EntityDetail,
    RemoveConnectionInput,
    RemoveConnectionResult,
    ReplaceConnectionInput,
    ReplaceConnectionResult,
    ResourceFinderHit,
    ResourceFinderResult,
    SetViewBindingInput,
    TopicDetail,
    TopicEntityListItem,
    TopicEntityListPage,
    TopicTemplatePropertyInput,
    UpdateEntityPropertiesInput,
    validate_resource_id,
)
from manju_backend.application import (
    ViewFieldInput as ApplicationViewFieldInput,
)
from manju_backend.ports import (
    ConnectionKey,
    ConnectionTypeSpec,
    ConnectionTypeStructure,
    DefinitionRef,
    DefinitionSnapshot,
    DefinitionVersionSnapshot,
    DomainSnapshot,
    EntitySnapshot,
    ProjectSnapshot,
    PropertyKind,
    ResourceId,
    ResourcePage,
    ResourceSnapshot,
    ResourceStatus,
    TopicSnapshot,
    TopicTemplateSpec,
    ViewBindingSnapshot,
    ViewBindingTargetKind,
    ViewLayout,
    ViewSpec,
    ViewSurface,
    connection_type_spec_for_structure,
    connection_type_structure_for_spec,
)


def _non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    if value != value.strip():
        raise ValueError("must not contain leading or trailing whitespace")
    return value


NonBlankString = Annotated[StrictStr, AfterValidator(_non_blank)]
ResourceIdString = Annotated[StrictStr, AfterValidator(validate_resource_id)]
ActiveStatus = Literal["active"]
DomainResourceType = Literal["entity", "project", "topic"]
JsonPropertyScalar = StrictStr | StrictBool | StrictInt | StrictFloat | None


class ApiModel(BaseModel):
    """Base contract that rejects misspelled or future, unreviewed fields."""

    model_config = ConfigDict(extra="forbid")


class DefinitionRefInput(ApiModel):
    resource_id: ResourceIdString
    version: StrictInt = Field(ge=1)

    def to_value(self) -> DefinitionRef:
        return DefinitionRef(ResourceId(self.resource_id), self.version)


class PropertyDefinitionInput(ApiModel):
    key: NonBlankString
    label: NonBlankString
    kind: PropertyKind
    required: StrictBool = False

    def to_application(self) -> TopicTemplatePropertyInput:
        return TopicTemplatePropertyInput(self.key, self.label, self.kind, self.required)


class CreateTopicTemplateRequest(ApiModel):
    resource_id: ResourceIdString
    name: NonBlankString
    description: StrictStr = ""
    status: ActiveStatus = "active"
    storage_kind: Literal["sql"] = "sql"
    properties: tuple[PropertyDefinitionInput, ...]

    @field_validator("properties")
    @classmethod
    def properties_have_unique_keys(
        cls, values: tuple[PropertyDefinitionInput, ...]
    ) -> tuple[PropertyDefinitionInput, ...]:
        keys = [value.key for value in values]
        if len(keys) != len(set(keys)):
            raise ValueError("properties must not contain duplicate keys")
        return values

    def to_application(self) -> CreateTopicTemplateInput:
        return CreateTopicTemplateInput(
            resource_id=ResourceId(self.resource_id),
            name=self.name,
            description=self.description,
            status=ResourceStatus(self.status),
            properties=tuple(item.to_application() for item in self.properties),
        )


class CreateConnectionTypeRequest(ApiModel):
    resource_id: ResourceIdString
    name: NonBlankString
    description: StrictStr = ""
    status: ActiveStatus = "active"
    structure_key: ConnectionTypeStructure

    def to_application(self) -> CreateConnectionTypeInput:
        return CreateConnectionTypeInput(
            resource_id=ResourceId(self.resource_id),
            name=self.name,
            description=self.description,
            status=ResourceStatus(self.status),
            structure_key=self.structure_key,
        )


class CreateConnectionRequest(ApiModel):
    source_resource_id: ResourceIdString
    connection_type_resource_id: ResourceIdString
    target_resource_id: ResourceIdString

    def to_application(self) -> CreateConnectionInput:
        return CreateConnectionInput(
            source_resource_id=ResourceId(self.source_resource_id),
            connection_type_resource_id=ResourceId(self.connection_type_resource_id),
            target_resource_id=ResourceId(self.target_resource_id),
        )


class CreateConnectionResponse(ApiModel):
    source_resource_id: str
    connection_type_resource_id: str
    target_resource_id: str
    status: Literal["created", "already_exists"]

    @classmethod
    def from_application(cls, value: CreateConnectionResult) -> CreateConnectionResponse:
        return cls(
            source_resource_id=str(value.key.source_resource_id),
            connection_type_resource_id=str(value.key.connection_type_resource_id),
            target_resource_id=str(value.key.target_resource_id),
            status=value.status,
        )


class RemoveConnectionRequest(ApiModel):
    """Exact structural key returned by Graph; it is not reoriented on removal."""

    source_resource_id: ResourceIdString
    connection_type_resource_id: ResourceIdString
    target_resource_id: ResourceIdString

    def to_application(self) -> RemoveConnectionInput:
        return RemoveConnectionInput(
            source_resource_id=ResourceId(self.source_resource_id),
            connection_type_resource_id=ResourceId(self.connection_type_resource_id),
            target_resource_id=ResourceId(self.target_resource_id),
        )


class RemoveConnectionResponse(ApiModel):
    source_resource_id: str
    connection_type_resource_id: str
    target_resource_id: str
    status: Literal["removed", "not_found"]

    @classmethod
    def from_application(cls, value: RemoveConnectionResult) -> RemoveConnectionResponse:
        return cls(
            source_resource_id=str(value.key.source_resource_id),
            connection_type_resource_id=str(value.key.connection_type_resource_id),
            target_resource_id=str(value.key.target_resource_id),
            status=value.status,
        )


class ReplaceConnectionRequest(ApiModel):
    """Current is an exact Graph key; replacement is validated as a new edge."""

    current: RemoveConnectionRequest
    replacement: CreateConnectionRequest

    def to_application(self) -> ReplaceConnectionInput:
        return ReplaceConnectionInput(
            current=self.current.to_application(),
            replacement=self.replacement.to_application(),
        )


class ConnectionKeyResponse(ApiModel):
    source_resource_id: str
    connection_type_resource_id: str
    target_resource_id: str

    @classmethod
    def from_port(cls, value: ConnectionKey) -> ConnectionKeyResponse:
        return cls(
            source_resource_id=str(value.source_resource_id),
            connection_type_resource_id=str(value.connection_type_resource_id),
            target_resource_id=str(value.target_resource_id),
        )


class ConnectionPageResponse(ApiModel):
    items: tuple[ConnectionKeyResponse, ...]
    next_cursor: str | None

    @classmethod
    def from_application(cls, value: ConnectionPage) -> ConnectionPageResponse:
        return cls(
            items=tuple(ConnectionKeyResponse.from_port(item) for item in value.items),
            next_cursor=value.next_cursor,
        )


class ReplaceConnectionResponse(ApiModel):
    current: ConnectionKeyResponse
    replacement: ConnectionKeyResponse
    status: Literal["replaced", "unchanged", "not_found"]

    @classmethod
    def from_application(cls, value: ReplaceConnectionResult) -> ReplaceConnectionResponse:
        return cls(
            current=ConnectionKeyResponse.from_port(value.current_key),
            replacement=ConnectionKeyResponse.from_port(value.replacement_key),
            status=value.status,
        )


class ViewFieldInput(ApiModel):
    property_key: NonBlankString
    label: NonBlankString | None = None

    def to_application(self) -> ApplicationViewFieldInput:
        return ApplicationViewFieldInput(self.property_key, self.label)


class CreateViewRequest(ApiModel):
    resource_id: ResourceIdString
    name: NonBlankString
    description: StrictStr = ""
    status: ActiveStatus = "active"
    surface: ViewSurface
    layout: ViewLayout
    fields: tuple[ViewFieldInput, ...] = ()

    @field_validator("fields")
    @classmethod
    def fields_have_unique_property_keys(
        cls, values: tuple[ViewFieldInput, ...]
    ) -> tuple[ViewFieldInput, ...]:
        keys = [value.property_key for value in values]
        if len(keys) != len(set(keys)):
            raise ValueError("fields must not contain duplicate property keys")
        return values

    def to_application(self) -> CreateViewInput:
        return CreateViewInput(
            resource_id=ResourceId(self.resource_id),
            name=self.name,
            description=self.description,
            status=ResourceStatus(self.status),
            surface=self.surface,
            layout=self.layout,
            fields=tuple(item.to_application() for item in self.fields),
        )


class CreateProjectRequest(ApiModel):
    resource_id: ResourceIdString
    name: NonBlankString
    description: StrictStr = ""
    status: ActiveStatus = "active"
    parent_project_resource_id: ResourceIdString | None = None

    @model_validator(mode="after")
    def parent_is_not_self(self) -> CreateProjectRequest:
        if self.parent_project_resource_id == self.resource_id:
            raise ValueError("a Project cannot be its own parent")
        return self

    def to_application(self) -> CreateProjectInput:
        return CreateProjectInput(
            resource_id=ResourceId(self.resource_id),
            name=self.name,
            description=self.description,
            status=ResourceStatus(self.status),
            parent_project_resource_id=(
                None
                if self.parent_project_resource_id is None
                else ResourceId(self.parent_project_resource_id)
            ),
        )


class CreateTopicRequest(ApiModel):
    resource_id: ResourceIdString
    name: NonBlankString
    description: StrictStr = ""
    status: ActiveStatus = "active"
    template_ref: DefinitionRefInput
    parent_topic_resource_id: ResourceIdString | None = None

    @model_validator(mode="after")
    def parent_is_not_self(self) -> CreateTopicRequest:
        if self.parent_topic_resource_id == self.resource_id:
            raise ValueError("a Topic cannot be its own parent")
        return self

    def to_application(self) -> CreateTopicInput:
        return CreateTopicInput(
            resource_id=ResourceId(self.resource_id),
            name=self.name,
            description=self.description,
            status=ResourceStatus(self.status),
            template_ref=self.template_ref.to_value(),
            parent_topic_resource_id=(
                None
                if self.parent_topic_resource_id is None
                else ResourceId(self.parent_topic_resource_id)
            ),
        )


class CreateEntityRequest(ApiModel):
    resource_id: ResourceIdString
    topic_resource_id: ResourceIdString
    name: NonBlankString
    description: StrictStr = ""
    status: ActiveStatus = "active"
    property_values: dict[NonBlankString, JsonPropertyScalar]

    def to_application(self) -> CreateEntityInput:
        return CreateEntityInput(
            resource_id=ResourceId(self.resource_id),
            topic_resource_id=ResourceId(self.topic_resource_id),
            name=self.name,
            description=self.description,
            status=ResourceStatus(self.status),
            property_values=self.property_values,
        )


class UpdateEntityPropertiesRequest(ApiModel):
    expected_source_version: StrictInt = Field(ge=0)
    set_values: dict[NonBlankString, JsonPropertyScalar] = Field(default_factory=dict)
    unset_property_keys: tuple[NonBlankString, ...] = ()

    @field_validator("unset_property_keys")
    @classmethod
    def unset_keys_are_unique(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if len(values) != len(set(values)):
            raise ValueError("unset_property_keys must not contain duplicates")
        return values

    @model_validator(mode="after")
    def changes_do_not_conflict(self) -> UpdateEntityPropertiesRequest:
        if set(self.set_values).intersection(self.unset_property_keys):
            raise ValueError("a Property cannot be set and unset in one request")
        if not self.set_values and not self.unset_property_keys:
            raise ValueError("at least one Property change is required")
        return self

    def to_application(self, entity_resource_id: str) -> UpdateEntityPropertiesInput:
        return UpdateEntityPropertiesInput(
            entity_resource_id=ResourceId(entity_resource_id),
            expected_source_version=self.expected_source_version,
            set_values=self.set_values,
            unset_property_keys=self.unset_property_keys,
        )


class SetViewBindingRequest(ApiModel):
    target_kind: ViewBindingTargetKind
    view_ref: DefinitionRefInput
    expected_binding_version: StrictInt | None = Field(default=None, ge=0)

    def to_application(self, target_resource_id: str, surface: ViewSurface) -> SetViewBindingInput:
        return SetViewBindingInput(
            target_resource_id=ResourceId(target_resource_id),
            surface=surface,
            target_kind=self.target_kind,
            view_ref=self.view_ref.to_value(),
            expected_binding_version=self.expected_binding_version,
        )


class ResourceResponse(ApiModel):
    resource_id: str
    resource_type: str
    name: str
    description: str
    status: str
    source_version: int

    @classmethod
    def from_port(cls, value: ResourceSnapshot) -> ResourceResponse:
        return cls(
            resource_id=str(value.resource_id),
            resource_type=str(value.resource_type),
            name=value.name,
            description=value.description,
            status=str(value.status),
            source_version=value.source_version,
        )


class ResourcePageResponse(ApiModel):
    items: tuple[ResourceResponse, ...]
    next_cursor: str | None

    @classmethod
    def from_port(cls, value: ResourcePage) -> ResourcePageResponse:
        return cls(
            items=tuple(ResourceResponse.from_port(item) for item in value.items),
            next_cursor=value.next_cursor,
        )


class ConnectionTypeStructureResponse(ApiModel):
    structure_key: str
    directionality: str
    allowed_source_types: tuple[str, ...]
    allowed_target_types: tuple[str, ...]

    @classmethod
    def from_port(cls, value: ConnectionTypeStructure) -> ConnectionTypeStructureResponse:
        spec = connection_type_spec_for_structure(value)
        return cls(
            structure_key=str(value),
            directionality=str(spec.directionality),
            allowed_source_types=tuple(sorted(str(item) for item in spec.allowed_source_types)),
            allowed_target_types=tuple(sorted(str(item) for item in spec.allowed_target_types)),
        )


class ConnectionTypeStructureCatalogResponse(ApiModel):
    items: tuple[ConnectionTypeStructureResponse, ...]

    @classmethod
    def from_port(cls) -> ConnectionTypeStructureCatalogResponse:
        return cls(
            items=tuple(
                ConnectionTypeStructureResponse.from_port(item) for item in ConnectionTypeStructure
            )
        )


class DomainGraphNodeResponse(ApiModel):
    resource: ResourceResponse
    summary: str | None

    @classmethod
    def from_application(cls, value: DomainGraphNode) -> DomainGraphNodeResponse:
        return cls(
            resource=ResourceResponse.from_port(value.resource),
            summary=value.summary,
        )


class DomainGraphConnectionResponse(ApiModel):
    source_resource_id: str
    connection_type_resource_id: str
    target_resource_id: str


class DomainGraphResponse(ApiModel):
    root: ResourceResponse
    nodes: tuple[DomainGraphNodeResponse, ...]
    connections: tuple[DomainGraphConnectionResponse, ...]
    pending_projection: bool
    truncated: bool

    @classmethod
    def from_application(cls, value: DomainGraphResult) -> DomainGraphResponse:
        return cls(
            root=ResourceResponse.from_port(value.root),
            nodes=tuple(DomainGraphNodeResponse.from_application(item) for item in value.nodes),
            connections=tuple(
                DomainGraphConnectionResponse(
                    source_resource_id=str(item.source_resource_id),
                    connection_type_resource_id=str(item.connection_type_resource_id),
                    target_resource_id=str(item.target_resource_id),
                )
                for item in value.connections
            ),
            pending_projection=value.pending_projection,
            truncated=value.truncated,
        )


class ResourceFinderHitResponse(ApiModel):
    resource: ResourceResponse
    match_kind: Literal["resource_id_exact", "name_exact", "lexical", "semantic", "hybrid"]
    rank: int
    lexical_rank: int | None = None
    semantic_rank: int | None = None

    @classmethod
    def from_application(cls, value: ResourceFinderHit) -> ResourceFinderHitResponse:
        return cls(
            resource=ResourceResponse.from_port(value.resource),
            match_kind=value.match_kind,
            rank=value.rank,
            lexical_rank=value.lexical_rank,
            semantic_rank=value.semantic_rank,
        )


class ResourceFinderResponse(ApiModel):
    query: str
    mode: Literal["exact", "lexical", "semantic", "hybrid"]
    semantic_available: bool
    degraded_reason: (
        Literal[
            "embedding_provider_not_configured",
            "embedding_provider_unavailable",
        ]
        | None
    ) = None
    items: tuple[ResourceFinderHitResponse, ...]

    @classmethod
    def from_application(cls, value: ResourceFinderResult) -> ResourceFinderResponse:
        return cls(
            query=value.query,
            mode=value.mode,
            semantic_available=value.semantic_available,
            degraded_reason=value.degraded_reason,
            items=tuple(ResourceFinderHitResponse.from_application(item) for item in value.items),
        )


class DefinitionRefResponse(ApiModel):
    resource_id: str
    version: int

    @classmethod
    def from_port(cls, value: DefinitionRef) -> DefinitionRefResponse:
        return cls(resource_id=str(value.resource_id), version=value.version)


class PropertyDefinitionResponse(ApiModel):
    key: str
    label: str
    kind: str
    required: bool


class ViewFieldResponse(ApiModel):
    property_key: str
    label: str | None


class DefinitionSpecResponse(ApiModel):
    kind: Literal["topic_template", "connection_type", "view"]
    storage_kind: str | None = None
    properties: tuple[PropertyDefinitionResponse, ...] = ()
    structure_key: str | None = None
    directionality: str | None = None
    allowed_source_types: tuple[str, ...] = ()
    allowed_target_types: tuple[str, ...] = ()
    surface: str | None = None
    layout: str | None = None
    fields: tuple[ViewFieldResponse, ...] = ()

    @classmethod
    def from_port(
        cls, value: TopicTemplateSpec | ConnectionTypeSpec | ViewSpec
    ) -> DefinitionSpecResponse:
        if isinstance(value, TopicTemplateSpec):
            return cls(
                kind="topic_template",
                storage_kind=str(value.storage_kind),
                properties=tuple(
                    PropertyDefinitionResponse(
                        key=item.key,
                        label=item.label,
                        kind=str(item.kind),
                        required=item.required,
                    )
                    for item in value.properties
                ),
            )
        if isinstance(value, ConnectionTypeSpec):
            structure = connection_type_structure_for_spec(value)
            return cls(
                kind="connection_type",
                structure_key=None if structure is None else str(structure),
                directionality=str(value.directionality),
                allowed_source_types=tuple(
                    sorted(str(item) for item in value.allowed_source_types)
                ),
                allowed_target_types=tuple(
                    sorted(str(item) for item in value.allowed_target_types)
                ),
            )
        if isinstance(value, ViewSpec):
            return cls(
                kind="view",
                surface=str(value.surface),
                layout=str(value.layout),
                fields=tuple(
                    ViewFieldResponse(property_key=item.property_key, label=item.label)
                    for item in value.fields
                ),
            )
        raise TypeError("unsupported Definition spec")


class DefinitionResponse(ApiModel):
    resource: ResourceResponse
    current_ref: DefinitionRefResponse

    @classmethod
    def from_port(cls, value: DefinitionSnapshot) -> DefinitionResponse:
        return cls(
            resource=ResourceResponse.from_port(value.resource),
            current_ref=DefinitionRefResponse.from_port(value.current_ref),
        )


class DefinitionDetailResponse(ApiModel):
    definition: DefinitionResponse
    version: DefinitionRefResponse
    spec: DefinitionSpecResponse

    @classmethod
    def from_parts(
        cls,
        definition: DefinitionSnapshot,
        version: DefinitionVersionSnapshot,
    ) -> DefinitionDetailResponse:
        return cls(
            definition=DefinitionResponse.from_port(definition),
            version=DefinitionRefResponse.from_port(version.ref),
            spec=DefinitionSpecResponse.from_port(version.spec),
        )

    @classmethod
    def from_application(cls, value: DefinitionDetail) -> DefinitionDetailResponse:
        return cls.from_parts(value.definition, value.version)


class ConnectionTypeCatalogItemResponse(DefinitionDetailResponse):
    system_managed: bool
    selectable: bool

    @classmethod
    def from_application(
        cls, value: ConnectionTypeCatalogItem
    ) -> ConnectionTypeCatalogItemResponse:
        detail = DefinitionDetailResponse.from_application(value.detail)
        return cls(
            **detail.model_dump(),
            system_managed=value.system_managed,
            selectable=value.selectable,
        )


class ConnectionTypeCatalogPageResponse(ApiModel):
    items: tuple[ConnectionTypeCatalogItemResponse, ...]
    next_cursor: str | None

    @classmethod
    def from_application(
        cls, value: ConnectionTypeCatalogPage
    ) -> ConnectionTypeCatalogPageResponse:
        return cls(
            items=tuple(
                ConnectionTypeCatalogItemResponse.from_application(item) for item in value.items
            ),
            next_cursor=value.next_cursor,
        )


class DomainResponse(ApiModel):
    resource: ResourceResponse
    parent_project_resource_id: str | None = None
    parent_topic_resource_id: str | None = None
    template_ref: DefinitionRefResponse | None = None
    owning_topic_resource_id: str | None = None

    @classmethod
    def from_port(cls, value: DomainSnapshot) -> DomainResponse:
        common: dict[str, Any] = {"resource": ResourceResponse.from_port(value.resource)}
        if isinstance(value, ProjectSnapshot):
            common["parent_project_resource_id"] = value.parent_project_resource_id
        elif isinstance(value, TopicSnapshot):
            common["parent_topic_resource_id"] = value.parent_topic_resource_id
            common["template_ref"] = DefinitionRefResponse.from_port(value.template_ref)
        elif isinstance(value, EntitySnapshot):
            common["owning_topic_resource_id"] = value.owning_topic_resource_id
        else:
            raise TypeError("unsupported Domain snapshot")
        return cls.model_validate(common)


class PropertyValueResponse(ApiModel):
    key: str
    value: str | int | float | Decimal | bool | date | datetime | None


class TopicEntityListItemResponse(ApiModel):
    resource: ResourceResponse
    property_values: tuple[PropertyValueResponse, ...]

    @classmethod
    def from_application(cls, value: TopicEntityListItem) -> TopicEntityListItemResponse:
        return cls(
            resource=ResourceResponse.from_port(value.resource),
            property_values=tuple(
                PropertyValueResponse(key=item.key, value=item.value)
                for item in value.property_values
            ),
        )


class TopicEntityListPageResponse(ApiModel):
    items: tuple[TopicEntityListItemResponse, ...]
    next_cursor: str | None

    @classmethod
    def from_application(cls, value: TopicEntityListPage) -> TopicEntityListPageResponse:
        return cls(
            items=tuple(TopicEntityListItemResponse.from_application(item) for item in value.items),
            next_cursor=value.next_cursor,
        )


class TopicDetailResponse(ApiModel):
    resource: ResourceResponse
    template_ref: DefinitionRefResponse
    parent_topic_resource_id: str | None

    @classmethod
    def from_application(cls, value: TopicDetail) -> TopicDetailResponse:
        return cls(
            resource=ResourceResponse.from_port(value.resource),
            template_ref=DefinitionRefResponse.from_port(value.template_ref),
            parent_topic_resource_id=(
                None
                if value.parent_topic_resource_id is None
                else str(value.parent_topic_resource_id)
            ),
        )


class EntityDetailResponse(ApiModel):
    resource: ResourceResponse
    owning_topic_resource_id: str
    topic_template_ref: DefinitionRefResponse
    property_definitions: tuple[PropertyDefinitionResponse, ...]
    property_values: tuple[PropertyValueResponse, ...]

    @classmethod
    def from_application(cls, value: EntityDetail) -> EntityDetailResponse:
        return cls(
            resource=ResourceResponse.from_port(value.resource),
            owning_topic_resource_id=str(value.owning_topic_resource_id),
            topic_template_ref=DefinitionRefResponse.from_port(value.topic_template_ref),
            property_definitions=tuple(
                PropertyDefinitionResponse(
                    key=item.key,
                    label=item.label,
                    kind=str(item.kind),
                    required=item.required,
                )
                for item in value.property_definitions
            ),
            property_values=tuple(
                PropertyValueResponse(key=item.key, value=item.value)
                for item in value.property_values
            ),
        )


class ViewBindingResponse(ApiModel):
    target_resource_id: str
    surface: str
    target_kind: str
    view_ref: DefinitionRefResponse
    binding_version: int

    @classmethod
    def from_port(cls, value: ViewBindingSnapshot) -> ViewBindingResponse:
        return cls(
            target_resource_id=str(value.key.target_resource_id),
            surface=str(value.key.surface),
            target_kind=str(value.target_kind),
            view_ref=DefinitionRefResponse.from_port(value.view_ref),
            binding_version=value.binding_version,
        )


class ViewBindingPageResponse(ApiModel):
    items: tuple[ViewBindingResponse, ...]


class HealthResponse(ApiModel):
    status: Literal["ok"] = "ok"


class ErrorDetail(ApiModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(ApiModel):
    error: ErrorDetail
