"""Capability contract for permission-staged Connection Graph reads."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from .types import (
    DOMAIN_RESOURCE_TYPES,
    ProvenanceRef,
    ResourceId,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)


class Direction(StrEnum):
    """Direction relative to every frontier Domain."""

    OUTBOUND = "outbound"
    INBOUND = "inbound"
    BOTH = "both"


@dataclass(frozen=True, slots=True)
class ConnectionKey:
    """The complete structural identity of a Connection."""

    source_resource_id: ResourceId
    connection_type_resource_id: ResourceId
    target_resource_id: ResourceId

    def __post_init__(self) -> None:
        require_non_empty_string(self.source_resource_id, "source_resource_id")
        require_non_empty_string(
            self.connection_type_resource_id,
            "connection_type_resource_id",
        )
        require_non_empty_string(self.target_resource_id, "target_resource_id")


@dataclass(frozen=True, slots=True)
class NeighborQuery:
    """Discover one-hop structural keys before authorizing newly found endpoints."""

    frontier_resource_ids: tuple[ResourceId, ...]
    direction: Direction = Direction.BOTH
    connection_type_resource_ids: frozenset[ResourceId] | None = None
    limit_per_seed: int = 50
    total_limit: int = 500

    def __post_init__(self) -> None:
        if not isinstance(self.frontier_resource_ids, tuple) or not self.frontier_resource_ids:
            raise ValueError("frontier_resource_ids must be a non-empty tuple")
        if len(set(self.frontier_resource_ids)) != len(self.frontier_resource_ids):
            raise ValueError("frontier_resource_ids must not contain duplicates")
        for resource_id in self.frontier_resource_ids:
            require_non_empty_string(resource_id, "frontier_resource_ids item")
        if not isinstance(self.direction, Direction):
            raise ValueError("direction must be a Direction")
        if self.connection_type_resource_ids is not None:
            if not isinstance(self.connection_type_resource_ids, frozenset):
                raise ValueError("connection_type_resource_ids must be a frozenset or None")
            for resource_id in self.connection_type_resource_ids:
                require_non_empty_string(resource_id, "connection_type_resource_ids item")
        require_positive_int(self.limit_per_seed, "limit_per_seed")
        require_positive_int(self.total_limit, "total_limit")


@dataclass(frozen=True, slots=True)
class DomainGraphContext:
    """An endpoint-authorized Domain projection plus Summary provenance.

    Endpoint authorization does not automatically authorize every input used to
    produce a Summary.  The Retrieval Gateway must check every ``provenance_ref``
    before placing that Summary in an Evidence Pack or AI context.
    """

    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int
    semantic_card_version: int | None = None
    summary: str | None = None
    owning_topic_resource_id: ResourceId | None = None
    provenance_refs: tuple[ProvenanceRef, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ValueError("graph context requires a Domain resource_type")
        require_non_negative_int(self.source_version, "source_version")
        if self.semantic_card_version is not None:
            require_positive_int(self.semantic_card_version, "semantic_card_version")
        if self.summary is not None:
            require_non_empty_string(self.summary, "summary")
            if self.semantic_card_version is None:
                raise ValueError("a projected Summary requires semantic_card_version")
        if self.owning_topic_resource_id is not None:
            require_non_empty_string(
                self.owning_topic_resource_id,
                "owning_topic_resource_id",
            )
        _validate_provenance_refs(self.provenance_refs)


@dataclass(frozen=True, slots=True)
class ConnectionGraphContext:
    """An endpoint-authorized Connection plus evidence awaiting source ACL checks."""

    key: ConnectionKey
    provenance_refs: tuple[ProvenanceRef, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.key, ConnectionKey):
            raise ValueError("key must be a ConnectionKey")
        _validate_provenance_refs(self.provenance_refs)


@dataclass(frozen=True, slots=True)
class AuthorizedGraphContextRequest:
    """Request content only after the backend has authorized every Domain.

    Requiring every requested edge endpoint in ``authorized_domain_resource_ids``
    prevents a graph adapter from accidentally returning a neighbor's Summary
    before the application layer has checked that neighbor's current ACL.
    """

    authorized_domain_resource_ids: frozenset[ResourceId]
    connection_keys: tuple[ConnectionKey, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.authorized_domain_resource_ids, frozenset):
            raise ValueError("authorized_domain_resource_ids must be a frozenset")
        if not self.authorized_domain_resource_ids:
            raise ValueError("authorized_domain_resource_ids must not be empty")
        for resource_id in self.authorized_domain_resource_ids:
            require_non_empty_string(resource_id, "authorized_domain_resource_ids item")
        if not isinstance(self.connection_keys, tuple):
            raise ValueError("connection_keys must be a tuple")
        if len(set(self.connection_keys)) != len(self.connection_keys):
            raise ValueError("connection_keys must not contain duplicates")
        for key in self.connection_keys:
            if not isinstance(key, ConnectionKey):
                raise ValueError("connection_keys items must be ConnectionKey values")
            if (
                key.source_resource_id not in self.authorized_domain_resource_ids
                or key.target_resource_id not in self.authorized_domain_resource_ids
            ):
                raise ValueError("every Connection endpoint must already be authorized")


@dataclass(frozen=True, slots=True)
class GraphContext:
    """A coherent endpoint-authorized subgraph awaiting provenance ACL checks."""

    domains: tuple[DomainGraphContext, ...]
    connections: tuple[ConnectionGraphContext, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.domains, tuple):
            raise ValueError("domains must be a tuple")
        if not isinstance(self.connections, tuple):
            raise ValueError("connections must be a tuple")
        if any(not isinstance(domain, DomainGraphContext) for domain in self.domains):
            raise ValueError("domains items must be DomainGraphContext values")
        if any(
            not isinstance(connection, ConnectionGraphContext) for connection in self.connections
        ):
            raise ValueError("connections items must be ConnectionGraphContext values")
        resource_ids = {domain.resource_id for domain in self.domains}
        if len(resource_ids) != len(self.domains):
            raise ValueError("domains must not contain duplicate resource IDs")
        keys = {connection.key for connection in self.connections}
        if len(keys) != len(self.connections):
            raise ValueError("connections must not contain duplicate keys")
        for connection in self.connections:
            if (
                connection.key.source_resource_id not in resource_ids
                or connection.key.target_resource_id not in resource_ids
            ):
                raise ValueError("every Connection endpoint must be included in domains")


class ConnectionGraph(Protocol):
    """Read endpoint-authorized graph candidates; provenance is checked afterward."""

    async def find_neighbors(self, request: NeighborQuery) -> tuple[ConnectionKey, ...]: ...

    async def read_context(self, request: AuthorizedGraphContextRequest) -> GraphContext: ...


def _validate_provenance_refs(provenance_refs: tuple[ProvenanceRef, ...]) -> None:
    if not isinstance(provenance_refs, tuple):
        raise ValueError("provenance_refs must be a tuple")
    if len(set(provenance_refs)) != len(provenance_refs):
        raise ValueError("provenance_refs must not contain duplicates")
    if any(not isinstance(reference, ProvenanceRef) for reference in provenance_refs):
        raise ValueError("provenance_refs items must be ProvenanceRef values")
