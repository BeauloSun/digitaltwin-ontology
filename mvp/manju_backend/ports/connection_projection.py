"""Transactional change-feed contract for projecting authoritative Connections."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import NewType, Protocol

from .connection_commands import ConnectionWrite
from .types import require_non_empty_string, require_positive_int

ConnectionProjectionHandle = NewType("ConnectionProjectionHandle", str)
MAX_CONNECTION_PROJECTION_CLAIM = 500


class ConnectionAuthorityState(StrEnum):
    ACTIVE = "active"
    DELETED = "deleted"


@dataclass(frozen=True, slots=True)
class ConnectionProjectionChange:
    """The latest authoritative state observed for one queued Connection key.

    Outbox rows are only invalidation signals.  A feed implementation must hydrate
    ``current`` and ``state`` from the authoritative Connection row when the
    change is claimed, rather than replaying possibly stale event payload.
    """

    handle: ConnectionProjectionHandle
    authority_revision: int
    state: ConnectionAuthorityState
    current: ConnectionWrite

    def __post_init__(self) -> None:
        require_non_empty_string(self.handle, "handle")
        require_positive_int(self.authority_revision, "authority_revision")
        if not isinstance(self.state, ConnectionAuthorityState):
            raise ValueError("state must be a ConnectionAuthorityState")
        if not isinstance(self.current, ConnectionWrite):
            raise ValueError("current must be a ConnectionWrite")


@dataclass(frozen=True, slots=True)
class ConnectionProjectionClaim:
    consumer: str
    limit: int = 100
    lease_seconds: int = 60

    def __post_init__(self) -> None:
        require_non_empty_string(self.consumer, "consumer")
        require_positive_int(self.limit, "limit")
        if self.limit > MAX_CONNECTION_PROJECTION_CLAIM:
            raise ValueError(
                f"limit must not exceed {MAX_CONNECTION_PROJECTION_CLAIM}"
            )
        require_positive_int(self.lease_seconds, "lease_seconds")
        if self.lease_seconds > 3_600:
            raise ValueError("lease_seconds must not exceed 3600")


@dataclass(frozen=True, slots=True)
class ClaimedConnectionProjectionChanges:
    claim_token: str | None
    items: tuple[ConnectionProjectionChange, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, ConnectionProjectionChange) for item in self.items
        ):
            raise ValueError("items must contain only ConnectionProjectionChange values")
        if len(self.items) > MAX_CONNECTION_PROJECTION_CLAIM:
            raise ValueError(
                "items must not contain more than "
                f"{MAX_CONNECTION_PROJECTION_CLAIM} values"
            )
        if self.items and self.claim_token is None:
            raise ValueError("a non-empty claim requires claim_token")
        if not self.items and self.claim_token is not None:
            raise ValueError("an empty claim must not carry claim_token")
        if self.claim_token is not None:
            require_non_empty_string(self.claim_token, "claim_token")
        keys = tuple(item.current.key for item in self.items)
        if len(set(keys)) != len(keys):
            raise ValueError("a claim must not contain duplicate Connection keys")


@dataclass(frozen=True, slots=True)
class ResolveConnectionProjectionChanges:
    claim_token: str
    handles: tuple[ConnectionProjectionHandle, ...]

    def __post_init__(self) -> None:
        require_non_empty_string(self.claim_token, "claim_token")
        if not isinstance(self.handles, tuple) or not self.handles:
            raise ValueError("handles must be a non-empty tuple")
        if len(self.handles) > MAX_CONNECTION_PROJECTION_CLAIM:
            raise ValueError(
                "handles must not contain more than "
                f"{MAX_CONNECTION_PROJECTION_CLAIM} values"
            )
        for handle in self.handles:
            require_non_empty_string(handle, "handles item")
        if len(set(self.handles)) != len(self.handles):
            raise ValueError("handles must not contain duplicates")


@dataclass(frozen=True, slots=True)
class FailConnectionProjectionChanges:
    resolution: ResolveConnectionProjectionChanges
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.resolution, ResolveConnectionProjectionChanges):
            raise ValueError("resolution must be ResolveConnectionProjectionChanges")
        require_non_empty_string(self.reason, "reason")


class ConnectionProjectionChangeFeed(Protocol):
    """Lease and acknowledge Connection changes committed with the authority."""

    async def claim_changes(
        self,
        claim: ConnectionProjectionClaim,
    ) -> ClaimedConnectionProjectionChanges: ...

    async def complete_changes(
        self,
        resolution: ResolveConnectionProjectionChanges,
    ) -> None: ...

    async def fail_changes(
        self,
        failure: FailConnectionProjectionChanges,
    ) -> None: ...


class ConnectionProjectionWriter(Protocol):
    """Converge one batch without allowing an older authority revision to win."""

    async def project_connections(
        self,
        changes: tuple[ConnectionProjectionChange, ...],
    ) -> None: ...
