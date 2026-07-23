from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from manju_backend.ports.connection_commands import ConnectionEndpoint, ConnectionWrite
from manju_backend.ports.connection_graph import ConnectionKey
from manju_backend.ports.connection_projection import (
    ConnectionAuthorityState,
    ConnectionProjectionChange,
    ConnectionProjectionHandle,
)
from manju_backend.ports.types import ProvenanceRef, ResourceId, ResourceType
from manju_database.neo4j.connection_projection import (
    Neo4jConnectionProjectionWriter,
)


class _StubRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.statuses: dict[int, str] = {}
        self.mutate_record: Any = None

    async def execute_write(
        self,
        query: str,
        parameters: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        values = dict(parameters or {})
        self.calls.append((query, values))
        records = [
            {
                "ordinal": item["ordinal"],
                "source_resource_id": item["source_resource_id"],
                "connection_type_resource_id": item[
                    "connection_type_resource_id"
                ],
                "target_resource_id": item["target_resource_id"],
                "authority_revision": item["authority_revision"],
                "status": self.statuses.get(item["ordinal"], "applied"),
            }
            for item in values["changes"]
        ]
        if self.mutate_record is not None:
            self.mutate_record(records)
        return tuple(records)


def test_writer_projects_current_state_with_durable_revision_fencing() -> None:
    runtime = _StubRuntime()
    writer = Neo4jConnectionProjectionWriter(runtime)  # type: ignore[arg-type]
    active = _change(
        handle="11",
        source="project-a",
        connection_type="contains",
        target="topic-a",
        authority_revision=3,
        state=ConnectionAuthorityState.ACTIVE,
        provenance_resource_id="evidence-new",
    )
    deleted = _change(
        handle="12",
        source="entity-a",
        connection_type="related-to",
        target="entity-b",
        authority_revision=7,
        state=ConnectionAuthorityState.DELETED,
    )

    asyncio.run(writer.project_connections((active, deleted)))

    query, parameters = runtime.calls[0]
    assert "SET source._connection_projection_serial" in query
    assert "CONNECTION_PROJECTION_STATE" in query
    assert (
        "coalesce(fence.authority_revision, 0) > input.authority_revision"
        in query
    )
    assert "fence.state <> input.state" in query
    assert "connection.provenance_refs = input.provenance_refs" in query
    assert "connection.authority_revision = input.authority_revision" in query
    assert "DELETE connection" in query
    assert "SET fence.authority_revision = input.authority_revision" in query

    items = parameters["changes"]
    assert tuple(item["authority_revision"] for item in items) == (3, 7)
    assert tuple(item["state"] for item in items) == ("active", "deleted")
    assert items[0]["provenance_refs"] == [
        '{"locator":"page:4","resource_id":"evidence-new","source_version":2}'
    ]


def test_writer_accepts_a_stale_noop_but_rejects_projection_conflicts() -> None:
    change = _change(
        handle="21",
        source="project-a",
        connection_type="contains",
        target="topic-a",
        authority_revision=2,
        state=ConnectionAuthorityState.DELETED,
    )
    runtime = _StubRuntime()
    writer = Neo4jConnectionProjectionWriter(runtime)  # type: ignore[arg-type]

    runtime.statuses[0] = "stale_rejected"
    asyncio.run(writer.project_connections((change,)))

    runtime.statuses[0] = "endpoint_type_conflict"
    with pytest.raises(RuntimeError, match="identity conflicts"):
        asyncio.run(writer.project_connections((change,)))

    runtime.statuses[0] = "revision_conflict"
    with pytest.raises(RuntimeError, match="conflicting state"):
        asyncio.run(writer.project_connections((change,)))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source_resource_id", "wrong-source"),
        ("authority_revision", 99),
        ("status", "unknown"),
    ],
)
def test_writer_rejects_mismatched_or_unsupported_outcomes(
    field: str,
    value: object,
) -> None:
    change = _change(
        handle="31",
        source="project-a",
        connection_type="contains",
        target="topic-a",
        authority_revision=4,
        state=ConnectionAuthorityState.ACTIVE,
    )
    runtime = _StubRuntime()
    runtime.mutate_record = lambda records: records[0].__setitem__(field, value)
    writer = Neo4jConnectionProjectionWriter(runtime)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="mismatched|unsupported"):
        asyncio.run(writer.project_connections((change,)))


def test_writer_validates_batch_before_opening_a_transaction() -> None:
    change = _change(
        handle="41",
        source="project-a",
        connection_type="contains",
        target="topic-a",
        authority_revision=1,
        state=ConnectionAuthorityState.ACTIVE,
    )
    runtime = _StubRuntime()
    writer = Neo4jConnectionProjectionWriter(
        runtime,  # type: ignore[arg-type]
        max_batch_size=2,
    )

    with pytest.raises(ValueError, match="duplicate Connection keys"):
        asyncio.run(writer.project_connections((change, change)))
    with pytest.raises(ValueError, match="must be a tuple"):
        asyncio.run(writer.project_connections([change]))  # type: ignore[arg-type]
    assert runtime.calls == []


def _change(
    *,
    handle: str,
    source: str,
    connection_type: str,
    target: str,
    authority_revision: int,
    state: ConnectionAuthorityState,
    provenance_resource_id: str | None = None,
) -> ConnectionProjectionChange:
    key = ConnectionKey(
        source_resource_id=ResourceId(source),
        connection_type_resource_id=ResourceId(connection_type),
        target_resource_id=ResourceId(target),
    )
    provenance = (
        ()
        if provenance_resource_id is None
        else (
            ProvenanceRef(
                resource_id=ResourceId(provenance_resource_id),
                source_version=2,
                locator="page:4",
            ),
        )
    )
    return ConnectionProjectionChange(
        handle=ConnectionProjectionHandle(handle),
        authority_revision=authority_revision,
        state=state,
        current=ConnectionWrite(
            key=key,
            source=ConnectionEndpoint(
                resource_id=key.source_resource_id,
                resource_type=ResourceType(
                    "project" if source.startswith("project") else "entity"
                ),
                source_version=4,
            ),
            target=ConnectionEndpoint(
                resource_id=key.target_resource_id,
                resource_type=ResourceType(
                    "topic" if target.startswith("topic") else "entity"
                ),
                source_version=5,
            ),
            provenance_refs=provenance,
        ),
    )
