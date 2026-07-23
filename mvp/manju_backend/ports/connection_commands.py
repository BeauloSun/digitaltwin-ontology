"""Fixed command contract for PostgreSQL-authoritative Domain Connections."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, Protocol

from .connection_graph import ConnectionKey
from .types import (
    DOMAIN_RESOURCE_TYPES,
    ProvenanceRef,
    ResourceId,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
)

# These platform-owned ConnectionType Resources give the two recursive Domain
# hierarchies one graph meaning. PostgreSQL may retain parent columns as a compact
# routing/read projection, but graph traversal always observes these Connections.
PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID = ResourceId(
    "manju.system.connection.project_contains_project"
)
TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID = ResourceId(
    "manju.system.connection.topic_contains_topic"
)
SYSTEM_HIERARCHY_CONNECTION_TYPE_RESOURCE_IDS: Final = frozenset(
    {
        PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
        TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    }
)


@dataclass(frozen=True, slots=True)
class ConnectionEndpoint:
    """Authoritatively validated Domain identity used to establish a graph stub.

    A Domain endpoint is deliberately independent from its Search Card. Connection
    commands may therefore create the lightweight ``Resource:Domain`` node before
    lexical or semantic projection work has completed.
    """

    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if self.resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ValueError("resource_type must be a Domain Resource type")
        require_non_negative_int(self.source_version, "source_version")


@dataclass(frozen=True, slots=True)
class ConnectionWrite:
    """A structural Connection and the evidence references supporting it."""

    key: ConnectionKey
    source: ConnectionEndpoint
    target: ConnectionEndpoint
    provenance_refs: tuple[ProvenanceRef, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.key, ConnectionKey):
            raise ValueError("key must be a ConnectionKey")
        if not isinstance(self.source, ConnectionEndpoint):
            raise ValueError("source must be a ConnectionEndpoint")
        if not isinstance(self.target, ConnectionEndpoint):
            raise ValueError("target must be a ConnectionEndpoint")
        if self.source.resource_id != self.key.source_resource_id:
            raise ValueError("source must match key.source_resource_id")
        if self.target.resource_id != self.key.target_resource_id:
            raise ValueError("target must match key.target_resource_id")
        if not isinstance(self.provenance_refs, tuple):
            raise ValueError("provenance_refs must be a tuple")
        if len(set(self.provenance_refs)) != len(self.provenance_refs):
            raise ValueError("provenance_refs must not contain duplicates")
        if any(not isinstance(reference, ProvenanceRef) for reference in self.provenance_refs):
            raise ValueError("provenance_refs items must be ProvenanceRef values")


class ConnectionWriteStatus(StrEnum):
    CREATED = "created"
    ALREADY_EXISTS = "already_exists"


class ConnectionRemoveStatus(StrEnum):
    REMOVED = "removed"
    NOT_FOUND = "not_found"


class ConnectionReplaceStatus(StrEnum):
    REPLACED = "replaced"
    UNCHANGED = "unchanged"
    NOT_FOUND = "not_found"


@dataclass(frozen=True, slots=True)
class ConnectionWriteOutcome:
    key: ConnectionKey
    status: ConnectionWriteStatus

    def __post_init__(self) -> None:
        if not isinstance(self.key, ConnectionKey):
            raise ValueError("key must be a ConnectionKey")
        if not isinstance(self.status, ConnectionWriteStatus):
            raise ValueError("status must be a ConnectionWriteStatus")


@dataclass(frozen=True, slots=True)
class ConnectionRemoveOutcome:
    key: ConnectionKey
    status: ConnectionRemoveStatus

    def __post_init__(self) -> None:
        if not isinstance(self.key, ConnectionKey):
            raise ValueError("key must be a ConnectionKey")
        if not isinstance(self.status, ConnectionRemoveStatus):
            raise ValueError("status must be a ConnectionRemoveStatus")


@dataclass(frozen=True, slots=True)
class ConnectionReplacement:
    """Replace one structural identity with another in one graph transaction."""

    current_key: ConnectionKey
    replacement_key: ConnectionKey
    replacement_source: ConnectionEndpoint
    replacement_target: ConnectionEndpoint

    def __post_init__(self) -> None:
        if not isinstance(self.current_key, ConnectionKey):
            raise ValueError("current_key must be a ConnectionKey")
        if not isinstance(self.replacement_key, ConnectionKey):
            raise ValueError("replacement_key must be a ConnectionKey")
        if not isinstance(self.replacement_source, ConnectionEndpoint):
            raise ValueError("replacement_source must be a ConnectionEndpoint")
        if not isinstance(self.replacement_target, ConnectionEndpoint):
            raise ValueError("replacement_target must be a ConnectionEndpoint")
        if self.replacement_source.resource_id != self.replacement_key.source_resource_id:
            raise ValueError("replacement_source must match replacement_key")
        if self.replacement_target.resource_id != self.replacement_key.target_resource_id:
            raise ValueError("replacement_target must match replacement_key")


@dataclass(frozen=True, slots=True)
class ConnectionReplaceOutcome:
    current_key: ConnectionKey
    replacement_key: ConnectionKey
    status: ConnectionReplaceStatus

    def __post_init__(self) -> None:
        if not isinstance(self.current_key, ConnectionKey):
            raise ValueError("current_key must be a ConnectionKey")
        if not isinstance(self.replacement_key, ConnectionKey):
            raise ValueError("replacement_key must be a ConnectionKey")
        if not isinstance(self.status, ConnectionReplaceStatus):
            raise ValueError("status must be a ConnectionReplaceStatus")


class ConnectionCommands(Protocol):
    """Persist validated Connection facts without exposing general graph CRUD."""

    async def ensure_connections(
        self,
        connections: tuple[ConnectionWrite, ...],
    ) -> tuple[ConnectionWriteOutcome, ...]: ...

    async def remove_connections(
        self,
        keys: tuple[ConnectionKey, ...],
    ) -> tuple[ConnectionRemoveOutcome, ...]: ...

    async def replace_connection(
        self,
        replacement: ConnectionReplacement,
    ) -> ConnectionReplaceOutcome: ...
