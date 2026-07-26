from __future__ import annotations

import asyncio
import os
from dataclasses import replace
from uuid import uuid4

import pytest

from manju_backend.ports import (
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
    SemanticCardProjection,
    SemanticCardProjectionBatch,
)
from manju_database.config import Neo4jSettings
from manju_database.neo4j import (
    Neo4jResourceProjectionWriter,
    Neo4jRuntime,
    Neo4jSchemaManager,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("MANJU_NEO4J_INTEGRATION") != "1",
    reason="set MANJU_NEO4J_INTEGRATION=1 to run against an isolated Neo4j",
)


def test_semantic_card_projection_is_one_atomic_searchable_node() -> None:
    asyncio.run(_exercise_semantic_card_projection())


async def _exercise_semantic_card_projection() -> None:
    resource_id = ResourceId(f"it-semantic-card-{uuid4().hex}")
    settings = Neo4jSettings(
        connection_name="semantic-card-integration",
        uri=os.environ["MANJU_NEO4J_URI"],
        database=os.environ.get("MANJU_NEO4J_DATABASE", "neo4j"),
        username=os.environ.get("MANJU_NEO4J_USERNAME", "neo4j"),
        password=os.environ["MANJU_NEO4J_PASSWORD"],
    )
    dimensions = int(
        os.environ.get(
            "MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS",
            os.environ.get("MANJU_EMBEDDING_DIMENSIONS", "3"),
        )
    )

    async with Neo4jRuntime(settings) as runtime:
        schema = Neo4jSchemaManager(runtime, vector_dimensions=dimensions)
        await schema.migrate()
        await schema.await_indexes_online(timeout_seconds=60)
        writer = Neo4jResourceProjectionWriter(runtime)

        try:
            legacy_embedding = [0.0] * dimensions
            legacy_embedding[0] = 1.0
            await runtime.execute_write(
                """
                MERGE (resource:Resource {resource_id: $resource_id})
                SET resource.resource_type = 'view',
                    resource.source_version = 2,
                    resource.embedding = $embedding,
                    resource.embedding_model = 'legacy-model',
                    resource.embedding_claim_token = 'legacy-claim'
                """,
                {
                    "resource_id": str(resource_id),
                    "embedding": legacy_embedding,
                },
            )
            card = SemanticCardProjection(
                resource_id=resource_id,
                resource_type=ResourceType("view"),
                status=ResourceStatus("active"),
                source_version=2,
                card_version=5,
                schema_version=1,
                name="Cooling Overview",
                summary="A compact view of the cooling system.",
                aliases=("Cooling dashboard",),
                keywords=("cooling", "overview"),
                search_text=(
                    f"{resource_id}\nCooling Overview\nCooling dashboard\n"
                    "cooling\noverview\nA compact view of the cooling system."
                ),
                embedding_text=(
                    "Cooling Overview\nA compact view of the cooling system.\n"
                    "Cooling dashboard\ncooling\noverview"
                ),
                source_input_hash="sha256:source",
                card_content_hash="sha256:card",
                embedding_content_hash="sha256:embedding",
                generator_profile_hash="sha256:profile",
                generator_version="semantic-card-v1",
                provider="integration",
                model="integration-summary-v1",
                prompt_version="integration-prompt-v1",
                provenance_refs=(ProvenanceRef(resource_id, 2),),
            )
            result = await writer.upsert_semantic_cards(
                SemanticCardProjectionBatch(
                    items=(card,)
                )
            )
            assert result.outcomes[0].status.value == "applied"

            conflict = await writer.upsert_semantic_cards(
                SemanticCardProjectionBatch(
                    items=(
                        replace(
                            card,
                            summary="Conflicting content for the same immutable version.",
                            card_content_hash="sha256:conflict",
                        ),
                    )
                )
            )
            assert conflict.outcomes[0].status.value == "stale_rejected"

            records = await runtime.execute_read(
                """
                MATCH (resource:Resource {resource_id: $resource_id})
                RETURN labels(resource) AS labels,
                       resource.source_version AS source_version,
                       resource.semantic_card_version AS card_version,
                       resource.semantic_card_content_hash AS card_content_hash,
                       resource.summary AS summary,
                       resource.search_text AS search_text,
                       resource.embedding_text AS embedding_text,
                       resource.search_card_content_hash AS embedding_content_hash,
                       resource.search_card_projection_generation AS projection_generation,
                       resource.embedding AS embedding,
                       resource.embedding_model AS embedding_model,
                       resource.embedding_claim_token AS embedding_claim_token
                """,
                {"resource_id": str(resource_id)},
            )
            assert len(records) == 1
            record = records[0]
            assert "SearchableResource" in record["labels"]
            assert record["source_version"] == 2
            assert record["card_version"] == 5
            assert record["card_content_hash"] == "sha256:card"
            assert record["summary"] == "A compact view of the cooling system."
            assert record["embedding_text"].startswith("Cooling Overview\n")
            assert record["embedding_content_hash"] == "sha256:embedding"
            assert record["projection_generation"] == 5
            assert record["embedding"] is None
            assert record["embedding_model"] is None
            assert record["embedding_claim_token"] is None
        finally:
            await runtime.execute_write(
                """
                MATCH (resource:Resource {resource_id: $resource_id})
                DETACH DELETE resource
                """,
                {"resource_id": str(resource_id)},
            )
