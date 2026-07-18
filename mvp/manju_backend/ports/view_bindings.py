"""Authoritative applicability bindings between Views and model Resources."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .definition_model import DefinitionRef, ViewSurface
from .resource_registry import MAX_RESOURCE_BATCH
from .types import ResourceId, require_non_empty_string, require_non_negative_int


class ViewBindingTargetKind(StrEnum):
    DOMAIN = "domain"
    TOPIC_TEMPLATE = "topic_template"


@dataclass(frozen=True, slots=True)
class ViewBindingKey:
    target_resource_id: ResourceId
    surface: ViewSurface

    def __post_init__(self) -> None:
        require_non_empty_string(self.target_resource_id, "target_resource_id")
        if not isinstance(self.surface, ViewSurface):
            raise ValueError("surface must be a ViewSurface")


@dataclass(frozen=True, slots=True)
class ViewBindingSnapshot:
    key: ViewBindingKey
    target_kind: ViewBindingTargetKind
    view_ref: DefinitionRef
    binding_version: int

    def __post_init__(self) -> None:
        if not isinstance(self.key, ViewBindingKey):
            raise ValueError("key must be a ViewBindingKey")
        if not isinstance(self.target_kind, ViewBindingTargetKind):
            raise ValueError("target_kind must be a ViewBindingTargetKind")
        if not isinstance(self.view_ref, DefinitionRef):
            raise ValueError("view_ref must be a DefinitionRef")
        require_non_negative_int(self.binding_version, "binding_version")


@dataclass(frozen=True, slots=True)
class ViewBindingQuery:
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
            require_non_empty_string(resource_id, "target_resource_ids item")
        if len(set(self.target_resource_ids)) != len(self.target_resource_ids):
            raise ValueError("target_resource_ids must not contain duplicates")
        if self.surface is not None and not isinstance(self.surface, ViewSurface):
            raise ValueError("surface must be a ViewSurface or None")


@dataclass(frozen=True, slots=True)
class SetViewBinding:
    key: ViewBindingKey
    target_kind: ViewBindingTargetKind
    view_ref: DefinitionRef
    expected_binding_version: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.key, ViewBindingKey):
            raise ValueError("key must be a ViewBindingKey")
        if not isinstance(self.target_kind, ViewBindingTargetKind):
            raise ValueError("target_kind must be a ViewBindingTargetKind")
        if not isinstance(self.view_ref, DefinitionRef):
            raise ValueError("view_ref must be a DefinitionRef")
        if self.expected_binding_version is not None:
            require_non_negative_int(self.expected_binding_version, "expected_binding_version")


@dataclass(frozen=True, slots=True)
class RemoveViewBinding:
    key: ViewBindingKey
    expected_binding_version: int

    def __post_init__(self) -> None:
        if not isinstance(self.key, ViewBindingKey):
            raise ValueError("key must be a ViewBindingKey")
        require_non_negative_int(self.expected_binding_version, "expected_binding_version")


class ViewBindingWriteStatus(StrEnum):
    SET = "set"
    REMOVED = "removed"
    NOT_FOUND = "not_found"
    VERSION_CONFLICT = "version_conflict"
    INVALID_TARGET = "invalid_target"
    VIEW_NOT_FOUND = "view_not_found"


@dataclass(frozen=True, slots=True)
class ViewBindingWriteOutcome:
    key: ViewBindingKey
    status: ViewBindingWriteStatus
    snapshot: ViewBindingSnapshot | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.key, ViewBindingKey):
            raise ValueError("key must be a ViewBindingKey")
        if not isinstance(self.status, ViewBindingWriteStatus):
            raise ValueError("status must be a ViewBindingWriteStatus")
        if self.snapshot is not None and self.snapshot.key != self.key:
            raise ValueError("snapshot must match key")


class ViewBindingCatalog(Protocol):
    async def find_view_bindings(
        self, query: ViewBindingQuery
    ) -> tuple[ViewBindingSnapshot, ...]: ...


class ViewBindingCommands(Protocol):
    async def set_view_binding(self, command: SetViewBinding) -> ViewBindingWriteOutcome: ...

    async def remove_view_binding(self, command: RemoveViewBinding) -> ViewBindingWriteOutcome: ...
