"""Lease-based PostgreSQL feed for rebuilding the Neo4j Connection projection."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from manju_backend.ports.connection_commands import ConnectionEndpoint, ConnectionWrite
from manju_backend.ports.connection_graph import ConnectionKey
from manju_backend.ports.connection_projection import (
    ClaimedConnectionProjectionChanges,
    ConnectionAuthorityState,
    ConnectionProjectionChange,
    ConnectionProjectionChangeFeed,
    ConnectionProjectionClaim,
    ConnectionProjectionHandle,
    FailConnectionProjectionChanges,
    ResolveConnectionProjectionChanges,
)
from manju_backend.ports.types import ProvenanceRef, ResourceId, ResourceType
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

_CLAIM_CHANGES = """
WITH candidates AS (
    SELECT change.outbox_id
    FROM manju.connection_projection_outbox AS change
    WHERE change.completed_at IS NULL
      AND change.available_at <= statement_timestamp()
      AND (
          change.claim_token IS NULL
          OR change.lease_expires_at <= statement_timestamp()
      )
      -- Never project a later event for one structural key while an earlier
      -- event is incomplete. This includes an earlier event waiting on retry.
      AND NOT EXISTS (
          SELECT 1
          FROM manju.connection_projection_outbox AS prior
          WHERE prior.source_resource_id = change.source_resource_id
            AND prior.connection_type_resource_id =
                change.connection_type_resource_id
            AND prior.target_resource_id = change.target_resource_id
            AND prior.completed_at IS NULL
            AND prior.outbox_id < change.outbox_id
      )
    ORDER BY change.available_at, change.outbox_id
    FOR UPDATE OF change SKIP LOCKED
    LIMIT %(limit)s
), claimed AS (
    UPDATE manju.connection_projection_outbox AS change
    SET claimed_at = statement_timestamp(),
        lease_expires_at = statement_timestamp()
            + make_interval(secs => %(lease_seconds)s),
        claim_token = %(claim_token)s,
        attempts = change.attempts + 1
    FROM candidates
    WHERE change.outbox_id = candidates.outbox_id
    RETURNING change.outbox_id,
              change.source_resource_id,
              change.connection_type_resource_id,
              change.target_resource_id,
              change.authority_revision AS event_authority_revision
)
SELECT claimed.outbox_id,
       claimed.event_authority_revision,
       connection.source_resource_id,
       connection.connection_type_resource_id,
       connection.target_resource_id,
       connection.authority_revision,
       connection.state,
       connection.provenance_refs,
       source.resource_type AS source_resource_type,
       source.source_version AS source_version,
       target.resource_type AS target_resource_type,
       target.source_version AS target_version
FROM claimed
JOIN manju.connections AS connection
  ON connection.source_resource_id = claimed.source_resource_id
 AND connection.connection_type_resource_id =
     claimed.connection_type_resource_id
 AND connection.target_resource_id = claimed.target_resource_id
JOIN manju.resources AS source
  ON source.resource_id = connection.source_resource_id
JOIN manju.resources AS target
  ON target.resource_id = connection.target_resource_id
ORDER BY claimed.outbox_id
"""

_COMPLETE_CHANGES = """
UPDATE manju.connection_projection_outbox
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
UPDATE manju.connection_projection_outbox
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


class PostgresqlConnectionProjectionChangeFeed(ConnectionProjectionChangeFeed):
    """Claim ordered invalidations and hydrate current Connection authority."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def claim_changes(
        self,
        claim: ConnectionProjectionClaim,
    ) -> ClaimedConnectionProjectionChanges:
        if not isinstance(claim, ConnectionProjectionClaim):
            raise ValueError("claim must be a ConnectionProjectionClaim")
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
            return ClaimedConnectionProjectionChanges(claim_token=None, items=())
        return ClaimedConnectionProjectionChanges(
            claim_token=claim_token,
            items=tuple(_connection_change(record) for record in records),
        )

    async def complete_changes(
        self,
        resolution: ResolveConnectionProjectionChanges,
    ) -> None:
        if not isinstance(resolution, ResolveConnectionProjectionChanges):
            raise ValueError(
                "resolution must be a ResolveConnectionProjectionChanges"
            )
        await self._resolve(_COMPLETE_CHANGES, resolution, reason=None)

    async def fail_changes(
        self,
        failure: FailConnectionProjectionChanges,
    ) -> None:
        if not isinstance(failure, FailConnectionProjectionChanges):
            raise ValueError("failure must be a FailConnectionProjectionChanges")
        await self._resolve(
            _FAIL_CHANGES,
            failure.resolution,
            reason=failure.reason[:4_000],
        )

    async def _resolve(
        self,
        statement: str,
        resolution: ResolveConnectionProjectionChanges,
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
                raise RuntimeError(
                    "PostgreSQL Connection outbox claim is stale or "
                    "does not own every change"
                )

        await self._runtime.run_write(resolve)


def _connection_change(record: Mapping[str, Any]) -> ConnectionProjectionChange:
    event_revision = _positive_int(
        record.get("event_authority_revision"),
        "event_authority_revision",
    )
    authority_revision = _positive_int(
        record.get("authority_revision"),
        "authority_revision",
    )
    if authority_revision < event_revision:
        raise RuntimeError(
            "PostgreSQL Connection authority is older than its committed outbox event"
        )

    key = ConnectionKey(
        source_resource_id=ResourceId(_required_string(record, "source_resource_id")),
        connection_type_resource_id=ResourceId(
            _required_string(record, "connection_type_resource_id")
        ),
        target_resource_id=ResourceId(_required_string(record, "target_resource_id")),
    )
    try:
        source = ConnectionEndpoint(
            resource_id=key.source_resource_id,
            resource_type=ResourceType(
                _required_string(record, "source_resource_type")
            ),
            source_version=_non_negative_int(record.get("source_version"), "source_version"),
        )
        target = ConnectionEndpoint(
            resource_id=key.target_resource_id,
            resource_type=ResourceType(
                _required_string(record, "target_resource_type")
            ),
            source_version=_non_negative_int(record.get("target_version"), "target_version"),
        )
        current = ConnectionWrite(
            key=key,
            source=source,
            target=target,
            provenance_refs=_decode_provenance_refs(record.get("provenance_refs"), key),
        )
    except ValueError as error:
        raise RuntimeError(
            f"PostgreSQL returned invalid current Connection authority for {key!r}"
        ) from error

    try:
        state = ConnectionAuthorityState(str(record.get("state")))
    except ValueError as error:
        raise RuntimeError("PostgreSQL Connection state is invalid") from error
    return ConnectionProjectionChange(
        handle=ConnectionProjectionHandle(
            _positive_handle(record.get("outbox_id"))
        ),
        authority_revision=authority_revision,
        state=state,
        current=current,
    )


def _decode_provenance_refs(
    value: Any,
    key: ConnectionKey,
) -> tuple[ProvenanceRef, ...]:
    if value is None:
        return ()
    if isinstance(value, str | bytes | bytearray):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError(
                f"Connection {key!r} provenance_refs is invalid JSON"
            ) from error
    if not isinstance(value, list):
        raise ValueError(f"Connection {key!r} provenance_refs must be a JSON array")

    references: list[ProvenanceRef] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError(
                f"Connection {key!r} provenance_refs items must be objects"
            )
        resource_id = item.get("resource_id")
        if not isinstance(resource_id, str):
            raise ValueError(
                f"Connection {key!r} provenance reference requires resource_id"
            )
        references.append(
            ProvenanceRef(
                resource_id=ResourceId(resource_id),
                source_version=item.get("source_version"),
                locator=item.get("locator"),
            )
        )
    result = tuple(references)
    if len(set(result)) != len(result):
        raise ValueError(f"Connection {key!r} provenance_refs contain duplicates")
    return result


def _required_string(record: Mapping[str, Any], field_name: str) -> str:
    value = record.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"PostgreSQL Connection {field_name} is invalid")
    return value


def _positive_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise RuntimeError(f"PostgreSQL Connection {field_name} is invalid")
    return value


def _non_negative_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"PostgreSQL Connection {field_name} is invalid")
    return value


def _positive_handle(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise RuntimeError("PostgreSQL Connection outbox_id is invalid")
    return str(value)


def _outbox_ids(
    handles: tuple[ConnectionProjectionHandle, ...],
) -> list[int]:
    values: list[int] = []
    for handle in handles:
        try:
            value = int(handle)
        except (TypeError, ValueError) as error:
            raise ValueError("Connection Projection handle is invalid") from error
        if value <= 0 or str(value) != str(handle):
            raise ValueError("Connection Projection handle is invalid")
        values.append(value)
    return values
