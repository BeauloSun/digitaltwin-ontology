from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import pytest

from manju_backend.ports.connection_projection import (
    ConnectionAuthorityState,
    ConnectionProjectionClaim,
    ConnectionProjectionHandle,
    FailConnectionProjectionChanges,
    ResolveConnectionProjectionChanges,
)
from manju_database.postgresql.connection_projection_feed import (
    PostgresqlConnectionProjectionChangeFeed,
)


class _StubTransaction:
    def __init__(self) -> None:
        self.execute_calls: list[tuple[str, Any]] = []
        self.execute_handler: Callable[[str, Any], int] = (
            lambda _query, _parameters: 1
        )

    async def execute(self, query: object, parameters: Any = None) -> int:
        text = str(query)
        self.execute_calls.append((text, parameters))
        return self.execute_handler(text, parameters)


class _StubRuntime:
    def __init__(self) -> None:
        self.transaction = _StubTransaction()
        self.write_calls: list[tuple[str, Any]] = []
        self.write_handler: Callable[
            [str, Any], tuple[dict[str, Any], ...]
        ] = lambda _query, _parameters: ()

    async def execute_write(
        self,
        query: object,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        text = str(query)
        self.write_calls.append((text, parameters))
        return self.write_handler(text, parameters)

    async def run_write(
        self,
        operation: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        return await operation(self.transaction)


def test_feed_claims_earliest_key_event_and_hydrates_latest_authority() -> None:
    runtime = _StubRuntime()
    returned = iter(((_record(),), ()))
    runtime.write_handler = lambda _query, _parameters: next(returned)
    adapter = PostgresqlConnectionProjectionChangeFeed(runtime)  # type: ignore[arg-type]
    request = ConnectionProjectionClaim(
        consumer="neo4j-connection-projector",
        limit=25,
        lease_seconds=90,
    )

    claimed = asyncio.run(adapter.claim_changes(request))
    empty = asyncio.run(adapter.claim_changes(request))

    assert claimed.claim_token is not None
    assert claimed.claim_token.startswith("neo4j-connection-projector:")
    assert claimed.items[0].handle == "41"
    assert claimed.items[0].authority_revision == 4
    assert claimed.items[0].state is ConnectionAuthorityState.ACTIVE
    assert claimed.items[0].current.key.source_resource_id == "project-a"
    assert claimed.items[0].current.source.source_version == 8
    assert claimed.items[0].current.target.resource_type == "topic"
    assert claimed.items[0].current.provenance_refs[0].locator == "page:4"
    assert empty.claim_token is None
    assert empty.items == ()

    query, parameters = runtime.write_calls[0]
    assert "NOT EXISTS" in query
    assert "prior.outbox_id < change.outbox_id" in query
    assert "JOIN manju.connections AS connection" in query
    assert "connection.state" in query
    assert parameters["limit"] == 25
    assert parameters["lease_seconds"] == 90
    assert parameters["claim_token"] == claimed.claim_token


def test_feed_resolves_owned_handles_and_truncates_failure() -> None:
    runtime = _StubRuntime()
    runtime.transaction.execute_handler = lambda _query, _parameters: 2
    adapter = PostgresqlConnectionProjectionChangeFeed(runtime)  # type: ignore[arg-type]
    resolution = ResolveConnectionProjectionChanges(
        claim_token="worker:claim",
        handles=(
            ConnectionProjectionHandle("41"),
            ConnectionProjectionHandle("42"),
        ),
    )

    asyncio.run(adapter.complete_changes(resolution))
    asyncio.run(
        adapter.fail_changes(
            FailConnectionProjectionChanges(
                resolution=resolution,
                reason="x" * 5_000,
            )
        )
    )

    complete_query, complete_parameters = runtime.transaction.execute_calls[0]
    fail_query, fail_parameters = runtime.transaction.execute_calls[1]
    assert "completed_at = statement_timestamp()" in complete_query
    assert complete_parameters["outbox_ids"] == [41, 42]
    assert complete_parameters["claim_token"] == "worker:claim"
    assert "attempts * 5" in fail_query
    assert fail_parameters["reason"] == "x" * 4_000

    stale_runtime = _StubRuntime()
    stale_runtime.transaction.execute_handler = lambda _query, _parameters: 1
    stale_adapter = PostgresqlConnectionProjectionChangeFeed(
        stale_runtime  # type: ignore[arg-type]
    )
    with pytest.raises(RuntimeError, match="claim is stale"):
        asyncio.run(stale_adapter.complete_changes(resolution))


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"authority_revision": 2}, "older than"),
        ({"state": "missing"}, "state is invalid"),
        ({"source_resource_type": "view"}, "invalid current Connection"),
        ({"provenance_refs": ["not-an-object"]}, "invalid current Connection"),
    ],
)
def test_feed_rejects_corrupt_authoritative_rows(
    updates: dict[str, Any],
    message: str,
) -> None:
    runtime = _StubRuntime()
    record = {**_record(), **updates}
    runtime.write_handler = lambda _query, _parameters: (record,)
    adapter = PostgresqlConnectionProjectionChangeFeed(runtime)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match=message):
        asyncio.run(
            adapter.claim_changes(
                ConnectionProjectionClaim(consumer="connection-projector")
            )
        )


def _record() -> dict[str, Any]:
    return {
        "outbox_id": 41,
        "event_authority_revision": 3,
        "source_resource_id": "project-a",
        "connection_type_resource_id": "contains",
        "target_resource_id": "topic-a",
        "authority_revision": 4,
        "state": "active",
        "provenance_refs": [
            {
                "resource_id": "document-1",
                "source_version": 2,
                "locator": "page:4",
            }
        ],
        "source_resource_type": "project",
        "source_version": 8,
        "target_resource_type": "topic",
        "target_version": 5,
    }
