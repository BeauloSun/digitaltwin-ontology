"""Project PostgreSQL-authoritative Connections into the native graph store."""

from __future__ import annotations

from dataclasses import dataclass

from manju_backend.ports.connection_projection import (
    ClaimedConnectionProjectionChanges,
    ConnectionProjectionChangeFeed,
    ConnectionProjectionClaim,
    ConnectionProjectionWriter,
    FailConnectionProjectionChanges,
    ResolveConnectionProjectionChanges,
)


class ConnectionProjectionBatchError(RuntimeError):
    """Raised after a claimed batch has been returned to the retry queue."""

    def __init__(self, claimed_count: int, reason: str) -> None:
        if claimed_count <= 0:
            raise ValueError("claimed_count must be positive")
        if not reason:
            raise ValueError("reason must not be empty")
        self.claimed_count = claimed_count
        self.reason = reason
        super().__init__(f"Connection projection batch failed ({reason})")


@dataclass(frozen=True, slots=True)
class ConnectionProjectionBatchResult:
    claimed_count: int
    projected_connection_count: int

    def __post_init__(self) -> None:
        _validate_counts(self.claimed_count, self.projected_connection_count)

    @property
    def empty(self) -> bool:
        return self.claimed_count == 0


@dataclass(frozen=True, slots=True)
class ConnectionProjectionDrainResult:
    batch_count: int
    claimed_count: int
    projected_connection_count: int
    reached_empty: bool

    def __post_init__(self) -> None:
        if self.batch_count < 0:
            raise ValueError("batch_count must not be negative")
        _validate_counts(self.claimed_count, self.projected_connection_count)
        if not isinstance(self.reached_empty, bool):
            raise ValueError("reached_empty must be a boolean")


class ConnectionProjectionWorker:
    """Reconcile current authority; outbox events are ordered invalidations."""

    def __init__(
        self,
        *,
        change_feed: ConnectionProjectionChangeFeed,
        projection_writer: ConnectionProjectionWriter,
        consumer: str = "neo4j-connection-projector",
        batch_size: int = 100,
        lease_seconds: int = 60,
    ) -> None:
        ConnectionProjectionClaim(
            consumer=consumer,
            limit=batch_size,
            lease_seconds=lease_seconds,
        )
        self._change_feed = change_feed
        self._projection_writer = projection_writer
        self._consumer = consumer
        self._batch_size = batch_size
        self._lease_seconds = lease_seconds

    async def process_once(self) -> ConnectionProjectionBatchResult:
        claim = await self._change_feed.claim_changes(
            ConnectionProjectionClaim(
                consumer=self._consumer,
                limit=self._batch_size,
                lease_seconds=self._lease_seconds,
            )
        )
        if not claim.items:
            return ConnectionProjectionBatchResult(0, 0)

        resolution = _resolution(claim)
        try:
            await self._projection_writer.project_connections(claim.items)
        except Exception as error:
            reason = type(error).__name__
            await self._change_feed.fail_changes(
                FailConnectionProjectionChanges(
                    resolution=resolution,
                    reason=f"connection_projection_failed:{reason}",
                )
            )
            raise ConnectionProjectionBatchError(len(claim.items), reason) from error

        await self._change_feed.complete_changes(resolution)
        return ConnectionProjectionBatchResult(
            claimed_count=len(claim.items),
            projected_connection_count=len(claim.items),
        )

    async def drain(
        self,
        *,
        max_batches: int | None = None,
    ) -> ConnectionProjectionDrainResult:
        if max_batches is not None and (
            isinstance(max_batches, bool)
            or not isinstance(max_batches, int)
            or max_batches <= 0
        ):
            raise ValueError("max_batches must be a positive integer or None")

        batch_count = 0
        claimed_count = 0
        projected_count = 0
        while max_batches is None or batch_count < max_batches:
            result = await self.process_once()
            if result.empty:
                return ConnectionProjectionDrainResult(
                    batch_count=batch_count,
                    claimed_count=claimed_count,
                    projected_connection_count=projected_count,
                    reached_empty=True,
                )
            batch_count += 1
            claimed_count += result.claimed_count
            projected_count += result.projected_connection_count

        return ConnectionProjectionDrainResult(
            batch_count=batch_count,
            claimed_count=claimed_count,
            projected_connection_count=projected_count,
            reached_empty=False,
        )


def _resolution(
    claim: ClaimedConnectionProjectionChanges,
) -> ResolveConnectionProjectionChanges:
    if claim.claim_token is None:
        raise RuntimeError("a non-empty Connection claim is missing its token")
    return ResolveConnectionProjectionChanges(
        claim_token=claim.claim_token,
        handles=tuple(change.handle for change in claim.items),
    )


def _validate_counts(claimed_count: int, projected_connection_count: int) -> None:
    if claimed_count < 0 or projected_connection_count < 0:
        raise ValueError("projection counts must not be negative")
    if projected_connection_count > claimed_count:
        raise ValueError(
            "projected_connection_count must not exceed claimed_count"
        )
