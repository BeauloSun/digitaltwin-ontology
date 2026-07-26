from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest

from manju_backend.ports import (
    AuthorizedGraphContextRequest,
    ConnectionEndpoint,
    ConnectionKey,
    ConnectionRemoveStatus,
    ConnectionReplacement,
    ConnectionReplaceStatus,
    ConnectionWrite,
    ConnectionWriteStatus,
    Direction,
    DomainSummaryProjection,
    DomainSummaryProjectionBatch,
    EmbeddingProjection,
    EmbeddingProjectionBatch,
    NeighborQuery,
    ProjectionWriteStatus,
    ProvenanceRef,
    ResolveSemanticProjectionClaim,
    ResourceId,
    ResourceSearchRequest,
    ResourceSearchScopeRequest,
    ResourceStatus,
    ResourceType,
    SearchCardProjection,
    SearchCardProjectionBatch,
    SearchMaterialClear,
    SearchMaterialClearBatch,
    SemanticProjectionClaimRequest,
)
from manju_database.config import Neo4jSettings
from manju_database.neo4j import (
    Neo4jConnectionCommands,
    Neo4jConnectionGraph,
    Neo4jResourceProjectionWriter,
    Neo4jResourceSearch,
    Neo4jRuntime,
    Neo4jSchemaManager,
    Neo4jSemanticProjectionSource,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("MANJU_NEO4J_INTEGRATION") != "1",
    reason="set MANJU_NEO4J_INTEGRATION=1 to run against an isolated Neo4j",
)


def test_resource_search_projection_and_connection_graph_end_to_end() -> None:
    asyncio.run(_exercise_neo4j_adapters())


def test_same_hash_revision_reuses_embedding_and_inflight_lease() -> None:
    asyncio.run(_exercise_same_hash_embedding_reuse())


async def _exercise_same_hash_embedding_reuse() -> None:
    # Semantic claims are globally ordered.  Keep this isolated test Resource at
    # the front so unrelated local development data cannot hide it behind limit.
    prefix = f"0000-integration-{uuid4()}"
    entity_id = ResourceId(f"{prefix}-entity")
    topic_id = ResourceId(f"{prefix}-topic")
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
        await schema.await_indexes_online(timeout_seconds=60)
        projections = Neo4jResourceProjectionWriter(runtime)
        semantic_source = Neo4jSemanticProjectionSource(runtime)

        async def read_projection() -> dict[str, object]:
            records = await runtime.execute_read(
                """
                MATCH (resource:SearchableResource {resource_id: $resource_id})
                RETURN labels(resource) AS labels,
                       resource.source_version AS source_version,
                       resource.search_card_projection_generation AS card_generation,
                       resource.embedding AS embedding,
                       resource.embedding_model AS embedding_model,
                       resource.embedding_source_version AS embedding_source_version,
                       resource.embedding_content_hash AS embedding_content_hash,
                       resource.embedding_projection_generation AS embedding_generation,
                       resource.embedding_claim_token AS claim_token
                """,
                {"resource_id": str(entity_id)},
            )
            assert len(records) == 1
            return records[0]

        try:
            await projections.upsert_search_cards(
                SearchCardProjectionBatch(
                    items=(
                        _search_card(
                            entity_id,
                            "entity",
                            "Stable semantic text",
                            "stable-hash",
                            owning_topic_resource_id=topic_id,
                        ),
                    )
                )
            )
            initial_embedding = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        _embedding(
                            entity_id,
                            (1.0, 0.0, 0.0),
                            "stable-hash",
                        ),
                    )
                )
            )
            assert initial_embedding.outcomes[0].status is ProjectionWriteStatus.APPLIED

            # A non-semantic revision advances the card and vector epochs together.
            same_hash_card = _search_card(
                entity_id,
                "entity",
                "Stable semantic text",
                "stable-hash",
                source_version=2,
                projection_generation=2,
                owning_topic_resource_id=topic_id,
            )
            same_hash_result = await projections.upsert_search_cards(
                SearchCardProjectionBatch(items=(same_hash_card,))
            )
            assert same_hash_result.outcomes[0].status is ProjectionWriteStatus.APPLIED
            state = await read_projection()
            assert state["embedding"] == [1.0, 0.0, 0.0]
            assert {"Resource", "Domain", "SearchableResource"}.issubset(set(state["labels"]))
            assert state["embedding_source_version"] == 2
            assert state["embedding_generation"] == 2
            assert state["embedding_content_hash"] == "stable-hash"

            no_reembedding_claim = await semantic_source.claim(
                SemanticProjectionClaimRequest(
                    model_version="integration-model-v1",
                    limit=500,
                    lease_seconds=30,
                )
            )
            assert entity_id not in {item.resource_id for item in no_reembedding_claim.items}
            if no_reembedding_claim.items:
                await semantic_source.complete(
                    ResolveSemanticProjectionClaim(
                        claim_token=no_reembedding_claim.claim_token or "",
                        resource_ids=tuple(item.resource_id for item in no_reembedding_claim.items),
                    )
                )

            # Claim a model replacement at epoch 2, then advance the Resource to
            # epoch 3 without changing its semantic input.  The leased result may
            # land on epoch 3; an unleased stale result still may not.
            model_claim = await semantic_source.claim(
                SemanticProjectionClaimRequest(
                    model_version="integration-model-v2",
                    limit=500,
                    lease_seconds=30,
                )
            )
            task = next(item for item in model_claim.items if item.resource_id == entity_id)
            await projections.upsert_search_cards(
                SearchCardProjectionBatch(
                    items=(
                        _search_card(
                            entity_id,
                            "entity",
                            "Stable semantic text",
                            "stable-hash",
                            source_version=3,
                            projection_generation=3,
                            owning_topic_resource_id=topic_id,
                        ),
                    )
                )
            )
            carried_result = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        EmbeddingProjection(
                            resource_id=entity_id,
                            source_version=task.source_version,
                            embedding=(0.0, 1.0, 0.0),
                            model_version="integration-model-v2",
                            content_hash=task.content_hash,
                            projection_generation=task.projection_generation,
                            claim_token=model_claim.claim_token,
                        ),
                    )
                )
            )
            assert carried_result.outcomes[0].status is ProjectionWriteStatus.APPLIED
            await semantic_source.complete(
                ResolveSemanticProjectionClaim(
                    claim_token=model_claim.claim_token or "",
                    resource_ids=tuple(item.resource_id for item in model_claim.items),
                )
            )
            state = await read_projection()
            assert state["embedding"] == [0.0, 1.0, 0.0]
            assert state["embedding_model"] == "integration-model-v2"
            assert state["embedding_source_version"] == 3
            assert state["embedding_generation"] == 3
            assert state["claim_token"] is None

            stale_unleased = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        _embedding(
                            entity_id,
                            (0.0, 0.0, 1.0),
                            "stable-hash",
                            source_version=2,
                            projection_generation=2,
                        ),
                    )
                )
            )
            assert stale_unleased.outcomes[0].status is ProjectionWriteStatus.STALE_REJECTED

            # Once the hash changes, neither the old vector nor the old task can
            # resurface, even if the old task presents the former claim token.
            await projections.upsert_search_cards(
                SearchCardProjectionBatch(
                    items=(
                        _search_card(
                            entity_id,
                            "entity",
                            "Changed semantic text",
                            "changed-hash",
                            source_version=4,
                            projection_generation=4,
                            owning_topic_resource_id=topic_id,
                        ),
                    )
                )
            )
            stale_leased = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        EmbeddingProjection(
                            resource_id=entity_id,
                            source_version=task.source_version,
                            embedding=(0.0, 1.0, 0.0),
                            model_version="integration-model-v2",
                            content_hash=task.content_hash,
                            projection_generation=task.projection_generation,
                            claim_token=model_claim.claim_token,
                        ),
                    )
                )
            )
            assert stale_leased.outcomes[0].status is ProjectionWriteStatus.STALE_REJECTED
            state = await read_projection()
            assert state["embedding"] is None

            clear_result = await projections.clear_search_material(
                SearchMaterialClearBatch(
                    items=(
                        SearchMaterialClear(
                            resource_id=entity_id,
                            source_version=4,
                            projection_generation=5,
                        ),
                    )
                )
            )
            assert clear_result.outcomes[0].status is ProjectionWriteStatus.APPLIED
            identity_records = await runtime.execute_read(
                """
                MATCH (resource:Resource {resource_id: $resource_id})
                RETURN labels(resource) AS labels,
                       resource.resource_type AS resource_type,
                       resource.source_version AS source_version,
                       resource.search_card_source_version AS card_source_version
                """,
                {"resource_id": str(entity_id)},
            )
            assert len(identity_records) == 1
            assert "Resource" in identity_records[0]["labels"]
            assert "Domain" in identity_records[0]["labels"]
            assert "SearchableResource" not in identity_records[0]["labels"]
            assert identity_records[0]["resource_type"] == "entity"
            assert identity_records[0]["source_version"] == 4
            assert identity_records[0]["card_source_version"] is None

            stale_card = await projections.upsert_search_cards(
                SearchCardProjectionBatch(
                    items=(
                        _search_card(
                            entity_id,
                            "entity",
                            "Changed semantic text",
                            "changed-hash",
                            source_version=4,
                            projection_generation=4,
                            owning_topic_resource_id=topic_id,
                        ),
                    )
                )
            )
            assert stale_card.outcomes[0].status is ProjectionWriteStatus.STALE_REJECTED
            labels_after_stale = await runtime.execute_read(
                "MATCH (resource:Resource {resource_id: $resource_id}) "
                "RETURN labels(resource) AS labels",
                {"resource_id": str(entity_id)},
            )
            assert "SearchableResource" not in labels_after_stale[0]["labels"]
        finally:
            await runtime.execute_write(
                "MATCH (resource:Resource {resource_id: $resource_id}) DETACH DELETE resource",
                {"resource_id": str(entity_id)},
            )


async def _exercise_neo4j_adapters() -> None:
    prefix = f"integration-{uuid4()}"
    topic_id = ResourceId(f"{prefix}-topic")
    project_id = ResourceId(f"{prefix}-project")
    entity_id = ResourceId(f"{prefix}-entity")
    stub_project_id = ResourceId(f"{prefix}-stub-project")
    stub_entity_id = ResourceId(f"{prefix}-stub-entity")
    connection_type_id = ResourceId(f"{prefix}-connection-type")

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
        inspection = await schema.await_indexes_online(timeout_seconds=60)
        assert inspection.ready

        projections = Neo4jResourceProjectionWriter(runtime)
        search = Neo4jResourceSearch(runtime)
        commands = Neo4jConnectionCommands(runtime)
        graph = Neo4jConnectionGraph(runtime)

        try:
            # Connection endpoints have an independent Resource/Domain lifecycle.
            # Neither endpoint has a Search Card when this structural edge is made.
            stub_key = ConnectionKey(
                stub_project_id,
                connection_type_id,
                stub_entity_id,
            )
            stub_project_endpoint = ConnectionEndpoint(stub_project_id, ResourceType("project"), 1)
            stub_entity_endpoint = ConnectionEndpoint(stub_entity_id, ResourceType("entity"), 1)
            stub_result = await commands.ensure_connections(
                (
                    ConnectionWrite(
                        key=stub_key,
                        source=stub_project_endpoint,
                        target=stub_entity_endpoint,
                    ),
                )
            )
            assert stub_result[0].status is ConnectionWriteStatus.CREATED
            stub_records = await runtime.execute_read(
                """
                MATCH (resource:Resource)
                WHERE resource.resource_id IN $resource_ids
                OPTIONAL MATCH (resource)-[connection:CONNECTION]-()
                RETURN resource.resource_id AS resource_id,
                       labels(resource) AS labels,
                       count(connection) AS connection_count
                ORDER BY resource_id
                """,
                {"resource_ids": [str(stub_project_id), str(stub_entity_id)]},
            )
            assert len(stub_records) == 2
            assert all("Domain" in record["labels"] for record in stub_records)
            assert all("SearchableResource" not in record["labels"] for record in stub_records)
            assert all(record["connection_count"] == 1 for record in stub_records)

            await commands.remove_connections((stub_key,))
            with pytest.raises(RuntimeError, match="identity conflicts"):
                await commands.ensure_connections(
                    (
                        ConnectionWrite(
                            key=stub_key,
                            source=stub_project_endpoint,
                            # The stored identity is Entity; a later contradictory
                            # authoritative type must fail, not mutate the node.
                            target=ConnectionEndpoint(stub_entity_id, ResourceType("topic"), 2),
                        ),
                    )
                )
            assert (
                await graph.find_neighbors(
                    NeighborQuery(
                        frontier_resource_ids=(stub_project_id,),
                        direction=Direction.OUTBOUND,
                    )
                )
                == ()
            )

            card_result = await projections.upsert_search_cards(
                SearchCardProjectionBatch(
                    items=(
                        _search_card(topic_id, "topic", "Cooling equipment", "topic-v1"),
                        _search_card(
                            project_id,
                            "project",
                            "Cooling optimization project",
                            "project-v1",
                        ),
                        _search_card(
                            entity_id,
                            "entity",
                            "Primary cooling pump",
                            "entity-v1",
                            owning_topic_resource_id=topic_id,
                        ),
                    )
                )
            )
            assert {outcome.status for outcome in card_result.outcomes} == {
                ProjectionWriteStatus.APPLIED
            }

            semantic_source = Neo4jSemanticProjectionSource(runtime)
            semantic_claims = await asyncio.gather(
                *(
                    semantic_source.claim(
                        SemanticProjectionClaimRequest(
                            model_version="integration-model-v1",
                            limit=500,
                            lease_seconds=30,
                        )
                    )
                    for _ in range(2)
                )
            )
            assert {topic_id, project_id, entity_id}.issubset(
                {item.resource_id for claim in semantic_claims for item in claim.items}
            )
            claimed_sets = [{item.resource_id for item in claim.items} for claim in semantic_claims]
            assert claimed_sets[0].isdisjoint(claimed_sets[1])
            for claim in semantic_claims:
                if not claim.items:
                    continue
                await semantic_source.complete(
                    ResolveSemanticProjectionClaim(
                        claim_token=claim.claim_token or "",
                        resource_ids=tuple(item.resource_id for item in claim.items),
                    )
                )

            embedding_result = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        _embedding(topic_id, (0.0, 1.0, 0.0), "topic-v1"),
                        _embedding(project_id, (0.9, 0.1, 0.0), "project-v1"),
                        _embedding(entity_id, (1.0, 0.0, 0.0), "entity-v1"),
                    )
                )
            )
            assert {outcome.status for outcome in embedding_result.outcomes} == {
                ProjectionWriteStatus.APPLIED
            }

            summary_result = await projections.replace_domain_summaries(
                DomainSummaryProjectionBatch(
                    items=(
                        _summary(project_id, "project", "Optimizes cooling performance"),
                        _summary(entity_id, "entity", "The primary cooling pump"),
                    )
                )
            )
            assert {outcome.status for outcome in summary_result.outcomes} == {
                ProjectionWriteStatus.APPLIED
            }

            key = ConnectionKey(
                source_resource_id=project_id,
                connection_type_resource_id=connection_type_id,
                target_resource_id=entity_id,
            )
            project_endpoint = ConnectionEndpoint(project_id, ResourceType("project"), 1)
            entity_endpoint = ConnectionEndpoint(entity_id, ResourceType("entity"), 1)
            write = ConnectionWrite(
                key=key,
                source=project_endpoint,
                target=entity_endpoint,
                provenance_refs=(ProvenanceRef(project_id, source_version=1),),
            )
            first_write = await commands.ensure_connections((write,))
            second_write = await commands.ensure_connections(
                (
                    ConnectionWrite(
                        key=key,
                        source=project_endpoint,
                        target=entity_endpoint,
                    ),
                )
            )
            assert first_write[0].status is ConnectionWriteStatus.CREATED
            assert second_write[0].status is ConnectionWriteStatus.ALREADY_EXISTS

            project_scope = ResourceSearchScopeRequest(project_id, ResourceType("project"))
            topic_scope = ResourceSearchScopeRequest(topic_id, ResourceType("topic"))
            project_scoped_hits = await search.search(
                ResourceSearchRequest(
                    text="cooling pump",
                    scope=project_scope,
                    limit=3,
                )
            )
            topic_scoped_hits = await search.search(
                ResourceSearchRequest(
                    text="cooling pump",
                    scope=topic_scope,
                    limit=3,
                )
            )
            assert {item.resource_id for item in project_scoped_hits} == {
                project_id,
                entity_id,
            }
            assert {item.resource_id for item in topic_scoped_hits} == {
                topic_id,
                entity_id,
            }

            hits = await search.search(
                ResourceSearchRequest(
                    text="cooling pump",
                    embedding=(1.0, 0.0, 0.0),
                    embedding_model="integration-model-v1",
                    resource_types=frozenset({ResourceType("entity"), ResourceType("project")}),
                    statuses=frozenset({ResourceStatus("active")}),
                    limit=3,
                )
            )
            assert hits
            assert hits[0].resource_id == entity_id
            assert hits[0].lexical_rank is not None
            assert hits[0].semantic_rank is not None

            neighbors = await graph.find_neighbors(
                NeighborQuery(
                    frontier_resource_ids=(project_id,),
                    direction=Direction.OUTBOUND,
                )
            )
            assert neighbors == (key,)

            context = await graph.read_context(
                AuthorizedGraphContextRequest(
                    authorized_domain_resource_ids=frozenset({project_id, entity_id}),
                    connection_keys=(key,),
                )
            )
            assert {domain.resource_id for domain in context.domains} == {
                project_id,
                entity_id,
            }
            assert context.connections[0].key == key
            assert context.connections[0].provenance_refs == write.provenance_refs

            same_version_card = _search_card(
                entity_id,
                "entity",
                "Primary cooling pump refreshed",
                "entity-v1-refresh",
                projection_generation=2,
                owning_topic_resource_id=topic_id,
            )
            await projections.upsert_search_cards(
                SearchCardProjectionBatch(items=(same_version_card,))
            )
            stale_same_version_summary = await projections.replace_domain_summaries(
                DomainSummaryProjectionBatch(
                    items=(_summary(entity_id, "entity", "Late stale summary"),)
                )
            )
            assert (
                stale_same_version_summary.outcomes[0].status
                is ProjectionWriteStatus.STALE_REJECTED
            )

            updated_card = _search_card(
                entity_id,
                "entity",
                "Updated primary cooling pump",
                "entity-v2",
                source_version=2,
                projection_generation=2,
                owning_topic_resource_id=topic_id,
            )
            await projections.upsert_search_cards(SearchCardProjectionBatch(items=(updated_card,)))
            stale_embedding = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(_embedding(entity_id, (1.0, 0.0, 0.0), "entity-v1"),)
                )
            )
            assert stale_embedding.outcomes[0].status is ProjectionWriteStatus.STALE_REJECTED

            semantic_hits_while_pending = await search.search(
                ResourceSearchRequest(
                    embedding=(1.0, 0.0, 0.0),
                    embedding_model="integration-model-v1",
                    candidate_resource_ids=frozenset({entity_id}),
                    limit=1,
                )
            )
            assert semantic_hits_while_pending == ()

            fresh_embedding = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        _embedding(
                            entity_id,
                            (1.0, 0.0, 0.0),
                            "entity-v2",
                            source_version=2,
                            projection_generation=2,
                        ),
                    )
                )
            )
            assert fresh_embedding.outcomes[0].status is ProjectionWriteStatus.APPLIED

            replacement_claim = await semantic_source.claim(
                SemanticProjectionClaimRequest(
                    model_version="integration-model-v2",
                    # The integration database can contain unrelated Search Cards.
                    # Claim a bounded batch and assert membership instead of relying
                    # on global lexical ordering.
                    limit=500,
                    lease_seconds=30,
                )
            )
            assert replacement_claim.claim_token is not None
            assert entity_id in {item.resource_id for item in replacement_claim.items}
            model_replacement = await projections.replace_embeddings(
                EmbeddingProjectionBatch(
                    items=(
                        EmbeddingProjection(
                            resource_id=entity_id,
                            source_version=2,
                            embedding=(0.0, 1.0, 0.0),
                            model_version="integration-model-v2",
                            content_hash="entity-v2",
                            projection_generation=2,
                            claim_token=replacement_claim.claim_token,
                        ),
                    )
                )
            )
            assert model_replacement.outcomes[0].status is ProjectionWriteStatus.APPLIED
            await semantic_source.complete(
                ResolveSemanticProjectionClaim(
                    claim_token=replacement_claim.claim_token,
                    resource_ids=tuple(item.resource_id for item in replacement_claim.items),
                )
            )

            clear_result = await projections.clear_search_material(
                SearchMaterialClearBatch(
                    items=(
                        SearchMaterialClear(
                            resource_id=entity_id,
                            source_version=2,
                            projection_generation=3,
                        ),
                    )
                )
            )
            assert clear_result.outcomes[0].status is ProjectionWriteStatus.APPLIED
            cleared_records = await runtime.execute_read(
                """
                MATCH (resource:Resource {resource_id: $resource_id})
                OPTIONAL MATCH (resource)-[connection:CONNECTION]-()
                RETURN labels(resource) AS labels,
                       count(connection) AS connection_count
                """,
                {"resource_id": str(entity_id)},
            )
            assert len(cleared_records) == 1
            assert "Resource" in cleared_records[0]["labels"]
            assert "Domain" in cleared_records[0]["labels"]
            assert "SearchableResource" not in cleared_records[0]["labels"]
            assert cleared_records[0]["connection_count"] == 1
            assert await graph.find_neighbors(
                NeighborQuery(
                    frontier_resource_ids=(project_id,),
                    direction=Direction.OUTBOUND,
                )
            ) == (key,)

            entity_endpoint_v2 = ConnectionEndpoint(entity_id, ResourceType("entity"), 2)
            replacement_stub_id = ResourceId(f"{prefix}-replacement-stub")
            replacement_stub_endpoint = ConnectionEndpoint(
                replacement_stub_id, ResourceType("entity"), 1
            )
            missing_replacement = ConnectionKey(
                source_resource_id=project_id,
                connection_type_resource_id=connection_type_id,
                target_resource_id=replacement_stub_id,
            )
            stubbed_replacement = await commands.replace_connection(
                ConnectionReplacement(
                    current_key=key,
                    replacement_key=missing_replacement,
                    replacement_source=project_endpoint,
                    replacement_target=replacement_stub_endpoint,
                )
            )
            assert stubbed_replacement.status is ConnectionReplaceStatus.REPLACED
            replacement_stub_records = await runtime.execute_read(
                """
                MATCH (resource:Resource {resource_id: $resource_id})
                RETURN labels(resource) AS labels
                """,
                {"resource_id": str(replacement_stub_id)},
            )
            assert len(replacement_stub_records) == 1
            assert "Domain" in replacement_stub_records[0]["labels"]
            assert "SearchableResource" not in replacement_stub_records[0]["labels"]
            restored = await commands.replace_connection(
                ConnectionReplacement(
                    current_key=missing_replacement,
                    replacement_key=key,
                    replacement_source=project_endpoint,
                    replacement_target=entity_endpoint_v2,
                )
            )
            assert restored.status is ConnectionReplaceStatus.REPLACED
            assert await graph.find_neighbors(
                NeighborQuery(
                    frontier_resource_ids=(project_id,),
                    direction=Direction.OUTBOUND,
                )
            ) == (key,)

            replacement_key = ConnectionKey(
                source_resource_id=entity_id,
                connection_type_resource_id=connection_type_id,
                target_resource_id=project_id,
            )
            replaced = await commands.replace_connection(
                ConnectionReplacement(
                    current_key=key,
                    replacement_key=replacement_key,
                    replacement_source=entity_endpoint_v2,
                    replacement_target=project_endpoint,
                )
            )
            assert replaced.status is ConnectionReplaceStatus.REPLACED
            unchanged = await commands.replace_connection(
                ConnectionReplacement(
                    current_key=replacement_key,
                    replacement_key=replacement_key,
                    replacement_source=entity_endpoint_v2,
                    replacement_target=project_endpoint,
                )
            )
            assert unchanged.status is ConnectionReplaceStatus.UNCHANGED
            assert await graph.find_neighbors(
                NeighborQuery(
                    frontier_resource_ids=(entity_id,),
                    direction=Direction.OUTBOUND,
                )
            ) == (replacement_key,)

            remove_result = await commands.remove_connections((replacement_key,))
            assert remove_result[0].status is ConnectionRemoveStatus.REMOVED

            forward_write = ConnectionWrite(
                key=key,
                source=project_endpoint,
                target=entity_endpoint_v2,
            )
            reverse_write = ConnectionWrite(
                key=replacement_key,
                source=entity_endpoint_v2,
                target=project_endpoint,
            )
            to_reverse = ConnectionReplacement(
                current_key=key,
                replacement_key=replacement_key,
                replacement_source=entity_endpoint_v2,
                replacement_target=project_endpoint,
            )
            to_forward = ConnectionReplacement(
                current_key=replacement_key,
                replacement_key=key,
                replacement_source=project_endpoint,
                replacement_target=entity_endpoint_v2,
            )

            # Both structural keys exist before the race. Deterministic endpoint
            # locking must serialize the two inverse replacements; without it,
            # both transactions can observe their current edge and delete both.
            remaining: tuple[ConnectionKey, ...] = ()
            for _iteration in range(8):
                await commands.ensure_connections((forward_write, reverse_write))
                swap_outcomes = await asyncio.gather(
                    commands.replace_connection(to_reverse),
                    commands.replace_connection(to_forward),
                )
                assert {outcome.status for outcome in swap_outcomes} == {
                    ConnectionReplaceStatus.REPLACED
                }
                remaining = await graph.find_neighbors(
                    NeighborQuery(
                        frontier_resource_ids=(project_id, entity_id),
                        direction=Direction.OUTBOUND,
                    )
                )
                assert len(remaining) == 1
                assert remaining[0] in (key, replacement_key)
            final_remove = await commands.remove_connections(remaining)
            assert final_remove[0].status is ConnectionRemoveStatus.REMOVED

            await commands.ensure_connections((forward_write,))
            remove_outcomes, replace_outcome = await asyncio.gather(
                commands.remove_connections((key,)),
                commands.replace_connection(to_reverse),
            )
            remove_status = remove_outcomes[0].status
            assert (remove_status, replace_outcome.status) in (
                (
                    ConnectionRemoveStatus.REMOVED,
                    ConnectionReplaceStatus.NOT_FOUND,
                ),
                (
                    ConnectionRemoveStatus.NOT_FOUND,
                    ConnectionReplaceStatus.REPLACED,
                ),
            )
            remaining_after_remove_race = await graph.find_neighbors(
                NeighborQuery(
                    frontier_resource_ids=(project_id, entity_id),
                    direction=Direction.OUTBOUND,
                )
            )
            if replace_outcome.status is ConnectionReplaceStatus.REPLACED:
                assert remaining_after_remove_race == (replacement_key,)
                await commands.remove_connections(remaining_after_remove_race)
            else:
                assert remaining_after_remove_race == ()
        finally:
            await runtime.execute_write(
                "MATCH (resource:Resource) "
                "WHERE resource.resource_id STARTS WITH $prefix "
                "DETACH DELETE resource",
                {"prefix": prefix},
            )


def _search_card(
    resource_id: ResourceId,
    resource_type: str,
    search_text: str,
    content_hash: str,
    *,
    source_version: int = 1,
    projection_generation: int = 1,
    owning_topic_resource_id: ResourceId | None = None,
) -> SearchCardProjection:
    return SearchCardProjection(
        resource_id=resource_id,
        resource_type=ResourceType(resource_type),
        status=ResourceStatus("active"),
        source_version=source_version,
        search_text=search_text,
        content_hash=content_hash,
        generator_version="integration-generator-v1",
        projection_generation=projection_generation,
        owning_topic_resource_id=owning_topic_resource_id,
    )


def _embedding(
    resource_id: ResourceId,
    vector: tuple[float, ...],
    content_hash: str,
    *,
    source_version: int = 1,
    projection_generation: int = 1,
) -> EmbeddingProjection:
    return EmbeddingProjection(
        resource_id=resource_id,
        source_version=source_version,
        embedding=vector,
        model_version="integration-model-v1",
        content_hash=content_hash,
        projection_generation=projection_generation,
    )


def _summary(
    resource_id: ResourceId,
    resource_type: str,
    summary: str,
) -> DomainSummaryProjection:
    return DomainSummaryProjection(
        resource_id=resource_id,
        resource_type=ResourceType(resource_type),
        source_version=1,
        summary=summary,
        content_hash=f"summary:{resource_id}",
        model_version="integration-summary-model-v1",
        projection_generation=1,
        provenance_refs=(ProvenanceRef(resource_id, source_version=1),),
    )
