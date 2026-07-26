"""Transactional change-feed contract for rebuilding external projections."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import NewType, Protocol

from .types import (
    RESOURCE_TYPES,
    ResourceId,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)

ResourceChangeHandle = NewType("ResourceChangeHandle", str)
MAX_CHANGE_CLAIM = 500


class ResourceChangeKind(StrEnum):
    UPSERT = "upsert"
    CLEAR = "clear"


@dataclass(frozen=True, slots=True)
class ResourceChange:
    """A notification, not a second authoritative copy of Resource content."""

    handle: ResourceChangeHandle
    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int
    kind: ResourceChangeKind

    def __post_init__(self) -> None:
        require_non_empty_string(self.handle, "handle")
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_non_negative_int(self.source_version, "source_version")
        if not isinstance(self.kind, ResourceChangeKind):
            raise ValueError("kind must be a ResourceChangeKind")


@dataclass(frozen=True, slots=True)
class ResourceChangeClaim:
    consumer: str
    limit: int = 100
    lease_seconds: int = 60

    def __post_init__(self) -> None:
        require_non_empty_string(self.consumer, "consumer")
        require_positive_int(self.limit, "limit")
        if self.limit > MAX_CHANGE_CLAIM:
            raise ValueError(f"limit must not exceed {MAX_CHANGE_CLAIM}")
        require_positive_int(self.lease_seconds, "lease_seconds")
        if self.lease_seconds > 3600:
            raise ValueError("lease_seconds must not exceed 3600")


@dataclass(frozen=True, slots=True)
class ClaimedResourceChanges:
    claim_token: str | None
    items: tuple[ResourceChange, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, ResourceChange) for item in self.items
        ):
            raise ValueError("items must contain only ResourceChange values")
        if len(self.items) > MAX_CHANGE_CLAIM:
            raise ValueError(f"items must not contain more than {MAX_CHANGE_CLAIM} values")
        if self.items and self.claim_token is None:
            raise ValueError("a non-empty claim requires claim_token")
        if not self.items and self.claim_token is not None:
            raise ValueError("an empty claim must not carry claim_token")
        if self.claim_token is not None:
            require_non_empty_string(self.claim_token, "claim_token")


@dataclass(frozen=True, slots=True)
class ResolveResourceChanges:
    claim_token: str
    handles: tuple[ResourceChangeHandle, ...]

    def __post_init__(self) -> None:
        require_non_empty_string(self.claim_token, "claim_token")
        if not isinstance(self.handles, tuple) or not self.handles:
            raise ValueError("handles must be a non-empty tuple")
        if len(self.handles) > MAX_CHANGE_CLAIM:
            raise ValueError(f"handles must not contain more than {MAX_CHANGE_CLAIM} values")
        for handle in self.handles:
            require_non_empty_string(handle, "handles item")
        if len(set(self.handles)) != len(self.handles):
            raise ValueError("handles must not contain duplicates")


@dataclass(frozen=True, slots=True)
class FailResourceChanges:
    resolution: ResolveResourceChanges
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.resolution, ResolveResourceChanges):
            raise ValueError("resolution must be ResolveResourceChanges")
        require_non_empty_string(self.reason, "reason")


class ResourceChangeFeed(Protocol):
    """Lease and acknowledge changes written with authoritative transactions."""

    async def claim_changes(self, claim: ResourceChangeClaim) -> ClaimedResourceChanges: ...

    async def complete_changes(self, resolution: ResolveResourceChanges) -> None: ...

    async def fail_changes(self, failure: FailResourceChanges) -> None: ...
