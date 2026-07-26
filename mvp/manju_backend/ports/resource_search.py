"""Capability contract for addressing Resources through hybrid search."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

from .types import (
    DOMAIN_RESOURCE_TYPES,
    RESOURCE_TYPES,
    ResourceId,
    ResourceStatus,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)


@dataclass(frozen=True, slots=True)
class ResourceSearchScopeRequest:
    """Describe a graph-native one-hop search space around one authoritative Domain.

    Adapters apply this descriptor inside ranking queries.  It is intentionally
    not resolved into an application-layer set of every member Resource ID.
    """

    root_resource_id: ResourceId
    root_resource_type: ResourceType

    def __post_init__(self) -> None:
        require_non_empty_string(self.root_resource_id, "root_resource_id")
        if self.root_resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ValueError("root_resource_type must be a Domain Resource type")


@dataclass(frozen=True, slots=True)
class ResourceSearchRequest:
    """A storage-neutral lexical, semantic, or hybrid Resource query.

    Empty ``resource_types`` and ``statuses`` mean that the corresponding
    backend-owned scope is unrestricted.  ``scope=None`` means that no graph
    context is requested.  ``candidate_resource_ids=None`` also means
    unrestricted, while an empty candidate set intentionally matches nothing.
    A graph scope and a caller-supplied candidate set are alternative ways to
    constrain retrieval; neither is an ACL decision.
    """

    text: str | None = None
    embedding: tuple[float, ...] | None = None
    embedding_model: str | None = None
    resource_types: frozenset[ResourceType] = field(default_factory=frozenset)
    statuses: frozenset[ResourceStatus] = field(default_factory=frozenset)
    scope: ResourceSearchScopeRequest | None = None
    candidate_resource_ids: frozenset[ResourceId] | None = None
    limit: int = 20

    def __post_init__(self) -> None:
        if self.text is None and self.embedding is None:
            raise ValueError("text or embedding must be provided")
        if self.text is not None:
            require_non_empty_string(self.text, "text")
        if self.embedding is not None:
            if not isinstance(self.embedding, tuple) or not self.embedding:
                raise ValueError("embedding must be a non-empty tuple")
            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in self.embedding
            ):
                raise ValueError("embedding values must be finite numbers")
            if self.embedding_model is None:
                raise ValueError("embedding_model is required with embedding")
        if self.embedding_model is not None:
            require_non_empty_string(self.embedding_model, "embedding_model")
        if not isinstance(self.resource_types, frozenset):
            raise ValueError("resource_types must be a frozenset")
        for resource_type in self.resource_types:
            require_non_empty_string(resource_type, "resource_types item")
            if resource_type not in RESOURCE_TYPES:
                raise ValueError(f"unknown concrete resource_type: {resource_type!r}")
        if not isinstance(self.statuses, frozenset):
            raise ValueError("statuses must be a frozenset")
        for status in self.statuses:
            require_non_empty_string(status, "statuses item")
        if self.scope is not None and not isinstance(self.scope, ResourceSearchScopeRequest):
            raise ValueError("scope must be a ResourceSearchScopeRequest or None")
        if self.candidate_resource_ids is not None:
            if not isinstance(self.candidate_resource_ids, frozenset):
                raise ValueError("candidate_resource_ids must be a frozenset or None")
            for resource_id in self.candidate_resource_ids:
                require_non_empty_string(resource_id, "candidate_resource_ids item")
        if self.scope is not None and self.candidate_resource_ids is not None:
            raise ValueError("scope and candidate_resource_ids cannot be combined")
        require_positive_int(self.limit, "limit")


@dataclass(frozen=True, slots=True)
class ScopedExactResourceSearchRequest:
    """Find projected exact candidates inside a graph-native Domain scope.

    The result is deliberately only a candidate address.  PostgreSQL remains
    authoritative for the Resource name, status, type, and source version.
    """

    query: str
    scope: ResourceSearchScopeRequest
    resource_types: frozenset[ResourceType] = field(default_factory=frozenset)
    statuses: frozenset[ResourceStatus] = field(default_factory=frozenset)
    limit: int = 20

    def __post_init__(self) -> None:
        require_non_empty_string(self.query, "query")
        if self.query != self.query.strip():
            raise ValueError("query must be normalized before exact search")
        if not isinstance(self.scope, ResourceSearchScopeRequest):
            raise ValueError("scope must be a ResourceSearchScopeRequest")
        if not isinstance(self.resource_types, frozenset):
            raise ValueError("resource_types must be a frozenset")
        for resource_type in self.resource_types:
            require_non_empty_string(resource_type, "resource_types item")
            if resource_type not in RESOURCE_TYPES:
                raise ValueError(f"unknown concrete resource_type: {resource_type!r}")
        if not isinstance(self.statuses, frozenset):
            raise ValueError("statuses must be a frozenset")
        for status in self.statuses:
            require_non_empty_string(status, "statuses item")
        require_positive_int(self.limit, "limit")


@dataclass(frozen=True, slots=True)
class ResourceSearchHit:
    """One projected result, including the Card epoch that produced its rank."""

    resource_id: ResourceId
    resource_type: ResourceType
    rank: int
    source_version: int
    semantic_card_version: int
    lexical_rank: int | None = None
    semantic_rank: int | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_positive_int(self.rank, "rank")
        require_non_negative_int(self.source_version, "source_version")
        require_positive_int(self.semantic_card_version, "semantic_card_version")
        if self.lexical_rank is not None:
            require_positive_int(self.lexical_rank, "lexical_rank")
        if self.semantic_rank is not None:
            require_positive_int(self.semantic_rank, "semantic_rank")


class ResourceSearch(Protocol):
    """Find Resource candidates; callers still perform authoritative ACL checks."""

    async def find_scoped_exact_resource_ids(
        self,
        request: ScopedExactResourceSearchRequest,
    ) -> tuple[ResourceId, ...]: ...

    async def search(self, request: ResourceSearchRequest) -> tuple[ResourceSearchHit, ...]: ...
