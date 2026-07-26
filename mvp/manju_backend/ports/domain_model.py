"""Authoritative Domain contracts for the SQL-only MVP."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from .definition_model import DefinitionRef
from .resource_registry import ResourceSnapshot
from .types import (
    DOMAIN_RESOURCE_TYPES,
    ResourceId,
    ResourceStatus,
    require_non_empty_string,
    require_non_negative_int,
)

type PropertyScalar = str | int | float | Decimal | bool | date | datetime | None


@dataclass(frozen=True, slots=True)
class PropertyValue:
    key: str
    value: PropertyScalar

    def __post_init__(self) -> None:
        require_non_empty_string(self.key, "key")
        if not _is_property_scalar(self.value):
            raise ValueError("value must be a supported Property scalar")


@dataclass(frozen=True, slots=True)
class SqlStorageBinding:
    """Logical routing only; physical schemas, tables and DSNs stay inside adapters."""

    storage_role: str

    def __post_init__(self) -> None:
        require_non_empty_string(self.storage_role, "storage_role")


@dataclass(frozen=True, slots=True)
class ProjectSnapshot:
    resource: ResourceSnapshot
    parent_project_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        if self.resource.resource_type != "project":
            raise ValueError("resource must be a Project")
        if self.parent_project_resource_id is not None:
            require_non_empty_string(self.parent_project_resource_id, "parent_project_resource_id")
            if self.parent_project_resource_id == self.resource.resource_id:
                raise ValueError("a Project cannot be its own parent")


@dataclass(frozen=True, slots=True)
class TopicSnapshot:
    resource: ResourceSnapshot
    template_ref: DefinitionRef
    storage: SqlStorageBinding
    parent_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        if self.resource.resource_type != "topic":
            raise ValueError("resource must be a Topic")
        if not isinstance(self.template_ref, DefinitionRef):
            raise ValueError("template_ref must be a DefinitionRef")
        if not isinstance(self.storage, SqlStorageBinding):
            raise ValueError("storage must be a SqlStorageBinding")
        if self.parent_topic_resource_id is not None:
            require_non_empty_string(self.parent_topic_resource_id, "parent_topic_resource_id")
            if self.parent_topic_resource_id == self.resource.resource_id:
                raise ValueError("a Topic cannot be its own parent")


@dataclass(frozen=True, slots=True)
class EntitySnapshot:
    resource: ResourceSnapshot
    owning_topic_resource_id: ResourceId

    def __post_init__(self) -> None:
        if self.resource.resource_type != "entity":
            raise ValueError("resource must be an Entity")
        require_non_empty_string(self.owning_topic_resource_id, "owning_topic_resource_id")


type DomainSnapshot = ProjectSnapshot | TopicSnapshot | EntitySnapshot


@dataclass(frozen=True, slots=True)
class CreateProject:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    parent_project_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        _validate_create_domain(self.resource_id, self.name, self.description, self.status)
        if self.parent_project_resource_id is not None:
            require_non_empty_string(self.parent_project_resource_id, "parent_project_resource_id")
            if self.parent_project_resource_id == self.resource_id:
                raise ValueError("a Project cannot be its own parent")


@dataclass(frozen=True, slots=True)
class CreateSqlTopic:
    resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    template_ref: DefinitionRef
    storage_role: str
    parent_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        _validate_create_domain(self.resource_id, self.name, self.description, self.status)
        if not isinstance(self.template_ref, DefinitionRef):
            raise ValueError("template_ref must be a DefinitionRef")
        require_non_empty_string(self.storage_role, "storage_role")
        if self.parent_topic_resource_id is not None:
            require_non_empty_string(self.parent_topic_resource_id, "parent_topic_resource_id")
            if self.parent_topic_resource_id == self.resource_id:
                raise ValueError("a Topic cannot be its own parent")


@dataclass(frozen=True, slots=True)
class CreateEntity:
    resource_id: ResourceId
    topic_resource_id: ResourceId
    name: str
    description: str
    status: ResourceStatus
    property_values: tuple[PropertyValue, ...]

    def __post_init__(self) -> None:
        _validate_create_domain(self.resource_id, self.name, self.description, self.status)
        require_non_empty_string(self.topic_resource_id, "topic_resource_id")
        _validate_property_values(self.property_values)


@dataclass(frozen=True, slots=True)
class UpdateEntityProperties:
    entity_resource_id: ResourceId
    expected_source_version: int
    set_values: tuple[PropertyValue, ...] = ()
    unset_property_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_non_empty_string(self.entity_resource_id, "entity_resource_id")
        require_non_negative_int(self.expected_source_version, "expected_source_version")
        _validate_property_values(self.set_values)
        if not isinstance(self.unset_property_keys, tuple):
            raise ValueError("unset_property_keys must be a tuple")
        for key in self.unset_property_keys:
            require_non_empty_string(key, "unset_property_keys item")
        if len(set(self.unset_property_keys)) != len(self.unset_property_keys):
            raise ValueError("unset_property_keys must not contain duplicates")
        set_keys = {item.key for item in self.set_values}
        if set_keys.intersection(self.unset_property_keys):
            raise ValueError("a Property cannot be set and unset in one command")
        if not self.set_values and not self.unset_property_keys:
            raise ValueError("at least one Property change is required")


class DomainWriteStatus(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    ALREADY_EXISTS = "already_exists"
    NOT_FOUND = "not_found"
    VERSION_CONFLICT = "version_conflict"
    TEMPLATE_NOT_FOUND = "template_not_found"
    INVALID_PROPERTIES = "invalid_properties"


@dataclass(frozen=True, slots=True)
class DomainWriteOutcome:
    resource_id: ResourceId
    status: DomainWriteStatus
    snapshot: DomainSnapshot | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if not isinstance(self.status, DomainWriteStatus):
            raise ValueError("status must be a DomainWriteStatus")
        if self.snapshot is not None and self.snapshot.resource.resource_id != self.resource_id:
            raise ValueError("snapshot must address resource_id")


class DomainCatalog(Protocol):
    async def get_domains(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[DomainSnapshot, ...]: ...


class DomainCommands(Protocol):
    async def create_project(self, command: CreateProject) -> DomainWriteOutcome: ...

    async def create_sql_topic(self, command: CreateSqlTopic) -> DomainWriteOutcome: ...

    async def create_entity(self, command: CreateEntity) -> DomainWriteOutcome: ...

    async def update_entity_properties(
        self, command: UpdateEntityProperties
    ) -> DomainWriteOutcome: ...


def validate_domain_snapshots(items: tuple[DomainSnapshot, ...]) -> None:
    if not isinstance(items, tuple):
        raise ValueError("items must be a tuple")
    if any(item.resource.resource_type not in DOMAIN_RESOURCE_TYPES for item in items):
        raise ValueError("items must contain only Domain snapshots")


def _validate_create_domain(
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


def _validate_property_values(values: tuple[PropertyValue, ...]) -> None:
    if not isinstance(values, tuple):
        raise ValueError("Property values must be a tuple")
    if any(not isinstance(value, PropertyValue) for value in values):
        raise ValueError("Property values must contain only PropertyValue values")
    keys = [value.key for value in values]
    if len(set(keys)) != len(keys):
        raise ValueError("Property values must not contain duplicate keys")


def _is_property_scalar(value: object) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, Decimal):
        return value.is_finite()
    return value is None or isinstance(value, (str, int, bool, date, datetime))
