from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

from manju_backend.application import (
    ApplicationInvariantError,
    ApplicationServices,
    ResourceFinderDegradedReason,
    ResourceFinderInput,
    ResourceFinderMatchKind,
    ResourceFinderMode,
)
from manju_backend.ports import (
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    EmbeddingResult,
    ExactResourceLookupRequest,
    ExactResourceMatch,
    ExactResourceMatchKind,
    ResourceId,
    ResourceSearchHit,
    ResourceSearchRequest,
    ResourceSearchScopeRequest,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    ScopedExactResourceSearchRequest,
)
from manju_backend.ports.semantic_card_head import SemanticCardHead
from manju_database.postgresql.resource_exact_lookup import PostgresqlResourceExactLookup


@dataclass
class _FinderBackend:
    exact_matches: tuple[ExactResourceMatch, ...] = ()
    search_hits: tuple[ResourceSearchHit, ...] = ()
    lexical_hits: tuple[ResourceSearchHit, ...] | None = None
    semantic_hits: tuple[ResourceSearchHit, ...] | None = None
    resources: dict[ResourceId, ResourceSnapshot] = field(default_factory=dict)
    exact_calls: list[ExactResourceLookupRequest] = field(default_factory=list)
    search_calls: list[ResourceSearchRequest] = field(default_factory=list)
    resource_calls: list[tuple[ResourceId, ...]] = field(default_factory=list)
    scoped_exact_resource_ids: tuple[ResourceId, ...] = ()
    scope_calls: list[ScopedExactResourceSearchRequest] = field(default_factory=list)
    semantic_card_head_versions: dict[ResourceId, int] | None = None
    semantic_card_head_calls: list[tuple[ResourceId, ...]] = field(default_factory=list)

    async def find_exact_resources(
        self,
        request: ExactResourceLookupRequest,
    ) -> tuple[ExactResourceMatch, ...]:
        self.exact_calls.append(request)
        return self.exact_matches

    async def search(self, request: ResourceSearchRequest) -> tuple[ResourceSearchHit, ...]:
        self.search_calls.append(request)
        if request.embedding is not None and self.semantic_hits is not None:
            return self.semantic_hits
        if request.embedding is None and self.lexical_hits is not None:
            return self.lexical_hits
        return self.search_hits

    async def find_scoped_exact_resource_ids(
        self,
        request: ScopedExactResourceSearchRequest,
    ) -> tuple[ResourceId, ...]:
        self.scope_calls.append(request)
        return self.scoped_exact_resource_ids

    async def get_resources(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[ResourceSnapshot, ...]:
        self.resource_calls.append(resource_ids)
        return tuple(self.resources[item] for item in resource_ids if item in self.resources)

    async def get_semantic_card_heads(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[SemanticCardHead, ...]:
        self.semantic_card_head_calls.append(resource_ids)
        versions = self.semantic_card_head_versions
        if versions is None:
            versions = {}
            for hit in (*self.search_hits, *(self.lexical_hits or ()), *(self.semantic_hits or ())):
                versions[hit.resource_id] = max(
                    versions.get(hit.resource_id, 0),
                    hit.semantic_card_version,
                )
        return tuple(
            SemanticCardHead(resource_id, versions[resource_id])
            for resource_id in resource_ids
            if resource_id in versions
        )


class _StubRuntime:
    def __init__(self, records: tuple[dict[str, Any], ...]) -> None:
        self.records = records
        self.calls: list[tuple[str, Mapping[str, Any] | Sequence[Any] | None]] = []

    async def execute_read(
        self,
        query: str,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        self.calls.append((query, parameters))
        return self.records


@dataclass
class _EmbeddingProvider:
    result: EmbeddingResult | None = None
    unavailable: bool = False
    calls: list[EmbeddingRequest] = field(default_factory=list)

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        self.calls.append(request)
        if self.unavailable:
            raise EmbeddingProviderUnavailable("offline")
        if self.result is None:
            raise AssertionError("test provider has no result")
        return self.result


def test_exact_matches_short_circuit_neo4j_and_are_authoritatively_hydrated() -> None:
    project = _resource("Apollo", "project", name="Apollo")
    entity = _resource("entity-apollo", "entity", name="Apollo")
    backend = _FinderBackend(
        exact_matches=(
            ExactResourceMatch(
                project.resource_id,
                ExactResourceMatchKind.RESOURCE_ID,
                project.source_version,
            ),
            ExactResourceMatch(
                entity.resource_id,
                ExactResourceMatchKind.NAME,
                entity.source_version,
            ),
        ),
        resources={project.resource_id: project, entity.resource_id: entity},
    )

    result = asyncio.run(
        _services(backend).find_resources(
            ResourceFinderInput(
                query="  Apollo  ",
                resource_types=frozenset({ResourceType("project")}),
            )
        )
    )

    assert result.mode is ResourceFinderMode.EXACT
    assert result.semantic_available is False
    assert result.query == "Apollo"
    assert [item.resource.resource_id for item in result.items] == ["Apollo"]
    assert result.items[0].match_kind is ResourceFinderMatchKind.RESOURCE_ID_EXACT
    assert result.items[0].rank == 1
    assert backend.exact_calls[0].query == "Apollo"
    assert backend.search_calls == []


def test_exact_match_does_not_call_a_configured_embedding_provider() -> None:
    entity = _resource("pump-7", "entity", name="Pump 7")
    backend = _FinderBackend(
        exact_matches=(
            ExactResourceMatch(
                entity.resource_id,
                ExactResourceMatchKind.NAME,
                entity.source_version,
            ),
        ),
        resources={entity.resource_id: entity},
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((1.0, 0.0),)))

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(ResourceFinderInput(query="Pump 7"))
    )

    assert result.mode is ResourceFinderMode.EXACT
    assert result.semantic_available is True
    assert provider.calls == []
    assert backend.search_calls == []


@pytest.mark.parametrize("exact_source_version", [1, 2])
def test_stale_or_no_longer_exact_match_falls_through_to_lexical(
    exact_source_version: int,
) -> None:
    entity = _resource(
        "pump-7",
        "entity",
        name="Renamed pump",
        source_version=2,
    )
    backend = _FinderBackend(
        exact_matches=(
            ExactResourceMatch(
                entity.resource_id,
                ExactResourceMatchKind.NAME,
                exact_source_version,
            ),
        ),
        search_hits=(
            _search_hit(
                "pump-7",
                source_version=2,
                lexical_rank=1,
            ),
        ),
        resources={entity.resource_id: entity},
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((1.0, 0.0),)))

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(ResourceFinderInput(query="Pump 7"))
    )

    assert result.mode is ResourceFinderMode.LEXICAL
    assert result.items[0].match_kind is ResourceFinderMatchKind.LEXICAL
    assert provider.calls == []
    assert len(backend.search_calls) == 1
    assert backend.search_calls[0].text == "Pump 7"
    assert backend.search_calls[0].embedding is None


def test_lexical_miss_calls_embedding_and_returns_semantic_results() -> None:
    first = _resource("pump-semantic-1", "entity")
    second = _resource("pump-semantic-2", "entity")
    backend = _FinderBackend(
        lexical_hits=(),
        semantic_hits=(
            _search_hit(
                "pump-semantic-1",
                source_version=1,
                lexical_rank=None,
                semantic_rank=1,
            ),
            _search_hit(
                "pump-semantic-2",
                source_version=1,
                lexical_rank=None,
                semantic_rank=2,
            ),
        ),
        resources={first.resource_id: first, second.resource_id: second},
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((0.2, 0.8),)))

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(
            ResourceFinderInput(query="cooling water equipment")
        )
    )

    assert result.mode is ResourceFinderMode.SEMANTIC
    assert result.semantic_available is True
    assert result.degraded_reason is None
    assert [item.match_kind for item in result.items] == [
        ResourceFinderMatchKind.SEMANTIC,
        ResourceFinderMatchKind.SEMANTIC,
    ]
    assert provider.calls[0].texts == ("cooling water equipment",)
    assert len(backend.search_calls) == 2
    assert backend.search_calls[0].text == "cooling water equipment"
    assert backend.search_calls[0].embedding is None
    assert backend.search_calls[1].text is None
    assert backend.search_calls[1].embedding == (0.2, 0.8)
    assert backend.search_calls[1].embedding_model == "embed-v1"


def test_embedding_provider_failure_after_lexical_miss_returns_degraded_empty_result() -> None:
    backend = _FinderBackend(lexical_hits=())
    provider = _EmbeddingProvider(unavailable=True)

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(ResourceFinderInput(query="pump"))
    )

    assert result.mode is ResourceFinderMode.LEXICAL
    assert result.semantic_available is False
    assert result.degraded_reason is ResourceFinderDegradedReason.EMBEDDING_PROVIDER_UNAVAILABLE
    assert backend.search_calls[0].embedding is None
    assert len(backend.search_calls) == 1
    assert result.items == ()


def test_unconfigured_embedding_provider_is_reported_only_after_lexical_miss() -> None:
    backend = _FinderBackend(lexical_hits=())

    result = asyncio.run(
        _services(backend).find_resources(ResourceFinderInput(query="unknown equipment"))
    )

    assert result.mode is ResourceFinderMode.LEXICAL
    assert result.semantic_available is False
    assert (
        result.degraded_reason
        is ResourceFinderDegradedReason.EMBEDDING_PROVIDER_NOT_CONFIGURED
    )
    assert result.items == ()
    assert len(backend.search_calls) == 1


def test_configured_embedding_provider_is_not_called_when_lexical_stage_succeeds() -> None:
    entity = _resource("pump-lexical", "entity")
    backend = _FinderBackend(
        lexical_hits=(_search_hit("pump-lexical", source_version=1, lexical_rank=1),),
        resources={entity.resource_id: entity},
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((1.0, 0.0),)))

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(ResourceFinderInput(query="pump"))
    )

    assert result.mode is ResourceFinderMode.LEXICAL
    assert result.semantic_available is True
    assert result.degraded_reason is None
    assert result.items[0].match_kind is ResourceFinderMatchKind.LEXICAL
    assert provider.calls == []
    assert len(backend.search_calls) == 1


def test_stale_lexical_candidates_fall_through_to_semantic_stage() -> None:
    entity = _resource("pump-semantic", "entity", source_version=2)
    backend = _FinderBackend(
        lexical_hits=(
            _search_hit("pump-semantic", source_version=1, lexical_rank=1),
        ),
        semantic_hits=(
            _search_hit(
                "pump-semantic",
                source_version=2,
                lexical_rank=None,
                semantic_rank=1,
            ),
        ),
        resources={entity.resource_id: entity},
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((1.0, 0.0),)))

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(ResourceFinderInput(query="pump"))
    )

    assert result.mode is ResourceFinderMode.SEMANTIC
    assert result.items[0].match_kind is ResourceFinderMatchKind.SEMANTIC
    assert len(provider.calls) == 1
    assert len(backend.search_calls) == 2


def test_stale_semantic_card_head_falls_through_to_fresh_semantic_stage() -> None:
    entity = _resource("pump-semantic", "entity", source_version=2)
    backend = _FinderBackend(
        lexical_hits=(
            _search_hit(
                "pump-semantic",
                source_version=2,
                semantic_card_version=4,
                lexical_rank=1,
            ),
        ),
        semantic_hits=(
            _search_hit(
                "pump-semantic",
                source_version=2,
                semantic_card_version=5,
                lexical_rank=None,
                semantic_rank=1,
            ),
        ),
        resources={entity.resource_id: entity},
        semantic_card_head_versions={entity.resource_id: 5},
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((1.0, 0.0),)))

    result = asyncio.run(
        _services(backend, provider=provider).find_resources(ResourceFinderInput(query="pump"))
    )

    assert result.mode is ResourceFinderMode.SEMANTIC
    assert [item.resource.resource_id for item in result.items] == [entity.resource_id]
    assert backend.semantic_card_head_calls == [
        (entity.resource_id,),
        (entity.resource_id,),
    ]


def test_projected_search_drops_hit_when_authoritative_card_head_is_missing() -> None:
    entity = _resource("pump-lexical", "entity")
    backend = _FinderBackend(
        lexical_hits=(
            _search_hit(
                "pump-lexical",
                source_version=1,
                semantic_card_version=3,
                lexical_rank=1,
            ),
        ),
        resources={entity.resource_id: entity},
        semantic_card_head_versions={},
    )

    result = asyncio.run(
        _services(backend).find_resources(ResourceFinderInput(query="pump"))
    )

    assert result.mode is ResourceFinderMode.LEXICAL
    assert result.items == ()
    assert (
        result.degraded_reason
        is ResourceFinderDegradedReason.EMBEDDING_PROVIDER_NOT_CONFIGURED
    )


def test_scope_is_pushed_into_exact_and_lexical_queries_without_id_enumeration() -> None:
    project = _resource("project-a", "project")
    inside = _resource("entity-inside", "entity")
    outside = _resource("entity-outside", "entity")
    backend = _FinderBackend(
        # The ResourceSearch Port guarantees that scoped adapter results are
        # already inside the requested graph context.
        search_hits=(_search_hit("entity-inside", source_version=1, lexical_rank=1),),
        resources={
            project.resource_id: project,
            inside.resource_id: inside,
            outside.resource_id: outside,
        },
        scoped_exact_resource_ids=(inside.resource_id,),
    )

    result = asyncio.run(
        _services(backend).find_resources(
            ResourceFinderInput(query="pump", scope_resource_id=project.resource_id)
        )
    )

    expected_scope = frozenset({project.resource_id, inside.resource_id})
    assert backend.exact_calls[0].candidate_resource_ids == expected_scope
    assert backend.search_calls[0].candidate_resource_ids is None
    assert backend.search_calls[0].scope == ResourceSearchScopeRequest(
        project.resource_id,
        project.resource_type,
    )
    assert [item.resource.resource_id for item in result.items] == [inside.resource_id]
    assert backend.scope_calls[0].scope.root_resource_type == "project"


def test_scope_and_type_filters_are_preserved_across_lexical_and_semantic_stages() -> None:
    project = _resource("project-a", "project")
    entity = _resource("entity-inside", "entity")
    backend = _FinderBackend(
        lexical_hits=(),
        semantic_hits=(
            _search_hit(
                "entity-inside",
                source_version=1,
                lexical_rank=None,
                semantic_rank=1,
            ),
        ),
        resources={project.resource_id: project, entity.resource_id: entity},
        scoped_exact_resource_ids=(entity.resource_id,),
    )
    provider = _EmbeddingProvider(result=EmbeddingResult("embed-v1", ((0.5, 0.5),)))
    request = ResourceFinderInput(
        query="temperature equipment",
        resource_types=frozenset({ResourceType("entity")}),
        scope_resource_id=project.resource_id,
        limit=7,
    )

    result = asyncio.run(_services(backend, provider=provider).find_resources(request))

    expected_scope = ResourceSearchScopeRequest(
        project.resource_id,
        project.resource_type,
    )
    assert result.mode is ResourceFinderMode.SEMANTIC
    assert len(backend.search_calls) == 2
    for search_request in backend.search_calls:
        assert search_request.scope == expected_scope
        assert search_request.resource_types == frozenset({ResourceType("entity")})
        assert search_request.limit == 7


def test_lexical_candidates_drop_missing_and_stale_projection_hits() -> None:
    current = _resource("entity-current", "entity", source_version=2)
    stale = _resource("entity-stale", "entity", source_version=2)
    backend = _FinderBackend(
        search_hits=(
            _search_hit("entity-current", source_version=2, lexical_rank=2),
            _search_hit("entity-stale", source_version=1, lexical_rank=1),
            _search_hit("entity-missing", source_version=1, lexical_rank=3),
        ),
        resources={
            current.resource_id: current,
            stale.resource_id: stale,
        },
    )

    result = asyncio.run(
        _services(backend).find_resources(ResourceFinderInput(query="cooling pump"))
    )

    assert result.mode is ResourceFinderMode.LEXICAL
    assert result.semantic_available is False
    assert len(result.items) == 1
    assert result.items[0].resource.resource_id == "entity-current"
    assert result.items[0].rank == 1
    assert result.items[0].lexical_rank == 2
    request = backend.search_calls[0]
    assert request.text == "cooling pump"
    assert request.embedding is None


def test_projected_search_rejects_a_rank_from_an_unrequested_channel() -> None:
    entity = _resource("entity-semantic", "entity")
    backend = _FinderBackend(
        lexical_hits=(
            _search_hit(
                "entity-semantic",
                source_version=1,
                lexical_rank=None,
                semantic_rank=1,
            ),
        ),
        resources={entity.resource_id: entity},
    )

    with pytest.raises(
        ApplicationInvariantError,
        match="Resource Search returned a rank from an unrequested channel",
    ):
        asyncio.run(
            _services(backend).find_resources(ResourceFinderInput(query="cooling pump"))
        )


def test_postgresql_exact_lookup_prioritizes_id_then_normalized_name() -> None:
    runtime = _StubRuntime(
        (
            {"resource_id": "apollo", "match_kind": "resource_id", "source_version": 2},
            {"resource_id": "project-apollo", "match_kind": "name", "source_version": 3},
        )
    )
    adapter = PostgresqlResourceExactLookup(runtime)  # type: ignore[arg-type]

    matches = asyncio.run(
        adapter.find_exact_resources(
            ExactResourceLookupRequest(
                query="Apollo",
                resource_types=frozenset({ResourceType("project")}),
                limit=5,
            )
        )
    )

    assert [item.match_kind for item in matches] == [
        ExactResourceMatchKind.RESOURCE_ID,
        ExactResourceMatchKind.NAME,
    ]
    assert [item.source_version for item in matches] == [2, 3]
    query, parameters = runtime.calls[0]
    assert "resource_id = %(query)s" in query
    assert "lower(btrim(name)) = lower(%(query)s)" in query
    assert parameters == {
        "query": "Apollo",
        "resource_types": ["project"],
        "statuses": None,
        "candidate_resource_ids": None,
        "limit": 5,
    }


def _services(
    backend: _FinderBackend,
    *,
    provider: _EmbeddingProvider | None = None,
) -> ApplicationServices:
    return ApplicationServices(
        resource_registry=backend,  # type: ignore[arg-type]
        definition_catalog=backend,  # type: ignore[arg-type]
        domain_catalog=backend,  # type: ignore[arg-type]
        structured_entity_query=backend,  # type: ignore[arg-type]
        view_binding_catalog=backend,  # type: ignore[arg-type]
        modeling=backend,  # type: ignore[arg-type]
        resource_exact_lookup=backend,
        resource_search=backend,
        embedding_provider=provider,
        semantic_card_head_catalog=backend,
    )


def _resource(
    resource_id: str,
    resource_type: str,
    *,
    name: str | None = None,
    source_version: int = 1,
) -> ResourceSnapshot:
    return ResourceSnapshot(
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType(resource_type),
        name=name or resource_id,
        description="",
        status=ResourceStatus("active"),
        source_version=source_version,
    )


def _search_hit(
    resource_id: str,
    *,
    source_version: int,
    semantic_card_version: int = 1,
    lexical_rank: int | None,
    semantic_rank: int | None = None,
) -> ResourceSearchHit:
    return ResourceSearchHit(
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType("entity"),
        rank=1,
        source_version=source_version,
        semantic_card_version=semantic_card_version,
        lexical_rank=lexical_rank,
        semantic_rank=semantic_rank,
    )
