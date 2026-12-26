"""Storage-neutral inputs and composed read models for Application Services."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from manju_backend.ports import (
    DOMAIN_RESOURCE_TYPES,
    MAX_CONNECTION_PAGE,
    RESOURCE_TYPES,
    ConnectionKey,
    ConnectionTypeSpec,
    ConnectionTypeStructure,
    DefinitionRef,
    DefinitionSnapshot,
    DefinitionVersionSnapshot,
    PropertyDefinition,
    PropertyKind,
    PropertyValue,
    ResourceId,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    ViewBindingTargetKind,
    ViewField,
    ViewLayout,
    ViewSpec,
    ViewSurface,
    connection_type_spec_for_structure,
)
from manju_backend.ports.resource_registry import MAX_RESOURCE_BATCH, MAX_RESOURCE_PAGE
from manju_backend.ports.structured_entity_query import MAX_TOPIC_QUERY_PAGE

type JsonScalar = str | int | float | bool | None

RESOURCE_ID_MAX_LENGTH = 128
DOMAIN_GRAPH_MAX_LIMIT = 200
_RESOURCE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,127}\Z")


def validate_resource_id(value: str, field_name: str = "resource_id") -> str:
    """Require an opaque Resource identity that round-trips through one URL segment."""

    if not isinstance(value, str) or _RESOURCE_ID_PATTERN.fullmatch(value) is None:
        raise ValueError(
            f"{field_name} must be 1-{RESOURCE_ID_MAX_LENGTH} URL-safe ASCII characters, "
            "starting with a letter or digit"
        )
    return value


def _non_empty(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _description(value: str) -> None:
    if not isinstance(value, str):
        raise ValueError("description must be a string")


def _resource_input(
    resource_id: ResourceId,
    name: str,
    description: str,
    status: ResourceStatus,
) -> None:
    validate_resource_id(resource_id)
    _non_empty(name, "name")
    _description(description)
    _non_empty(status, "status")


def _json_scalar_map(values: Mapping[str, JsonScalar], field_name: str) -> None:
    if not isinstance(values, Mapping):
        raise ValueError(f"{field_name} must be a mapping")
    for key, value in values.items():
        _non_empty(key, f"{field_name} key")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{field_name} values must be finite JSON scalars")
        if value is not None and not isinstance(value, str | int | float | bool):
            raise ValueError(f"{field_name} values must be JSON scalars")


@dataclass(frozen=True, slots=True)
class TopicTemplatePropertyInput:
    key: str
    label: str
    kind: PropertyKind
    required: bool = False

    def __post_init__(self) -> None:
        _non_empty(self.key, "key")
        _non_empty(self.label, "label")
        if not isinstance(self.kind, PropertyKind):
            raise ValueError("kind must be a PropertyKind")
        if not isinstance(self.required, bool):
            raise ValueError("required must be a boolean")

    def to_port(self) -> PropertyDefinition:
        return PropertyDefinition(
            key=self.key,
            label=self.label,
            kind=self.kind,
            required=self.required,
        )


@dataclass(frozen=True, slots=True)
class ViewFieldInput:
    property_key: str
    label: str | None = None

    def __post_init__(self) -> None:
        _non_empty(self.property_key, "property_key")
        if self.label is not None:
            _non_empty(self.label, "label")

    def to_port(self) -> ViewField:
        return ViewField(property_key=self.property_key, label=self.label)


@dataclass(frozen=True, slots=True)
class CreateTopicTemplateInput:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    properties: tuple[TopicTemplatePropertyInput, ...]

    def __post_init__(self) -> None:
        _resource_input(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.properties, tuple) or any(
            not isinstance(item, TopicTemplatePropertyInput) for item in self.properties
        ):
            raise ValueError("properties must contain only TopicTemplatePropertyInput values")
        keys = [item.key for item in self.properties]
        if len(keys) != len(set(keys)):
            raise ValueError("properties must not contain duplicate keys")


@dataclass(frozen=True, slots=True)
class CreateConnectionTypeInput:
    """Create the Definition that gives a structural Connection its semantics."""

    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    structure_key: ConnectionTypeStructure

    def __post_init__(self) -> None:
        _resource_input(self.resource_id, self.name, self.description, self.status)
        # Constructing the Port value here applies the canonical Domain-only and
        # non-empty endpoint scope validation at the application boundary.
        self.spec()

    def spec(self) -> ConnectionTypeSpec:
        return connection_type_spec_for_structure(self.structure_key)


@dataclass(frozen=True, slots=True)
class CreateConnectionInput:
    """Minimal fixed command: two Domain endpoints and one ConnectionType."""

    source_resource_id: ResourceId
    connection_type_resource_id: ResourceId
    target_resource_id: ResourceId

    def __post_init__(self) -> None:
        validate_resource_id(self.source_resource_id, "source_resource_id")
        validate_resource_id(
            self.connection_type_resource_id,
            "connection_type_resource_id",
        )
        validate_resource_id(self.target_resource_id, "target_resource_id")


@dataclass(frozen=True, slots=True)
class CreateConnectionResult:
    key: ConnectionKey
    status: Literal["created", "already_exists"]

    def __post_init__(self) -> None:
        if not isinstance(self.key, ConnectionKey):
            raise ValueError("key must be a ConnectionKey")
        if self.status not in ("created", "already_exists"):
            raise ValueError("status must be created or already_exists")


@dataclass(frozen=True, slots=True)
class RemoveConnectionInput:
    """The structural identity to remove; Connections have no separate ID."""

    source_resource_id: ResourceId
    connection_type_resource_id: ResourceId
    target_resource_id: ResourceId

    def __post_init__(self) -> None:
        validate_resource_id(self.source_resource_id, "source_resource_id")
        validate_resource_id(
            self.connection_type_resource_id,
            "connection_type_resource_id",
        )
        validate_resource_id(self.target_resource_id, "target_resource_id")


@dataclass(frozen=True, slots=True)
class RemoveConnectionResult:
    key: ConnectionKey
    status: Literal["removed", "not_found"]

    def __post_init__(self) -> None:
        if not isinstance(self.key, ConnectionKey):
            raise ValueError("key must be a ConnectionKey")
        if self.status not in ("removed", "not_found"):
            raise ValueError("status must be removed or not_found")


@dataclass(frozen=True, slots=True)
class ReplaceConnectionInput:
    """Atomically replace one structural Connection identity with another."""

    current: RemoveConnectionInput
    replacement: CreateConnectionInput

    def __post_init__(self) -> None:
        if not isinstance(self.current, RemoveConnectionInput):
            raise ValueError("current must be a RemoveConnectionInput")
        if not isinstance(self.replacement, CreateConnectionInput):
            raise ValueError("replacement must be a CreateConnectionInput")


@dataclass(frozen=True, slots=True)
class ReplaceConnectionResult:
    current_key: ConnectionKey
    replacement_key: ConnectionKey
    status: Literal["replaced", "unchanged", "not_found"]

    def __post_init__(self) -> None:
        if not isinstance(self.current_key, ConnectionKey):
            raise ValueError("current_key must be a ConnectionKey")
        if not isinstance(self.replacement_key, ConnectionKey):
            raise ValueError("replacement_key must be a ConnectionKey")
        if self.status not in ("replaced", "unchanged", "not_found"):
            raise ValueError("status must be replaced, unchanged, or not_found")


@dataclass(frozen=True, slots=True)
class CreateViewInput:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    surface: ViewSurface
    layout: ViewLayout
    fields: tuple[ViewFieldInput, ...] = ()

    def __post_init__(self) -> None:
        _resource_input(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.surface, ViewSurface):
            raise ValueError("surface must be a ViewSurface")
        if not isinstance(self.layout, ViewLayout):
            raise ValueError("layout must be a ViewLayout")
        if not isinstance(self.fields, tuple) or any(
            not isinstance(item, ViewFieldInput) for item in self.fields
        ):
            raise ValueError("fields must contain only ViewFieldInput values")
        keys = [item.property_key for item in self.fields]
        if len(keys) != len(set(keys)):
            raise ValueError("fields must not contain duplicate property keys")

    def spec(self) -> ViewSpec:
        return ViewSpec(
            surface=self.surface,
            layout=self.layout,
            fields=tuple(item.to_port() for item in self.fields),
        )


@dataclass(frozen=True, slots=True)
class CreateProjectInput:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    parent_project_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        _resource_input(self.resource_id, self.name, self.description, self.status)
        if self.parent_project_resource_id is not None:
            validate_resource_id(
                self.parent_project_resource_id,
                "parent_project_resource_id",
            )
            if self.parent_project_resource_id == self.resource_id:
                raise ValueError("a Project cannot be its own parent")


@dataclass(frozen=True, slots=True)
class CreateTopicInput:
    """Create an MVP Topic without exposing its configured storage role."""

    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    template_ref: DefinitionRef
    parent_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        _resource_input(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.template_ref, DefinitionRef):
            raise ValueError("template_ref must be a DefinitionRef")
        validate_resource_id(self.template_ref.resource_id, "template_ref.resource_id")
        if self.parent_topic_resource_id is not None:
            validate_resource_id(self.parent_topic_resource_id, "parent_topic_resource_id")
            if self.parent_topic_resource_id == self.resource_id:
                raise ValueError("a Topic cannot be its own parent")


@dataclass(frozen=True, slots=True)
class CreateEntityInput:
    resource_id: ResourceId
    topic_resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    property_values: Mapping[str, JsonScalar] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _resource_input(self.resource_id, self.name, self.description, self.status)
        validate_resource_id(self.topic_resource_id, "topic_resource_id")
        _json_scalar_map(self.property_values, "property_values")


@dataclass(frozen=True, slots=True)
class UpdateEntityPropertiesInput:
    entity_resource_id: ResourceId
    expected_source_version: int
    set_values: Mapping[str, JsonScalar] = field(default_factory=dict)
    unset_property_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_resource_id(self.entity_resource_id, "entity_resource_id")
        if (
            isinstance(self.expected_source_version, bool)
            or not isinstance(self.expected_source_version, int)
            or self.expected_source_version < 0
        ):
            raise ValueError("expected_source_version must be a non-negative integer")
        _json_scalar_map(self.set_values, "set_values")
        if not isinstance(self.unset_property_keys, tuple):
            raise ValueError("unset_property_keys must be a tuple")
        for key in self.unset_property_keys:
            _non_empty(key, "unset_property_keys item")
        if len(self.unset_property_keys) != len(set(self.unset_property_keys)):
            raise ValueError("unset_property_keys must not contain duplicates")
        if set(self.set_values).intersection(self.unset_property_keys):
            raise ValueError("a Property cannot be set and unset in one request")
        if not self.set_values and not self.unset_property_keys:
            raise ValueError("at least one Property change is required")


@dataclass(frozen=True, slots=True)
class SetViewBindingInput:
    target_resource_id: ResourceId
    surface: ViewSurface
    target_kind: ViewBindingTargetKind
    view_ref: DefinitionRef
    expected_binding_version: int | None = None

    def __post_init__(self) -> None:
        validate_resource_id(self.target_resource_id, "target_resource_id")
        if not isinstance(self.surface, ViewSurface):
            raise ValueError("surface must be a ViewSurface")
        if not isinstance(self.target_kind, ViewBindingTargetKind):
            raise ValueError("target_kind must be a ViewBindingTargetKind")
        if not isinstance(self.view_ref, DefinitionRef):
            raise ValueError("view_ref must be a DefinitionRef")
        validate_resource_id(self.view_ref.resource_id, "view_ref.resource_id")
        if self.expected_binding_version is not None and (
            isinstance(self.expected_binding_version, bool)
            or not isinstance(self.expected_binding_version, int)
            or self.expected_binding_version < 0
        ):
            raise ValueError("expected_binding_version must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class ResourceListInput:
    resource_types: frozenset[ResourceType] = field(default_factory=frozenset)
    statuses: frozenset[ResourceStatus] = field(default_factory=frozenset)
    cursor: str | None = None
    limit: int = 50

    def __post_init__(self) -> None:
        if not isinstance(self.resource_types, frozenset) or any(
            item not in RESOURCE_TYPES for item in self.resource_types
        ):
            raise ValueError("resource_types contains an unknown Resource type")
        if not isinstance(self.statuses, frozenset):
            raise ValueError("statuses must be a frozenset")
        for status in self.statuses:
            _non_empty(status, "statuses item")
        if self.cursor is not None:
            _non_empty(self.cursor, "cursor")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit <= 0:
            raise ValueError("limit must be a positive integer")
        if self.limit > MAX_RESOURCE_PAGE:
            raise ValueError(f"limit must not exceed {MAX_RESOURCE_PAGE}")


@dataclass(frozen=True, slots=True)
class ConnectionListInput:
    cursor: str | None = None
    limit: int = MAX_CONNECTION_PAGE

    def __post_init__(self) -> None:
        if type(self.limit) is not int or not 1 <= self.limit <= MAX_CONNECTION_PAGE:
            raise ValueError(f"limit must be between 1 and {MAX_CONNECTION_PAGE}")


@dataclass(frozen=True, slots=True)
class ConnectionPage:
    items: tuple[ConnectionKey, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class ConnectionTypeListInput:
    cursor: str | None = None
    limit: int = 50

    def __post_init__(self) -> None:
        if self.cursor is not None:
            _non_empty(self.cursor, "cursor")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit <= 0:
            raise ValueError("limit must be a positive integer")
        if self.limit > MAX_RESOURCE_PAGE:
            raise ValueError(f"limit must not exceed {MAX_RESOURCE_PAGE}")


@dataclass(frozen=True, slots=True)
class DomainGraphInput:
    root_resource_id: ResourceId
    limit: int = 100

    def __post_init__(self) -> None:
        validate_resource_id(self.root_resource_id, "root_resource_id")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit <= 0:
            raise ValueError("limit must be a positive integer")
        if self.limit > DOMAIN_GRAPH_MAX_LIMIT:
            raise ValueError(f"limit must not exceed {DOMAIN_GRAPH_MAX_LIMIT}")


@dataclass(frozen=True, slots=True)
class DomainGraphNode:
    resource: ResourceSnapshot
    summary: str | None = None

    def __post_init__(self) -> None:
        if self.resource.resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ValueError("resource must be a Domain")
        if self.summary is not None:
            _non_empty(self.summary, "summary")


@dataclass(frozen=True, slots=True)
class DomainGraphResult:
    root: ResourceSnapshot
    nodes: tuple[DomainGraphNode, ...]
    connections: tuple[ConnectionKey, ...]
    pending_projection: bool
    truncated: bool

    def __post_init__(self) -> None:
        if self.root.resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ValueError("root must be a Domain")
        if not isinstance(self.nodes, tuple) or any(
            not isinstance(item, DomainGraphNode) for item in self.nodes
        ):
            raise ValueError("nodes must contain only DomainGraphNode values")
        node_ids = tuple(item.resource.resource_id for item in self.nodes)
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("nodes must not contain duplicate Resources")
        if self.root.resource_id in node_ids:
            raise ValueError("nodes must not repeat root")
        if not isinstance(self.connections, tuple) or any(
            not isinstance(item, ConnectionKey) for item in self.connections
        ):
            raise ValueError("connections must contain only ConnectionKey values")
        if len(self.connections) != len(set(self.connections)):
            raise ValueError("connections must not contain duplicates")
        visible_ids = set(node_ids) | {self.root.resource_id}
        for connection in self.connections:
            if (
                connection.source_resource_id not in visible_ids
                or connection.target_resource_id not in visible_ids
            ):
                raise ValueError("every Connection endpoint must be visible")
            if self.root.resource_id not in (
                connection.source_resource_id,
                connection.target_resource_id,
            ):
                raise ValueError("every Connection must be incident to root")
        if not isinstance(self.pending_projection, bool):
            raise ValueError("pending_projection must be a boolean")
        if not isinstance(self.truncated, bool):
            raise ValueError("truncated must be a boolean")


class ResourceFinderMode(StrEnum):
    EXACT = "exact"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class ResourceFinderMatchKind(StrEnum):
    RESOURCE_ID_EXACT = "resource_id_exact"
    NAME_EXACT = "name_exact"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class ResourceFinderDegradedReason(StrEnum):
    EMBEDDING_PROVIDER_NOT_CONFIGURED = "embedding_provider_not_configured"
    EMBEDDING_PROVIDER_UNAVAILABLE = "embedding_provider_unavailable"


@dataclass(frozen=True, slots=True)
class ResourceFinderInput:
    query: str
    resource_types: frozenset[ResourceType] = field(default_factory=frozenset)
    scope_resource_id: ResourceId | None = None
    limit: int = 20

    def __post_init__(self) -> None:
        _non_empty(self.query, "query")
        if len(self.query.strip()) > 256:
            raise ValueError("query must not exceed 256 characters")
        if not isinstance(self.resource_types, frozenset) or any(
            item not in RESOURCE_TYPES for item in self.resource_types
        ):
            raise ValueError("resource_types contains an unknown Resource type")
        if self.scope_resource_id is not None:
            validate_resource_id(self.scope_resource_id, "scope_resource_id")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit <= 0:
            raise ValueError("limit must be a positive integer")
        if self.limit > 50:
            raise ValueError("limit must not exceed 50")

    @property
    def normalized_query(self) -> str:
        return self.query.strip()


@dataclass(frozen=True, slots=True)
class TopicEntityListInput:
    topic_resource_id: ResourceId
    cursor: str | None = None
    limit: int = 50

    def __post_init__(self) -> None:
        validate_resource_id(self.topic_resource_id, "topic_resource_id")
        if self.cursor is not None:
            _non_empty(self.cursor, "cursor")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int) or self.limit <= 0:
            raise ValueError("limit must be a positive integer")
        if self.limit > MAX_TOPIC_QUERY_PAGE:
            raise ValueError(f"limit must not exceed {MAX_TOPIC_QUERY_PAGE}")


@dataclass(frozen=True, slots=True)
class FindViewBindingsInput:
    target_resource_ids: tuple[ResourceId, ...]
    surface: ViewSurface | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.target_resource_ids, tuple) or not self.target_resource_ids:
            raise ValueError("target_resource_ids must be a non-empty tuple")
        if len(self.target_resource_ids) > MAX_RESOURCE_BATCH:
            raise ValueError(
                f"target_resource_ids must not contain more than {MAX_RESOURCE_BATCH} values"
            )
        for resource_id in self.target_resource_ids:
            validate_resource_id(resource_id, "target_resource_ids item")
        if len(self.target_resource_ids) != len(set(self.target_resource_ids)):
            raise ValueError("target_resource_ids must not contain duplicates")
        if self.surface is not None and not isinstance(self.surface, ViewSurface):
            raise ValueError("surface must be a ViewSurface")


@dataclass(frozen=True, slots=True)
class DefinitionDetail:
    definition: DefinitionSnapshot
    version: DefinitionVersionSnapshot

    def __post_init__(self) -> None:
        if self.definition.resource.resource_id != self.version.ref.resource_id:
            raise ValueError("definition and version must address the same Resource")


@dataclass(frozen=True, slots=True)
class ConnectionTypeCatalogItem:
    detail: DefinitionDetail
    system_managed: bool
    selectable: bool

    def __post_init__(self) -> None:
        if not isinstance(self.detail, DefinitionDetail):
            raise ValueError("detail must be a DefinitionDetail")
        if self.detail.definition.resource.resource_type != ResourceType("connection_type"):
            raise ValueError("detail must describe a ConnectionType")
        if not isinstance(self.detail.version.spec, ConnectionTypeSpec):
            raise ValueError("detail version must contain a ConnectionTypeSpec")
        if not isinstance(self.system_managed, bool):
            raise ValueError("system_managed must be a boolean")
        if not isinstance(self.selectable, bool):
            raise ValueError("selectable must be a boolean")
        if self.system_managed and self.selectable:
            raise ValueError("a system-managed ConnectionType cannot be selectable")


@dataclass(frozen=True, slots=True)
class ConnectionTypeCatalogPage:
    items: tuple[ConnectionTypeCatalogItem, ...]
    next_cursor: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, ConnectionTypeCatalogItem) for item in self.items
        ):
            raise ValueError("items must contain only ConnectionTypeCatalogItem values")
        if len(self.items) > MAX_RESOURCE_PAGE:
            raise ValueError(f"items must not contain more than {MAX_RESOURCE_PAGE} values")
        if self.next_cursor is not None:
            _non_empty(self.next_cursor, "next_cursor")


@dataclass(frozen=True, slots=True)
class TopicDetail:
    resource: ResourceSnapshot
    template_ref: DefinitionRef
    parent_topic_resource_id: ResourceId | None


@dataclass(frozen=True, slots=True)
class TopicEntityListItem:
    resource: ResourceSnapshot
    property_values: tuple[PropertyValue, ...]

    def __post_init__(self) -> None:
        if self.resource.resource_type != ResourceType("entity"):
            raise ValueError("resource must be an Entity")
        if not isinstance(self.property_values, tuple) or any(
            not isinstance(item, PropertyValue) for item in self.property_values
        ):
            raise ValueError("property_values must contain only PropertyValue values")
        keys = [item.key for item in self.property_values]
        if len(keys) != len(set(keys)):
            raise ValueError("property_values must not contain duplicate keys")


@dataclass(frozen=True, slots=True)
class TopicEntityListPage:
    items: tuple[TopicEntityListItem, ...]
    next_cursor: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, TopicEntityListItem) for item in self.items
        ):
            raise ValueError("items must contain only TopicEntityListItem values")
        if len(self.items) > MAX_TOPIC_QUERY_PAGE:
            raise ValueError(f"items must not contain more than {MAX_TOPIC_QUERY_PAGE} values")
        if self.next_cursor is not None:
            _non_empty(self.next_cursor, "next_cursor")


@dataclass(frozen=True, slots=True)
class ResourceFinderHit:
    resource: ResourceSnapshot
    match_kind: ResourceFinderMatchKind
    rank: int
    lexical_rank: int | None = None
    semantic_rank: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.resource, ResourceSnapshot):
            raise ValueError("resource must be a ResourceSnapshot")
        if not isinstance(self.match_kind, ResourceFinderMatchKind):
            raise ValueError("match_kind must be a ResourceFinderMatchKind")
        if isinstance(self.rank, bool) or not isinstance(self.rank, int) or self.rank <= 0:
            raise ValueError("rank must be a positive integer")
        if self.lexical_rank is not None and (
            isinstance(self.lexical_rank, bool)
            or not isinstance(self.lexical_rank, int)
            or self.lexical_rank <= 0
        ):
            raise ValueError("lexical_rank must be a positive integer")
        if self.semantic_rank is not None and (
            isinstance(self.semantic_rank, bool)
            or not isinstance(self.semantic_rank, int)
            or self.semantic_rank <= 0
        ):
            raise ValueError("semantic_rank must be a positive integer")
        expected_channels = {
            ResourceFinderMatchKind.RESOURCE_ID_EXACT: (False, False),
            ResourceFinderMatchKind.NAME_EXACT: (False, False),
            ResourceFinderMatchKind.LEXICAL: (True, False),
            ResourceFinderMatchKind.SEMANTIC: (False, True),
            ResourceFinderMatchKind.HYBRID: (True, True),
        }[self.match_kind]
        if (self.lexical_rank is not None, self.semantic_rank is not None) != expected_channels:
            raise ValueError("match_kind and channel ranks disagree")


@dataclass(frozen=True, slots=True)
class ResourceFinderResult:
    query: str
    mode: ResourceFinderMode
    items: tuple[ResourceFinderHit, ...]
    semantic_available: bool = False
    degraded_reason: ResourceFinderDegradedReason | None = None

    def __post_init__(self) -> None:
        _non_empty(self.query, "query")
        if not isinstance(self.mode, ResourceFinderMode):
            raise ValueError("mode must be a ResourceFinderMode")
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, ResourceFinderHit) for item in self.items
        ):
            raise ValueError("items must contain only ResourceFinderHit values")
        if not isinstance(self.semantic_available, bool):
            raise ValueError("semantic_available must be a boolean")
        if self.degraded_reason is not None and not isinstance(
            self.degraded_reason, ResourceFinderDegradedReason
        ):
            raise ValueError("degraded_reason must be a ResourceFinderDegradedReason or None")
        if self.semantic_available and self.degraded_reason is not None:
            raise ValueError("an available semantic channel cannot be degraded")
        if tuple(item.rank for item in self.items) != tuple(range(1, len(self.items) + 1)):
            raise ValueError("items must use consecutive one-based ranks")
        if self.mode is ResourceFinderMode.LEXICAL and any(
            item.match_kind is not ResourceFinderMatchKind.LEXICAL for item in self.items
        ):
            raise ValueError("lexical mode may contain only lexical hits")
        if self.mode is ResourceFinderMode.SEMANTIC:
            if not self.semantic_available:
                raise ValueError("semantic mode requires semantic availability")
            if any(
                item.match_kind is not ResourceFinderMatchKind.SEMANTIC for item in self.items
            ):
                raise ValueError("semantic mode may contain only semantic hits")
        if self.mode is ResourceFinderMode.EXACT and any(
            item.match_kind
            not in {
                ResourceFinderMatchKind.RESOURCE_ID_EXACT,
                ResourceFinderMatchKind.NAME_EXACT,
            }
            for item in self.items
        ):
            raise ValueError("exact mode may contain only exact hits")
        if self.mode is ResourceFinderMode.HYBRID:
            if not self.semantic_available:
                raise ValueError("hybrid mode requires semantic availability")
            if any(
                item.match_kind
                not in {
                    ResourceFinderMatchKind.LEXICAL,
                    ResourceFinderMatchKind.SEMANTIC,
                    ResourceFinderMatchKind.HYBRID,
                }
                for item in self.items
            ):
                raise ValueError("hybrid mode cannot contain exact hits")


@dataclass(frozen=True, slots=True)
class EntityDetail:
    resource: ResourceSnapshot
    owning_topic_resource_id: ResourceId
    topic_template_ref: DefinitionRef
    property_definitions: tuple[PropertyDefinition, ...]
    property_values: tuple[PropertyValue, ...]
