"""Lease-based PostgreSQL outbox for rebuilding external Resource projections."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from manju_backend.ports.resource_change_feed import (
    ClaimedResourceChanges,
    FailResourceChanges,
    ResolveResourceChanges,
    ResourceChange,
    ResourceChangeClaim,
    ResourceChangeFeed,
    ResourceChangeHandle,
    ResourceChangeKind,
)
from manju_backend.ports.types import RESOURCE_TYPES, ResourceId, ResourceType
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

_CLAIM_CHANGES = """
WITH candidates AS (
    SELECT outbox_id
    FROM manju.resource_projection_outbox
    WHERE completed_at IS NULL
      AND available_at <= statement_timestamp()
      AND (claim_token IS NULL OR lease_expires_at <= statement_timestamp())
    ORDER BY available_at, outbox_id
    FOR UPDATE SKIP LOCKED
    LIMIT %(limit)s
), claimed AS (
    UPDATE manju.resource_projection_outbox AS change
    SET claimed_at = statement_timestamp(),
        lease_expires_at = statement_timestamp()
            + make_interval(secs => %(lease_seconds)s),
        claim_token = %(claim_token)s,
        attempts = change.attempts + 1
    FROM candidates
    WHERE change.outbox_id = candidates.outbox_id
    RETURNING change.outbox_id,
              change.resource_id,
              change.source_version,
              change.event_type
)
SELECT claimed.outbox_id,
       claimed.resource_id,
       resource.resource_type,
       claimed.source_version,
       claimed.event_type
FROM claimed
JOIN manju.resources AS resource
  ON resource.resource_id = claimed.resource_id
ORDER BY claimed.outbox_id
"""

_COMPLETE_CHANGES = """
UPDATE manju.resource_projection_outbox
SET completed_at = statement_timestamp(),
    claimed_at = NULL,
    lease_expires_at = NULL,
    claim_token = NULL,
    last_error = NULL
WHERE claim_token = %(claim_token)s
  AND outbox_id = ANY(%(outbox_ids)s::bigint[])
  AND completed_at IS NULL
"""

_FAIL_CHANGES = """
UPDATE manju.resource_projection_outbox
SET available_at = statement_timestamp()
        + make_interval(secs => LEAST(300, GREATEST(1, attempts * 5))),
    claimed_at = NULL,
    lease_expires_at = NULL,
    claim_token = NULL,
    last_error = %(reason)s
WHERE claim_token = %(claim_token)s
  AND outbox_id = ANY(%(outbox_ids)s::bigint[])
  AND completed_at IS NULL
"""


class PostgresqlResourceChangeFeed(ResourceChangeFeed):
    """Claim committed changes without copying authoritative Resource content."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def claim_changes(self, claim: ResourceChangeClaim) -> ClaimedResourceChanges:
        if not isinstance(claim, ResourceChangeClaim):
            raise ValueError("claim must be a ResourceChangeClaim")
        claim_token = f"{claim.consumer}:{uuid4()}"
        records = await self._runtime.execute_write(
            _CLAIM_CHANGES,
            {
                "limit": claim.limit,
                "lease_seconds": claim.lease_seconds,
                "claim_token": claim_token,
            },
        )
        if not records:
            return ClaimedResourceChanges(claim_token=None, items=())
        return ClaimedResourceChanges(
            claim_token=claim_token,
            items=tuple(_resource_change(record) for record in records),
        )

    async def complete_changes(self, resolution: ResolveResourceChanges) -> None:
        if not isinstance(resolution, ResolveResourceChanges):
            raise ValueError("resolution must be a ResolveResourceChanges")
        await self._resolve(_COMPLETE_CHANGES, resolution, reason=None)

    async def fail_changes(self, failure: FailResourceChanges) -> None:
        if not isinstance(failure, FailResourceChanges):
            raise ValueError("failure must be a FailResourceChanges")
        await self._resolve(
            _FAIL_CHANGES,
            failure.resolution,
            reason=failure.reason[:4_000],
        )

    async def _resolve(
        self,
        statement: str,
        resolution: ResolveResourceChanges,
        *,
        reason: str | None,
    ) -> None:
        outbox_ids = _outbox_ids(resolution.handles)

        async def resolve(transaction: PostgresqlTransaction) -> None:
            updated = await transaction.execute(
                statement,
                {
                    "claim_token": resolution.claim_token,
                    "outbox_ids": outbox_ids,
                    "reason": reason,
                },
            )
            if updated != len(outbox_ids):
                raise RuntimeError("PostgreSQL outbox claim is stale or does not own every change")

        await self._runtime.run_write(resolve)


def _resource_change(record: dict[str, Any]) -> ResourceChange:
    resource_type = ResourceType(str(record["resource_type"]))
    if resource_type not in RESOURCE_TYPES:
        raise RuntimeError(f"PostgreSQL outbox returned unknown Resource type {resource_type!r}")
    try:
        kind = ResourceChangeKind(str(record["event_type"]))
    except ValueError as error:
        raise RuntimeError(
            f"PostgreSQL outbox returned unknown event type {record['event_type']!r}"
        ) from error
    return ResourceChange(
        handle=ResourceChangeHandle(str(record["outbox_id"])),
        resource_id=ResourceId(str(record["resource_id"])),
        resource_type=resource_type,
        source_version=int(record["source_version"]),
        kind=kind,
    )


def _outbox_ids(handles: tuple[ResourceChangeHandle, ...]) -> list[int]:
    values: list[int] = []
    for handle in handles:
        try:
            value = int(handle)
        except (TypeError, ValueError) as error:
            raise ValueError("Resource Change handle is invalid") from error
        if value <= 0 or str(value) != str(handle):
            raise ValueError("Resource Change handle is invalid")
        values.append(value)
    return values
