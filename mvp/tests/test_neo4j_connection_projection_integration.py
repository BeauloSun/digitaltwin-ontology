from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest

from manju_backend.ports.connection_commands import ConnectionEndpoint, ConnectionWrite
from manju_backend.ports.connection_graph import ConnectionKey
from manju_backend.ports.connection_projection import (
    ConnectionAuthorityState,
    ConnectionProjectionChange,
    ConnectionProjectionHandle,
)
from manju_backend.ports.types import ProvenanceRef, ResourceId, ResourceType
from manju_database.config import Neo4jSettings
from manju_database.neo4j import (
    Neo4jConnectionProjectionWriter,
    Neo4jRuntime,
    Neo4jSchemaManager,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("MANJU_NEO4J_INTEGRATION") != "1",
    reason="set MANJU_NEO4J_INTEGRATION=1 to run against an isolated Neo4j",
)


def test_revision_fence_prevents_stale_resurrection_and_refreshes_provenance() -> None:
    asyncio.run(_exercise_revision_fence())


async def _exercise_revision_fence() -> None:
    prefix = f"integration-connection-projection-{uuid4().hex}"
    source_id = ResourceId(f"{prefix}-source")
    target_id = ResourceId(f"{prefix}-target")
    connection_type_id = ResourceId(f"{prefix}-type")
    settings = Neo4jSettings(
        connection_name="integration_graph",
        uri=os.environ["MANJU_NEO4J_URI"],
        database=os.environ.get("MANJU_NEO4J_DATABASE", "neo4j"),
        username=os.environ.get("MANJU_NEO4J_USERNAME", "neo4j"),
        password=os.environ["MANJU_NEO4J_PASSWORD"],
    )

    async with Neo4jRuntime(settings) as runtime:
        schema = Neo4jSchemaManager(runtime, vector_dimensions=3)
        await schema.migrate()
        writer = Neo4jConnectionProjectionWriter(runtime)

        async def project(
            revision: int,
            state: ConnectionAuthorityState,
            evidence: str,
        ) -> None:
            await writer.project_connections(
                (
                    _change(
                        source_id=source_id,
                        target_id=target_id,
                        connection_type_id=connection_type_id,
                        revision=revision,
                        state=state,
                        evidence=evidence,
                    ),
                )
            )

        async def read() -> dict[str, object]:
            records = await runtime.execute_read(
                """
                MATCH (source:Resource {resource_id: $source_resource_id})
                      -[fence:CONNECTION_PROJECTION_STATE {
                          connection_type_resource_id: $connection_type_resource_id
                      }]->
                      (target:Resource {resource_id: $target_resource_id})
                OPTIONAL MATCH (source)-[connection:CONNECTION {
                    connection_type_resource_id: $connection_type_resource_id
                }]->(target)
                RETURN fence.authority_revision AS fence_revision,
                       fence.state AS fence_state,
                       connection.authority_revision AS connection_revision,
                       connection.provenance_refs AS provenance_refs
                """,
                {
                    "source_resource_id": str(source_id),
                    "connection_type_resource_id": str(connection_type_id),
                    "target_resource_id": str(target_id),
                },
            )
            assert len(records) == 1
            return records[0]

        try:
            await project(1, ConnectionAuthorityState.ACTIVE, "evidence-a")
            first = await read()
            assert first["fence_revision"] == 1
            assert first["connection_revision"] == 1

            # Simulate delete/re-create revisions being committed in PostgreSQL
            # before either invalidation is projected. Hydrating current r3 must
            # refresh the already-existing Relationship rather than preserve r1.
            await project(3, ConnectionAuthorityState.ACTIVE, "evidence-b")
            refreshed = await read()
            assert refreshed["fence_revision"] == 3
            assert refreshed["fence_state"] == "active"
            assert refreshed["connection_revision"] == 3
            assert refreshed["provenance_refs"] == [
                '{"locator":null,"resource_id":"evidence-b","source_version":3}'
            ]

            await project(2, ConnectionAuthorityState.DELETED, "evidence-a")
            assert await read() == refreshed

            await project(4, ConnectionAuthorityState.DELETED, "evidence-b")
            deleted = await read()
            assert deleted["fence_revision"] == 4
            assert deleted["fence_state"] == "deleted"
            assert deleted["connection_revision"] is None

            await project(3, ConnectionAuthorityState.ACTIVE, "stale-evidence")
            after_stale_create = await read()
            assert after_stale_create == deleted

            await project(5, ConnectionAuthorityState.ACTIVE, "evidence-c")
            reactivated = await read()
            assert reactivated["fence_revision"] == 5
            assert reactivated["fence_state"] == "active"
            assert reactivated["connection_revision"] == 5
            assert reactivated["provenance_refs"] == [
                '{"locator":null,"resource_id":"evidence-c","source_version":3}'
            ]

            await project(4, ConnectionAuthorityState.DELETED, "evidence-b")
            assert await read() == reactivated
        finally:
            await runtime.execute_write(
                """
                MATCH (resource:Resource)
                WHERE resource.resource_id IN [$source_resource_id, $target_resource_id]
                DETACH DELETE resource
                """,
                {
                    "source_resource_id": str(source_id),
                    "target_resource_id": str(target_id),
                },
            )


def _change(
    *,
    source_id: ResourceId,
    target_id: ResourceId,
    connection_type_id: ResourceId,
    revision: int,
    state: ConnectionAuthorityState,
    evidence: str,
) -> ConnectionProjectionChange:
    key = ConnectionKey(
        source_resource_id=source_id,
        connection_type_resource_id=connection_type_id,
        target_resource_id=target_id,
    )
    return ConnectionProjectionChange(
        handle=ConnectionProjectionHandle(str(revision)),
        authority_revision=revision,
        state=state,
        current=ConnectionWrite(
            key=key,
            source=ConnectionEndpoint(
                resource_id=source_id,
                resource_type=ResourceType("project"),
                source_version=1,
            ),
            target=ConnectionEndpoint(
                resource_id=target_id,
                resource_type=ResourceType("topic"),
                source_version=1,
            ),
            provenance_refs=(
                ProvenanceRef(
                    resource_id=ResourceId(evidence),
                    source_version=3,
                ),
            ),
        ),
    )
