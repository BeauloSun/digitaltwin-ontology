"""Authoritative, storage-neutral Resource registry reads."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .types import (
    RESOURCE_TYPES,
    ResourceId,
    ResourceStatus,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)

MAX_RESOURCE_BATCH = 500
MAX_RESOURCE_PAGE = 200


@dataclass(frozen=True, slots=True)
class ResourceSnapshot:
    """Fields that are authoritative and common to every Resource."""

    resource_id: ResourceId
    resource_type: ResourceType
    name: str
    description: str
    status: ResourceStatus
    source_version: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_non_empty_string(self.name, "name")
        if not isinstance(self.description, str):
            raise ValueError("description must be a string")
        require_non_empty_string(self.status, "status")
        require_non_negative_int(self.source_version, "source_version")


@dataclass(frozen=True, slots=True)
class ResourceListRequest:
    """A bounded registry scan; ``cursor`` is an opaque backend value."""

    resource_types: frozenset[ResourceType] = field(default_factory=frozenset)
    statuses: frozenset[ResourceStatus] = field(default_factory=frozenset)
    cursor: str | None = None
    limit: int = 50

    def __post_init__(self) -> None:
        if not isinstance(self.resource_types, frozenset):
            raise ValueError("resource_types must be a frozenset")
        if any(resource_type not in RESOURCE_TYPES for resource_type in self.resource_types):
            raise ValueError("resource_types contains an unknown concrete Resource type")
        if not isinstance(self.statuses, frozenset):
            raise ValueError("statuses must be a frozenset")
        for status in self.statuses:
            require_non_empty_string(status, "statuses item")
        if self.cursor is not None:
            require_non_empty_string(self.cursor, "cursor")
        require_positive_int(self.limit, "limit")
        if self.limit > MAX_RESOURCE_PAGE:
            raise ValueError(f"limit must not exceed {MAX_RESOURCE_PAGE}")


@dataclass(frozen=True, slots=True)
class ResourcePage:
    items: tuple[ResourceSnapshot, ...]
    next_cursor: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple):
            raise ValueError("items must be a tuple")
        if len(self.items) > MAX_RESOURCE_PAGE:
            raise ValueError(f"items must not contain more than {MAX_RESOURCE_PAGE} values")
        if any(not isinstance(item, ResourceSnapshot) for item in self.items):
            raise ValueError("items must contain only ResourceSnapshot values")
        if self.next_cursor is not None:
            require_non_empty_string(self.next_cursor, "next_cursor")


class ResourceRegistry(Protocol):
    """Read authoritative Resource identity without exposing persistence routing."""

    async def get_resources(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[ResourceSnapshot, ...]: ...

    async def list_resources(self, request: ResourceListRequest) -> ResourcePage: ...


def validate_resource_id_batch(resource_ids: tuple[ResourceId, ...]) -> None:
    """Shared validation for bounded authoritative Resource reads."""

    if not isinstance(resource_ids, tuple) or not resource_ids:
        raise ValueError("resource_ids must be a non-empty tuple")
    if len(resource_ids) > MAX_RESOURCE_BATCH:
        raise ValueError(f"resource_ids must not contain more than {MAX_RESOURCE_BATCH} values")
    for resource_id in resource_ids:
        require_non_empty_string(resource_id, "resource_ids item")
    if len(set(resource_ids)) != len(resource_ids):
        raise ValueError("resource_ids must not contain duplicates")
