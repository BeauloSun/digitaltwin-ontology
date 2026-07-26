from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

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
    DomainSummaryProjection,
    DomainSummaryProjectionBatch,
    EmbeddingProjection,
    EmbeddingProjectionBatch,
    ProjectionWriteStatus,
    ProvenanceRef,
    ResourceId,
    ResourceIdentityProjection,
    ResourceIdentityProjectionBatch,
    ResourceSearchRequest,
    ResourceSearchScopeRequest,
    ResourceStatus,
    ResourceType,
    ScopedExactResourceSearchRequest,
    SearchCardProjection,
    SearchCardProjectionBatch,
    SearchMaterialClear,
    SearchMaterialClearBatch,
    SemanticCardProjection,
    SemanticCardProjectionBatch,
)
from manju_database.neo4j import (
    Neo4jConnectionCommands,
    Neo4jConnectionGraph,
    Neo4jResourceProjectionWriter,
    Neo4jResourceSearch,
    Neo4jSchemaManager,
)
from manju_database.neo4j._values import (
    decode_provenance_refs,
    encode_provenance_refs,
)


class _StubRuntime:
    def __init__(self) -> None:
        self.read_calls: list[tuple[str, dict[str, Any]]] = []
        self.write_calls: list[tuple[str, dict[str, Any]]] = []
        self.read_handler = lambda _query, _parameters: ()
        self.write_handler = lambda _query, _parameters: ()

    async def execute_read(
        self,
        query: str,
        parameters: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        values = dict(parameters or {})
        self.read_calls.append((query, values))
        return self.read_handler(query, values)

    async def execute_write(
        self,
        query: str,
        parameters: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        values = dict(parameters or {})
        self.write_calls.append((query, values))
        return self.write_handler(query, values)


def test_hybrid_resource_search_fuses_independent_ranks() -> None:
    runtime = _StubRuntime()

    def read(query: str, _parameters: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        if "db.index.fulltext.queryNodes" in query:
            return (
                _resource_record("a", "entity"),
                _resource_record("b", "entity"),
            )
        assert "VECTOR INDEX resource_search_embedding" in query
        return (
            _resource_record("b", "entity"),
            _resource_record("c", "project"),
        )

    runtime.read_handler = read
    search = Neo4jResourceSearch(runtime)  # type: ignore[arg-type]

    hits = asyncio.run(
        search.search(
            ResourceSearchRequest(
                text="Pump && Valve/A",
                embedding=(1.0, 0.0, 0.0),
                embedding_model="model-v1",
                resource_types=frozenset({ResourceType("entity"), ResourceType("project")}),
                statuses=frozenset({ResourceStatus("active")}),
                limit=3,
            )
        )
    )

    assert [hit.resource_id for hit in hits] == ["b", "a", "c"]
    assert hits[0].lexical_rank == 2
    assert hits[0].semantic_rank == 1
    fulltext_call = next(
        call for call in runtime.read_calls if "db.index.fulltext.queryNodes" in call[0]
    )
    assert fulltext_call[1]["text"] == r"pump \&& valve\/a"
    vector_call = next(call for call in runtime.read_calls if "VECTOR INDEX" in call[0])
    assert "resource.resource_type IN $resource_types" in vector_call[0]
    assert "resource.status = $status" in vector_call[0]


def test_hybrid_resource_search_discards_ranks_from_older_channel_versions() -> None:
    runtime = _StubRuntime()

    def read(query: str, _parameters: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        if "db.index.fulltext.queryNodes" in query:
            return (
                _resource_record("semantic-current", "entity", source_version=1),
                _resource_record("lexical-current", "entity", source_version=2),
            )
        return (
            _resource_record("semantic-current", "entity", source_version=2),
            _resource_record("lexical-current", "entity", source_version=1),
        )

    runtime.read_handler = read
    search = Neo4jResourceSearch(runtime)  # type: ignore[arg-type]

    hits = asyncio.run(
        search.search(
            ResourceSearchRequest(
                text="pump",
                embedding=(1.0, 0.0),
                embedding_model="model-v1",
                limit=2,
            )
        )
    )

    assert [hit.resource_id for hit in hits] == ["semantic-current", "lexical-current"]
    assert hits[0].source_version == 2
    assert hits[0].lexical_rank is None
    assert hits[0].semantic_rank == 1
    assert hits[1].source_version == 2
    assert hits[1].lexical_rank == 2
    assert hits[1].semantic_rank is None


def test_hybrid_resource_search_fences_same_source_different_card_versions() -> None:
    runtime = _StubRuntime()

    def read(query: str, _parameters: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        if "db.index.fulltext.queryNodes" in query:
            return (
                _resource_record(
                    "pump",
                    "entity",
                    source_version=2,
                    semantic_card_version=4,
                ),
            )
        return (
            _resource_record(
                "pump",
                "entity",
                source_version=2,
                semantic_card_version=5,
            ),
        )

    runtime.read_handler = read
    search = Neo4jResourceSearch(runtime)  # type: ignore[arg-type]

    hits = asyncio.run(
        search.search(
            ResourceSearchRequest(
                text="pump",
                embedding=(1.0, 0.0),
                embedding_model="model-v1",
                limit=1,
            )
        )
    )

    assert len(hits) == 1
    assert hits[0].source_version == 2
    assert hits[0].semantic_card_version == 5
    assert hits[0].lexical_rank is None
    assert hits[0].semantic_rank == 1


def test_candidate_scoped_vector_search_is_exact_and_bounded() -> None:
    runtime = _StubRuntime()
    search = Neo4jResourceSearch(runtime, max_candidate_resource_ids=2)  # type: ignore[arg-type]
    request = ResourceSearchRequest(
        embedding=(1.0, 0.0),
        embedding_model="model-v1",
        candidate_resource_ids=frozenset({ResourceId("a"), ResourceId("b")}),
        limit=1,
    )

    assert asyncio.run(search.search(request)) == ()
    assert len(runtime.read_calls) == 1
    assert "vector.similarity.cosine" in runtime.read_calls[0][0]
    assert "VECTOR INDEX" not in runtime.read_calls[0][0]

    with pytest.raises(ValueError, match="exact search limit"):
        asyncio.run(
            search.search(
                ResourceSearchRequest(
                    embedding=(1.0, 0.0),
                    embedding_model="model-v1",
                    candidate_resource_ids=frozenset(
                        {ResourceId("a"), ResourceId("b"), ResourceId("c")}
                    ),
                )
            )
        )


def test_topic_scope_and_scoped_lexical_ranking_are_structurally_prefiltered() -> None:
    runtime = _StubRuntime()

    def read(query: str, _parameters: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        if "$exact_text" in query:
            return ({"resource_id": "entity-owned"},)
        return (_resource_record("entity-owned", "entity"),)

    runtime.read_handler = read
    search = Neo4jResourceSearch(runtime)  # type: ignore[arg-type]

    scope = ResourceSearchScopeRequest(
        root_resource_id=ResourceId("topic-1"),
        root_resource_type=ResourceType("topic"),
    )
    exact_ids = asyncio.run(
        search.find_scoped_exact_resource_ids(
            ScopedExactResourceSearchRequest(
                query="Cooling Pump",
                scope=scope,
                limit=5,
            )
        )
    )
    hits = asyncio.run(
        search.search(
            ResourceSearchRequest(
                text="Cooling Pump",
                scope=scope,
                limit=5,
            )
        )
    )

    exact_query, exact_parameters = runtime.read_calls[0]
    assert "owned.owning_topic_resource_id = root.resource_id" in exact_query
    assert "MATCH (root)-[:CONNECTION]-(neighbor" in exact_query
    assert "UNWIND" not in exact_query
    assert exact_parameters["candidate_limit"] == 5
    assert exact_ids == (ResourceId("entity-owned"),)
    lexical_query, lexical_parameters = runtime.read_calls[1]
    assert "MATCH (root:Resource:Domain" in lexical_query
    assert "UNWIND $candidate_resource_ids" not in lexical_query
    assert "db.index.fulltext.queryNodes" not in lexical_query
    assert "token_matches > 0" in lexical_query
    assert "reduce(" in lexical_query
    assert lexical_parameters["scope_root_resource_id"] == "topic-1"
    assert lexical_parameters["lexical_tokens"] == ["cooling", "pump"]
    assert hits[0].resource_id == "entity-owned"


def test_global_fulltext_filters_before_the_bounded_result_selection() -> None:
    runtime = _StubRuntime()
    search = Neo4jResourceSearch(runtime)  # type: ignore[arg-type]

    asyncio.run(
        search.search(
            ResourceSearchRequest(
                text="pump",
                resource_types=frozenset({ResourceType("entity")}),
                statuses=frozenset({ResourceStatus("active")}),
                limit=5,
            )
        )
    )

    query, parameters = runtime.read_calls[0]
    procedure_call = query.split("YIELD", maxsplit=1)[0]
    assert "candidate_limit" not in procedure_call
    assert "resource.resource_type IN $resource_types" in query
    assert "resource.status IN $statuses" in query
    assert "resource.search_card_source_version = resource.source_version" in query
    assert parameters["candidate_limit"] == 20


def test_vector_index_has_explicit_rebuild_that_clears_rebuildable_embeddings() -> None:
    runtime = _StubRuntime()
    manager = Neo4jSchemaManager(runtime, vector_dimensions=768)  # type: ignore[arg-type]

    asyncio.run(manager.rebuild_resource_vector_index())

    queries = [query for query, _parameters in runtime.write_calls]
    assert queries[0] == "DROP INDEX resource_search_embedding IF EXISTS"
    assert "REMOVE resource.embedding" in queries[1]
    clear_predicates = queries[1].split("REMOVE", maxsplit=1)[0]
    assert "resource.embedding_retry_after IS NOT NULL" in clear_predicates
    assert "resource.embedding_error_model IS NOT NULL" in clear_predicates
    assert "resource.embedding_lease_until IS NOT NULL" in clear_predicates
    assert "`vector.dimensions`: 768" in queries[2]


def test_resource_search_bounds_result_and_expanded_candidate_limits() -> None:
    runtime = _StubRuntime()
    search = Neo4jResourceSearch(  # type: ignore[arg-type]
        runtime,
        candidate_pool_multiplier=4,
        max_result_limit=2,
        max_candidate_limit=6,
    )

    with pytest.raises(ValueError, match="limit exceeds adapter limit"):
        asyncio.run(search.search(ResourceSearchRequest(text="pump", limit=3)))
    with pytest.raises(ValueError, match="expanded candidate limit"):
        asyncio.run(search.search(ResourceSearchRequest(text="pump", limit=2)))
    assert runtime.read_calls == []


def test_search_card_projection_reuses_embedding_only_for_unchanged_content() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: tuple(
        {"resource_id": item["resource_id"], "status": "applied"} for item in parameters["items"]
    )
    writer = Neo4jResourceProjectionWriter(runtime)  # type: ignore[arg-type]

    result = asyncio.run(
        writer.upsert_search_cards(
            SearchCardProjectionBatch(
                items=(
                    SearchCardProjection(
                        resource_id=ResourceId("entity-1"),
                        resource_type=ResourceType("entity"),
                        status=ResourceStatus("active"),
                        source_version=1,
                        search_text="Pump",
                        content_hash="card-v1",
                        generator_version="mechanical-v1",
                        projection_generation=1,
                        owning_topic_resource_id=ResourceId("topic-1"),
                    ),
                )
            )
        )
    )

    assert result.outcomes[0].status is ProjectionWriteStatus.APPLIED
    query, parameters = runtime.write_calls[0]
    assert "MERGE (resource:Resource {resource_id: item.resource_id})" in query
    assert "THEN 'identity_conflict'" in query
    assert "SET resource:SearchableResource" in query
    assert "same_semantic_input" in query
    assert "has_reusable_embedding" in query
    assert "resource.search_card_content_hash = item.content_hash" in query
    assert "SET resource.embedding_source_version = item.source_version" in query
    # A changed content hash still clears the vector, lease, and retry state in
    # the same guarded write; the conditional branch is not a global preserve.
    assert "REMOVE resource.embedding" in query
    assert "resource.embedding_claim_token" in query
    assert "WHEN outcome = 'applied' AND NOT same_semantic_input" in query
    assert "REMOVE resource:Domain" in query
    assert parameters["items"][0]["is_domain"] is True
    assert parameters["items"][0]["owning_topic_resource_id"] == "topic-1"


def test_resource_identity_projection_advances_identity_without_writing_search_material() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: tuple(
        {"resource_id": item["resource_id"], "status": "applied"} for item in parameters["items"]
    )
    writer = Neo4jResourceProjectionWriter(runtime)  # type: ignore[arg-type]

    result = asyncio.run(
        writer.upsert_resource_identities(
            ResourceIdentityProjectionBatch(
                items=(
                    ResourceIdentityProjection(
                        resource_id=ResourceId("entity-1"),
                        resource_type=ResourceType("entity"),
                        source_version=2,
                    ),
                )
            )
        )
    )

    assert result.outcomes[0].status is ProjectionWriteStatus.APPLIED
    query, parameters = runtime.write_calls[0]
    assert "MERGE (resource:Resource" in query
    assert "resource.source_version = item.source_version" in query
    assert "SearchableResource" not in query
    assert "search_text" not in query
    assert parameters["items"] == [
        {
            "resource_id": "entity-1",
            "resource_type": "entity",
            "source_version": 2,
            "is_domain": True,
        }
    ]


def test_semantic_card_projection_sets_summary_and_embedding_input_atomically() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: tuple(
        {"resource_id": item["resource_id"], "status": "applied"} for item in parameters["items"]
    )
    writer = Neo4jResourceProjectionWriter(runtime)  # type: ignore[arg-type]

    result = asyncio.run(
        writer.upsert_semantic_cards(
            SemanticCardProjectionBatch(
                items=(
                    SemanticCardProjection(
                        resource_id=ResourceId("entity-1"),
                        resource_type=ResourceType("entity"),
                        status=ResourceStatus("active"),
                        source_version=3,
                        card_version=7,
                        schema_version=1,
                        name="Cooling Pump",
                        summary="Cooling-water circulation pump.",
                        aliases=("P-101",),
                        keywords=("cooling", "pump"),
                        search_text=(
                            "entity-1\nCooling Pump\nP-101\ncooling\npump\n"
                            "Cooling-water circulation pump."
                        ),
                        embedding_text=(
                            "Cooling Pump\nCooling-water circulation pump.\nP-101\ncooling\npump"
                        ),
                        source_input_hash="sha256:source",
                        card_content_hash="sha256:card",
                        embedding_content_hash="sha256:embedding",
                        generator_profile_hash="sha256:profile",
                        generator_version="semantic-card-v1",
                        provider="openai-compatible",
                        model="summary-v1",
                        prompt_version="semantic-card-summary-v1",
                        provenance_refs=(ProvenanceRef(ResourceId("entity-1"), 3),),
                        owning_topic_resource_id=ResourceId("topic-1"),
                    ),
                )
            )
        )
    )

    assert result.outcomes[0].status is ProjectionWriteStatus.APPLIED
    query, parameters = runtime.write_calls[0]
    assert "resource.summary = item.summary" in query
    assert "resource.embedding_text = item.embedding_text" in query
    assert "resource.semantic_card_content_hash = item.card_content_hash" in query
    assert "resource.search_card_content_hash = item.embedding_content_hash" in query
    assert "resource.search_card_projection_generation = item.card_version" in query
    assert "same_embedding_input" in query
    assert (
        "coalesce(resource.search_card_content_hash = item.embedding_content_hash, false)"
        in query
    )
    assert "resource.embedding_claim_token" in query
    assert "WHEN outcome = 'applied' AND NOT same_embedding_input" in query
    unchanged_branch = (
        "WHEN resource.semantic_card_version = item.card_version\n"
        "            AND resource.semantic_card_content_hash = item.card_content_hash"
    )
    same_version_fence = (
        "WHEN resource.semantic_card_version = item.card_version\n"
        "         THEN 'stale_rejected'"
    )
    assert unchanged_branch in query
    assert same_version_fence in query
    assert query.index(unchanged_branch) < query.index(same_version_fence)
    item = parameters["items"][0]
    assert item["card_version"] == 7
    assert item["summary"] == "Cooling-water circulation pump."
    assert item["aliases"] == ["P-101"]
    assert item["keywords"] == ["cooling", "pump"]
    assert item["embedding_content_hash"] == "sha256:embedding"
    assert decode_provenance_refs(item["provenance_refs"], owner="test") == (
        ProvenanceRef(ResourceId("entity-1"), 3),
    )


def test_connection_graph_carries_semantic_card_version_with_summary() -> None:
    runtime = _StubRuntime()
    runtime.read_handler = lambda query, _parameters: (
        (
            {
                "resource_id": "entity-1",
                "resource_type": "entity",
                "source_version": 3,
                "semantic_card_version": 7,
                "summary": "Cooling-water circulation pump.",
                "owning_topic_resource_id": "topic-1",
                "provenance_refs": [],
            },
        )
        if "UNWIND $resource_ids AS resource_id" in query
        else ()
    )
    graph = Neo4jConnectionGraph(runtime)  # type: ignore[arg-type]

    context = asyncio.run(
        graph.read_context(
            AuthorizedGraphContextRequest(
                authorized_domain_resource_ids=frozenset({ResourceId("entity-1")})
            )
        )
    )

    assert context.domains[0].semantic_card_version == 7
    assert context.domains[0].summary == "Cooling-water circulation pump."
    query, _parameters = runtime.read_calls[0]
    assert "domain.semantic_card_version AS semantic_card_version" in query


def test_clear_removes_only_searchable_projection_from_resource_identity() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: tuple(
        {"resource_id": item["resource_id"], "status": "applied"} for item in parameters["items"]
    )
    writer = Neo4jResourceProjectionWriter(runtime)  # type: ignore[arg-type]

    result = asyncio.run(
        writer.clear_search_material(
            SearchMaterialClearBatch(
                items=(
                    SearchMaterialClear(
                        resource_id=ResourceId("entity-1"),
                        source_version=2,
                        projection_generation=3,
                    ),
                )
            )
        )
    )

    assert result.outcomes[0].status is ProjectionWriteStatus.APPLIED
    query, parameters = runtime.write_calls[0]
    assert "OPTIONAL MATCH (resource:Resource" in query
    assert "REMOVE resource:SearchableResource" in query
    assert "NOT (resource:SearchableResource)" in query
    assert "REMOVE resource:Domain" not in query
    assert "REMOVE resource:Resource" not in query
    assert "DELETE resource" not in query
    assert parameters["items"] == [
        {
            "resource_id": "entity-1",
            "source_version": 2,
            "projection_generation": 3,
        }
    ]


def test_dependent_projections_require_the_current_search_card_epoch() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: tuple(
        {"resource_id": item["resource_id"], "status": "stale_rejected"}
        for item in parameters["items"]
    )
    writer = Neo4jResourceProjectionWriter(runtime)  # type: ignore[arg-type]

    embedding_result = asyncio.run(
        writer.replace_embeddings(
            EmbeddingProjectionBatch(
                items=(
                    EmbeddingProjection(
                        resource_id=ResourceId("entity-1"),
                        source_version=1,
                        embedding=(1.0, 0.0),
                        model_version="embedding-v1",
                        content_hash="card-v1",
                        projection_generation=1,
                    ),
                )
            )
        )
    )
    summary_result = asyncio.run(
        writer.replace_domain_summaries(
            DomainSummaryProjectionBatch(
                items=(
                    DomainSummaryProjection(
                        resource_id=ResourceId("entity-1"),
                        resource_type=ResourceType("entity"),
                        source_version=1,
                        summary="Pump summary",
                        content_hash="summary-v1",
                        model_version="summary-v1",
                        projection_generation=1,
                        provenance_refs=(ProvenanceRef(ResourceId("entity-1"), 1),),
                    ),
                )
            )
        )
    )

    assert embedding_result.outcomes[0].status is ProjectionWriteStatus.STALE_REJECTED
    assert summary_result.outcomes[0].status is ProjectionWriteStatus.STALE_REJECTED
    for query, _parameters in runtime.write_calls:
        assert "resource.search_card_projection_generation" in query
        assert "< item.projection_generation" in query
        assert "> item.projection_generation" in query


def test_embedding_model_replacement_is_guarded_by_the_current_semantic_lease() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: tuple(
        {"resource_id": item["resource_id"], "status": "applied"} for item in parameters["items"]
    )
    writer = Neo4jResourceProjectionWriter(runtime)  # type: ignore[arg-type]

    result = asyncio.run(
        writer.replace_embeddings(
            EmbeddingProjectionBatch(
                items=(
                    EmbeddingProjection(
                        resource_id=ResourceId("entity-1"),
                        source_version=2,
                        embedding=(0.0, 1.0),
                        model_version="embedding-v2",
                        content_hash="card-v2",
                        projection_generation=2,
                        claim_token="lease-v2",
                    ),
                )
            )
        )
    )

    assert result.outcomes[0].status is ProjectionWriteStatus.APPLIED
    query, parameters = runtime.write_calls[0]
    assert "resource.embedding_claim_token" in query
    assert "resource.embedding_claim_model" in query
    assert "resource.embedding_lease_until > datetime()" in query
    assert "can_carry_leased_result" in query
    assert "resource.search_card_content_hash = item.content_hash" in query
    assert "resource.embedding_source_version = resource.source_version" in query
    assert (
        "resource.embedding_projection_generation =\n"
        "          resource.search_card_projection_generation"
    ) in query
    assert "item.claim_token IS NULL" in query
    assert parameters["items"][0]["claim_token"] == "lease-v2"


def test_connection_command_encodes_provenance_without_connection_id() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: (
        {
            **parameters["connections"][0],
            "status": "created",
        },
    )
    commands = Neo4jConnectionCommands(runtime)  # type: ignore[arg-type]
    key = ConnectionKey(
        source_resource_id=ResourceId("project-1"),
        connection_type_resource_id=ResourceId("type-1"),
        target_resource_id=ResourceId("entity-1"),
    )

    outcomes = asyncio.run(
        commands.ensure_connections(
            (
                ConnectionWrite(
                    key=key,
                    source=ConnectionEndpoint(ResourceId("project-1"), ResourceType("project"), 2),
                    target=ConnectionEndpoint(ResourceId("entity-1"), ResourceType("entity"), 3),
                    provenance_refs=(ProvenanceRef(ResourceId("source-1"), 3, "row:4"),),
                ),
            )
        )
    )

    assert outcomes[0].status is ConnectionWriteStatus.CREATED
    query, parameters = runtime.write_calls[0]
    assert "connection_type_resource_id" in query
    assert "connection_id" not in query
    assert "ON MATCH SET" not in query
    assert "source._connection_write_serial" in query
    assert "MERGE (source:Resource" in query
    assert "SET source:Domain" in query
    assert "SearchableResource" not in query
    assert parameters["connections"][0]["source_resource_type"] == "project"
    assert parameters["connections"][0]["source_version"] == 2
    assert parameters["connections"][0]["target_resource_type"] == "entity"
    assert parameters["connections"][0]["target_version"] == 3
    assert decode_provenance_refs(
        parameters["connections"][0]["provenance_refs"], owner="test"
    ) == (ProvenanceRef(ResourceId("source-1"), 3, "row:4"),)


def test_connection_remove_matches_the_exact_structural_key() -> None:
    runtime = _StubRuntime()
    runtime.write_handler = lambda _query, parameters: (
        {**parameters["connection_keys"][0], "status": "not_found"},
    )
    commands = Neo4jConnectionCommands(runtime)  # type: ignore[arg-type]
    key = ConnectionKey(
        ResourceId("z-project"),
        ResourceId("type-1"),
        ResourceId("a-entity"),
    )

    outcomes = asyncio.run(commands.remove_connections((key,)))

    assert outcomes[0].key == key
    assert outcomes[0].status is ConnectionRemoveStatus.NOT_FOUND
    query, parameters = runtime.write_calls[0]
    assert "ORDER BY endpoint.resource_id" in query
    assert query.index("SET endpoint._connection_write_serial") < query.index(
        "OPTIONAL MATCH (source"
    )
    assert parameters["connection_keys"][0] == {
        "ordinal": 0,
        "source_resource_id": "z-project",
        "connection_type_resource_id": "type-1",
        "target_resource_id": "a-entity",
    }


def test_connection_replace_is_one_create_before_delete_transaction() -> None:
    runtime = _StubRuntime()

    def write(_query: str, parameters: dict[str, Any]) -> tuple[dict[str, Any], ...]:
        current = parameters["current"]
        replacement = parameters["replacement"]
        return (
            {
                "current_source_resource_id": current["source_resource_id"],
                "current_connection_type_resource_id": current["connection_type_resource_id"],
                "current_target_resource_id": current["target_resource_id"],
                "replacement_source_resource_id": replacement["source_resource_id"],
                "replacement_connection_type_resource_id": replacement[
                    "connection_type_resource_id"
                ],
                "replacement_target_resource_id": replacement["target_resource_id"],
                "status": "replaced",
            },
        )

    runtime.write_handler = write
    commands = Neo4jConnectionCommands(runtime)  # type: ignore[arg-type]
    current = ConnectionKey(ResourceId("a"), ResourceId("type-1"), ResourceId("b"))
    replacement = ConnectionKey(ResourceId("a"), ResourceId("type-2"), ResourceId("c"))

    outcome = asyncio.run(
        commands.replace_connection(
            ConnectionReplacement(
                current_key=current,
                replacement_key=replacement,
                replacement_source=ConnectionEndpoint(ResourceId("a"), ResourceType("entity"), 4),
                replacement_target=ConnectionEndpoint(ResourceId("c"), ResourceType("project"), 5),
            )
        )
    )

    assert outcome.current_key == current
    assert outcome.replacement_key == replacement
    assert outcome.status is ConnectionReplaceStatus.REPLACED
    assert len(runtime.write_calls) == 1
    query, parameters = runtime.write_calls[0]
    assert "ORDER BY endpoint.resource_id" in query
    assert query.index("SET endpoint._connection_write_serial") < query.index(
        "OPTIONAL MATCH (source"
    )
    assert query.index("MERGE (replacement_source)") < query.index("DELETE connection")
    assert "MERGE (replacement_source:Resource" in query
    assert "endpoint_type_conflict" in query
    assert "connection_id" not in query
    assert parameters == {
        "current": {
            "source_resource_id": "a",
            "connection_type_resource_id": "type-1",
            "target_resource_id": "b",
        },
        "replacement": {
            "source_resource_id": "a",
            "connection_type_resource_id": "type-2",
            "target_resource_id": "c",
            "source_resource_type": "entity",
            "source_version": 4,
            "target_resource_type": "project",
            "target_version": 5,
        },
    }


def test_schema_v2_uses_resource_identity_and_filterable_vector_index_contract() -> None:
    runtime = _StubRuntime()
    runtime.read_handler = _schema_records
    schema = Neo4jSchemaManager(runtime, vector_dimensions=3)  # type: ignore[arg-type]

    inspection = asyncio.run(schema.migrate())

    assert inspection.ready
    resource_constraint = next(
        query for query, _ in runtime.write_calls if "CREATE CONSTRAINT" in query
    )
    assert "FOR (resource:Resource)" in resource_constraint
    vector_ddl = next(query for query, _ in runtime.write_calls if "VECTOR INDEX" in query)
    assert vector_ddl.lstrip().startswith("CYPHER 25")
    assert "indexProvider" not in vector_ddl
    assert "resource.resource_type" in vector_ddl
    assert "resource.status" in vector_ddl
    assert "resource.embedding_model" in vector_ddl
    assert "resource.resource_id" not in vector_ddl


def test_provenance_codec_is_deterministic() -> None:
    references = (
        ProvenanceRef(ResourceId("b"), 2, "row:2"),
        ProvenanceRef(ResourceId("a"), 1, None),
    )

    encoded = encode_provenance_refs(references)

    assert decode_provenance_refs(encoded, owner="test") == tuple(
        sorted(references, key=lambda item: str(item.resource_id))
    )


def _resource_record(
    resource_id: str,
    resource_type: str,
    *,
    source_version: int = 1,
    semantic_card_version: int = 1,
) -> dict[str, Any]:
    return {
        "resource_id": resource_id,
        "resource_type": resource_type,
        "source_version": source_version,
        "semantic_card_version": semantic_card_version,
    }


def _schema_records(
    query: str,
    _parameters: dict[str, Any],
) -> tuple[dict[str, Any], ...]:
    if "SHOW CONSTRAINTS" in query:
        return (
            {
                "name": "resource_resource_id_unique",
                "type": "NODE_PROPERTY_UNIQUENESS",
                "entityType": "NODE",
                "labelsOrTypes": ["Resource"],
                "properties": ["resource_id"],
            },
        )
    if "SHOW INDEXES" in query:
        return (
            {
                "name": "resource_search_fulltext",
                "type": "FULLTEXT",
                "entityType": "NODE",
                "labelsOrTypes": ["SearchableResource"],
                "properties": ["search_text"],
                "state": "ONLINE",
                "populationPercent": 100.0,
                "indexProvider": "fulltext-1.0",
                "options": {},
            },
            {
                "name": "resource_search_embedding",
                "type": "VECTOR",
                "entityType": "NODE",
                "labelsOrTypes": ["SearchableResource"],
                "properties": [
                    "embedding",
                    "resource_type",
                    "status",
                    "embedding_model",
                ],
                "state": "ONLINE",
                "populationPercent": 100.0,
                "indexProvider": "vector-2026.06",
                "options": {
                    "indexConfig": {
                        "vector.dimensions": 3,
                        "vector.similarity_function": "COSINE",
                    }
                },
            },
        )
    raise AssertionError(f"unexpected read query: {query}")
