"""Authoritative exact Resource addressing before eventual search projections."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from .resource_registry import MAX_RESOURCE_PAGE
from .types import (
    RESOURCE_TYPES,
    ResourceId,
    ResourceStatus,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)


class ExactResourceMatchKind(StrEnum):
    """Why an authoritative Resource matched the normalized query."""

    RESOURCE_ID = "resource_id"
    NAME = "name"


@dataclass(frozen=True, slots=True)
class ExactResourceLookupRequest:
    query: str
    resource_types: frozenset[ResourceType] = field(default_factory=frozenset)
    statuses: frozenset[ResourceStatus] = field(default_factory=frozenset)
    candidate_resource_ids: frozenset[ResourceId] | None = None
    limit: int = 20

    def __post_init__(self) -> None:
        require_non_empty_string(self.query, "query")
        if self.query != self.query.strip():
            raise ValueError("query must be normalized before exact lookup")
        if not isinstance(self.resource_types, frozenset) or any(
            resource_type not in RESOURCE_TYPES for resource_type in self.resource_types
        ):
            raise ValueError("resource_types contains an unknown concrete Resource type")
        if not isinstance(self.statuses, frozenset):
            raise ValueError("statuses must be a frozenset")
        for status in self.statuses:
            require_non_empty_string(status, "statuses item")
        if self.candidate_resource_ids is not None:
            if not isinstance(self.candidate_resource_ids, frozenset):
                raise ValueError("candidate_resource_ids must be a frozenset or None")
            for resource_id in self.candidate_resource_ids:
                require_non_empty_string(resource_id, "candidate_resource_ids item")
        require_positive_int(self.limit, "limit")
        if self.limit > MAX_RESOURCE_PAGE:
            raise ValueError(f"limit must not exceed {MAX_RESOURCE_PAGE}")


@dataclass(frozen=True, slots=True)
class ExactResourceMatch:
    resource_id: ResourceId
    match_kind: ExactResourceMatchKind
    source_version: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if not isinstance(self.match_kind, ExactResourceMatchKind):
            raise ValueError("match_kind must be an ExactResourceMatchKind")
        require_non_negative_int(self.source_version, "source_version")


class ResourceExactLookup(Protocol):
    """Find exact identity/name matches from the authoritative Resource store."""

    async def find_exact_resources(
        self,
        request: ExactResourceLookupRequest,
    ) -> tuple[ExactResourceMatch, ...]: ...
