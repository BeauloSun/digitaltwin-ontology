"""Neo4j adapter for lexical, semantic, and hybrid Resource addressing."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any

from manju_backend.ports.resource_search import (
    ResourceSearchHit,
    ResourceSearchRequest,
    ScopedExactResourceSearchRequest,
)
from manju_backend.ports.types import ResourceId, ResourceType
from manju_database.neo4j.runtime import Neo4jRuntime
from manju_database.neo4j.schema import RESOURCE_FULLTEXT_INDEX, RESOURCE_VECTOR_INDEX

# Index names are schema-owned identifiers and therefore cannot be supplied by a
# request.  In particular, Cypher 25 SEARCH does not allow the vector index name
# to be parameterized.  Keeping the complete query fixed prevents a filter value
# from ever becoming executable Cypher.
_FULLTEXT_QUERY = f"""
CYPHER 25
CALL db.index.fulltext.queryNodes(
    '{RESOURCE_FULLTEXT_INDEX}',
    $text
)
YIELD node AS resource, score
WHERE resource:SearchableResource
  AND resource.search_card_source_version = resource.source_version
  AND resource.semantic_card_version IS NOT NULL
  AND (size($resource_types) = 0 OR resource.resource_type IN $resource_types)
  AND (size($statuses) = 0 OR resource.status IN $statuses)
RETURN resource.resource_id AS resource_id,
       resource.resource_type AS resource_type,
       resource.source_version AS source_version,
       resource.semantic_card_version AS semantic_card_version
ORDER BY score DESC, resource.resource_id ASC
LIMIT $candidate_limit
"""

# Supplying a limit to queryNodes would select a global top-k before the type and
# status predicates.  Leaving the procedure unbounded lets the downstream WHERE
# and LIMIT select the first candidate_limit eligible rows without recall loss.

# A caller-supplied candidate set is already an exact bounded scope, normally
# produced by an ACL filter.  Rank literal token coverage inside that set so an
# unrelated global full-text top-k cannot consume the scoped candidate budget.
_ID_SCOPED_LEXICAL_QUERY = """
CYPHER 25
UNWIND $candidate_resource_ids AS candidate_resource_id
MATCH (resource:SearchableResource {resource_id: candidate_resource_id})
WHERE resource.search_card_source_version = resource.source_version
  AND resource.semantic_card_version IS NOT NULL
  AND (size($resource_types) = 0 OR resource.resource_type IN $resource_types)
  AND (size($statuses) = 0 OR resource.status IN $statuses)
WITH resource, toLower(resource.search_text) AS search_text,
     $lexical_tokens AS tokens, toLower($text) AS phrase
WHERE size(tokens) > 0
WITH resource,
     search_text,
     phrase,
     reduce(
         token_matches = 0,
         token IN tokens |
         token_matches + CASE WHEN search_text CONTAINS token THEN 1 ELSE 0 END
     ) AS token_matches
WHERE token_matches > 0
WITH resource,
     token_matches + CASE WHEN search_text CONTAINS phrase THEN 1000 ELSE 0 END AS score
RETURN resource.resource_id AS resource_id,
       resource.resource_type AS resource_type,
       resource.source_version AS source_version,
       resource.semantic_card_version AS semantic_card_version
ORDER BY score DESC, resource.resource_id ASC
LIMIT $candidate_limit
"""

_GRAPH_SCOPED_EXACT_QUERY = """
CYPHER 25
MATCH (root:Resource:Domain {resource_id: $scope_root_resource_id})
WHERE root.resource_type = $scope_root_resource_type
CALL (root) {
    RETURN root AS resource
    UNION
    MATCH (root)-[:CONNECTION]-(neighbor:Resource:Domain)
    RETURN neighbor AS resource
    UNION
    WITH root
    WHERE $scope_root_resource_type = 'topic'
    MATCH (owned:Resource:Domain)
    WHERE owned.owning_topic_resource_id = root.resource_id
      AND owned.resource_type = 'entity'
    RETURN owned AS resource
}
WITH DISTINCT resource
WHERE (size($resource_types) = 0 OR resource.resource_type IN $resource_types)
  AND (size($statuses) = 0 OR resource.status IN $statuses)
  AND (
      resource.resource_id = $exact_text
      OR (
          resource:SearchableResource
          AND resource.search_card_source_version = resource.source_version
          AND (
              toLower(resource.search_text) =
                  toLower(resource.resource_id + '\n' + $exact_text)
              OR toLower(resource.search_text) STARTS WITH
                  toLower(resource.resource_id + '\n' + $exact_text + '\n')
          )
      )
  )
RETURN resource.resource_id AS resource_id
ORDER BY CASE WHEN resource.resource_id = $exact_text THEN 0 ELSE 1 END,
         resource.resource_id ASC
LIMIT $candidate_limit
"""

_GRAPH_SCOPED_LEXICAL_QUERY = """
CYPHER 25
MATCH (root:Resource:Domain {resource_id: $scope_root_resource_id})
WHERE root.resource_type = $scope_root_resource_type
CALL (root) {
    RETURN root AS resource
    UNION
    MATCH (root)-[:CONNECTION]-(neighbor:Resource:Domain)
    RETURN neighbor AS resource
    UNION
    WITH root
    WHERE $scope_root_resource_type = 'topic'
    MATCH (owned:Resource:Domain)
    WHERE owned.owning_topic_resource_id = root.resource_id
      AND owned.resource_type = 'entity'
    RETURN owned AS resource
}
WITH DISTINCT resource
WHERE resource:SearchableResource
  AND resource.search_card_source_version = resource.source_version
  AND resource.semantic_card_version IS NOT NULL
  AND (size($resource_types) = 0 OR resource.resource_type IN $resource_types)
  AND (size($statuses) = 0 OR resource.status IN $statuses)
WITH resource, toLower(resource.search_text) AS search_text,
     $lexical_tokens AS tokens, toLower($text) AS phrase
WHERE size(tokens) > 0
WITH resource,
     search_text,
     phrase,
     reduce(
         token_matches = 0,
         token IN tokens |
         token_matches + CASE WHEN search_text CONTAINS token THEN 1 ELSE 0 END
     ) AS token_matches
WHERE token_matches > 0
WITH resource,
     token_matches + CASE WHEN search_text CONTAINS phrase THEN 1000 ELSE 0 END AS score
RETURN resource.resource_id AS resource_id,
       resource.resource_type AS resource_type,
       resource.source_version AS source_version,
       resource.semantic_card_version AS semantic_card_version
ORDER BY score DESC, resource.resource_id ASC
LIMIT $candidate_limit
"""

_VECTOR_QUERY_TEMPLATE = f"""
CYPHER 25
MATCH (resource:SearchableResource)
  SEARCH resource IN (
    VECTOR INDEX {RESOURCE_VECTOR_INDEX}
    FOR $embedding
{{search_filters}}
    LIMIT $candidate_limit
  ) SCORE AS score
WHERE resource.embedding_source_version = resource.source_version
  AND resource.semantic_card_version IS NOT NULL
RETURN resource.resource_id AS resource_id,
       resource.resource_type AS resource_type,
       resource.source_version AS source_version,
       resource.semantic_card_version AS semantic_card_version
ORDER BY score DESC, resource.resource_id ASC
LIMIT $candidate_limit
"""

# A caller-supplied candidate set is already a bounded exact scope, normally
# produced by ACL or graph filtering.  Seeking those nodes by the Resource ID
# constraint and computing exact cosine similarity avoids both ANN post-filter
# recall loss and a Neo4j 2026.06 edge case when a unique-ID in-index filter has
# no matching vector.
_ID_SCOPED_VECTOR_QUERY = """
CYPHER 25
UNWIND $candidate_resource_ids AS candidate_resource_id
MATCH (resource:SearchableResource {resource_id: candidate_resource_id})
WHERE resource.embedding IS NOT NULL
  AND resource.embedding_source_version = resource.source_version
  AND resource.semantic_card_version IS NOT NULL
  AND resource.embedding_model = $embedding_model
  AND (size($resource_types) = 0 OR resource.resource_type IN $resource_types)
  AND (size($statuses) = 0 OR resource.status IN $statuses)
WITH resource, vector.similarity.cosine(resource.embedding, $embedding) AS score
RETURN resource.resource_id AS resource_id,
       resource.resource_type AS resource_type,
       resource.source_version AS source_version,
       resource.semantic_card_version AS semantic_card_version
ORDER BY score DESC, resource.resource_id ASC
LIMIT $candidate_limit
"""

_GRAPH_SCOPED_VECTOR_QUERY = """
CYPHER 25
MATCH (root:Resource:Domain {resource_id: $scope_root_resource_id})
WHERE root.resource_type = $scope_root_resource_type
CALL (root) {
    RETURN root AS resource
    UNION
    MATCH (root)-[:CONNECTION]-(neighbor:Resource:Domain)
    RETURN neighbor AS resource
    UNION
    WITH root
    WHERE $scope_root_resource_type = 'topic'
    MATCH (owned:Resource:Domain)
    WHERE owned.owning_topic_resource_id = root.resource_id
      AND owned.resource_type = 'entity'
    RETURN owned AS resource
}
WITH DISTINCT resource
WHERE resource:SearchableResource
  AND resource.embedding IS NOT NULL
  AND resource.embedding_source_version = resource.source_version
  AND resource.semantic_card_version IS NOT NULL
  AND resource.embedding_model = $embedding_model
  AND (size($resource_types) = 0 OR resource.resource_type IN $resource_types)
  AND (size($statuses) = 0 OR resource.status IN $statuses)
WITH resource, vector.similarity.cosine(resource.embedding, $embedding) AS score
RETURN resource.resource_id AS resource_id,
       resource.resource_type AS resource_type,
       resource.source_version AS source_version,
       resource.semantic_card_version AS semantic_card_version
ORDER BY score DESC, resource.resource_id ASC
LIMIT $candidate_limit
"""

# The full-text procedure accepts Lucene query syntax rather than an arbitrary
# natural-language string.  Escaping reserved punctuation keeps ResourceSearch
# a text-addressing capability instead of accidentally exposing Lucene operators.
_LUCENE_RESERVED = re.compile(r'(&&|\|\||[+\-!(){}\[\]^"~*?:\\/])')

# These are the only fragments that may be composed into SEARCH.  Neo4j 2026.06
# supports IN predicates for additional vector-index properties, but it still
# requires predicates to be joined only by AND.  Values remain parameters.
_VECTOR_FILTER_FRAGMENTS = {
    "embedding_model": "resource.embedding_model = $embedding_model",
    "resource_type": "resource.resource_type = $resource_type",
    "resource_types": "resource.resource_type IN $resource_types",
    "status": "resource.status = $status",
    "statuses": "resource.status IN $statuses",
}

_DEFAULT_MAX_RESULT_LIMIT = 100
_DEFAULT_MAX_CANDIDATE_LIMIT = 1_000


@dataclass(frozen=True, slots=True)
class _RankedResource:
    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int
    semantic_card_version: int

    @property
    def projection_version(self) -> tuple[int, int]:
        return (self.source_version, self.semantic_card_version)


@dataclass(slots=True)
class _FusionCandidate:
    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int
    semantic_card_version: int
    lexical_rank: int | None = None
    lexical_projection_version: tuple[int, int] | None = None
    semantic_rank: int | None = None
    semantic_projection_version: tuple[int, int] | None = None


class Neo4jResourceSearch:
    """Implement ResourceSearch without leaking Neo4j scores or result types."""

    def __init__(
        self,
        runtime: Neo4jRuntime,
        *,
        reciprocal_rank_constant: int = 60,
        candidate_pool_multiplier: int = 4,
        max_candidate_resource_ids: int = 5_000,
        max_result_limit: int = _DEFAULT_MAX_RESULT_LIMIT,
        max_candidate_limit: int = _DEFAULT_MAX_CANDIDATE_LIMIT,
    ) -> None:
        if (
            isinstance(reciprocal_rank_constant, bool)
            or not isinstance(reciprocal_rank_constant, int)
            or reciprocal_rank_constant <= 0
        ):
            raise ValueError("reciprocal_rank_constant must be a positive integer")
        if (
            isinstance(candidate_pool_multiplier, bool)
            or not isinstance(candidate_pool_multiplier, int)
            or candidate_pool_multiplier <= 0
        ):
            raise ValueError("candidate_pool_multiplier must be a positive integer")
        if (
            isinstance(max_candidate_resource_ids, bool)
            or not isinstance(max_candidate_resource_ids, int)
            or max_candidate_resource_ids <= 0
        ):
            raise ValueError("max_candidate_resource_ids must be a positive integer")
        if (
            isinstance(max_result_limit, bool)
            or not isinstance(max_result_limit, int)
            or max_result_limit <= 0
        ):
            raise ValueError("max_result_limit must be a positive integer")
        if (
            isinstance(max_candidate_limit, bool)
            or not isinstance(max_candidate_limit, int)
            or max_candidate_limit <= 0
        ):
            raise ValueError("max_candidate_limit must be a positive integer")

        self._runtime = runtime
        self._reciprocal_rank_constant = reciprocal_rank_constant
        self._candidate_pool_multiplier = candidate_pool_multiplier
        self._max_candidate_resource_ids = max_candidate_resource_ids
        self._max_result_limit = max_result_limit
        self._max_candidate_limit = max_candidate_limit

    async def find_scoped_exact_resource_ids(
        self,
        request: ScopedExactResourceSearchRequest,
    ) -> tuple[ResourceId, ...]:
        if not isinstance(request, ScopedExactResourceSearchRequest):
            raise ValueError("request must be a ScopedExactResourceSearchRequest")
        if request.limit > self._max_result_limit:
            raise ValueError(f"limit exceeds adapter limit {self._max_result_limit}")
        records = await self._runtime.execute_read(
            _GRAPH_SCOPED_EXACT_QUERY,
            {
                "scope_root_resource_id": str(request.scope.root_resource_id),
                "scope_root_resource_type": str(request.scope.root_resource_type),
                "exact_text": request.query,
                "resource_types": sorted(str(value) for value in request.resource_types),
                "statuses": sorted(str(value) for value in request.statuses),
                "candidate_limit": request.limit,
            },
        )
        resource_ids: list[ResourceId] = []
        seen: set[ResourceId] = set()
        for record in records:
            value = record.get("resource_id")
            if not isinstance(value, str) or not value:
                raise RuntimeError("Neo4j scoped exact search returned an invalid Resource ID")
            resource_id = ResourceId(value)
            if resource_id in seen:
                raise RuntimeError("Neo4j scoped exact search returned duplicate Resource IDs")
            seen.add(resource_id)
            resource_ids.append(resource_id)
        return tuple(resource_ids)

    async def search(self, request: ResourceSearchRequest) -> tuple[ResourceSearchHit, ...]:
        """Search each requested channel and fuse ranks with reciprocal-rank fusion.

        Full-text and vector scores have unrelated scales.  Only their independent
        one-based ranks participate in fusion, so database-specific score tuning is
        not exposed through the backend Port.
        """

        if request.candidate_resource_ids == frozenset():
            return ()
        if request.limit > self._max_result_limit:
            raise ValueError(f"limit exceeds adapter limit {self._max_result_limit}")
        if (
            request.candidate_resource_ids is not None
            and len(request.candidate_resource_ids) > self._max_candidate_resource_ids
        ):
            raise ValueError(
                "candidate_resource_ids exceeds exact search limit "
                f"{self._max_candidate_resource_ids}"
            )

        candidate_limit = request.limit * self._candidate_pool_multiplier
        if candidate_limit > self._max_candidate_limit:
            raise ValueError(
                f"expanded candidate limit exceeds adapter limit {self._max_candidate_limit}"
            )
        common_parameters: dict[str, Any] = {
            "candidate_limit": candidate_limit,
            "resource_types": sorted(str(value) for value in request.resource_types),
            "statuses": sorted(str(value) for value in request.statuses),
            "candidate_resource_ids": (
                None
                if request.candidate_resource_ids is None
                else sorted(str(value) for value in request.candidate_resource_ids)
            ),
            "scope_root_resource_id": (
                None if request.scope is None else str(request.scope.root_resource_id)
            ),
            "scope_root_resource_type": (
                None if request.scope is None else str(request.scope.root_resource_type)
            ),
        }

        lexical_call = self._lexical_search(request, common_parameters)
        semantic_call = self._semantic_search(request, common_parameters)
        lexical, semantic = await asyncio.gather(lexical_call, semantic_call)
        return self._fuse(lexical, semantic, request.limit)

    async def _lexical_search(
        self,
        request: ResourceSearchRequest,
        common_parameters: dict[str, Any],
    ) -> tuple[_RankedResource, ...]:
        if request.text is None:
            return ()

        parameters = {
            **common_parameters,
            "text": _escape_lucene_text(request.text),
            "lexical_tokens": _lexical_tokens(request.text),
        }
        if request.scope is not None:
            query = _GRAPH_SCOPED_LEXICAL_QUERY
        elif request.candidate_resource_ids is not None:
            query = _ID_SCOPED_LEXICAL_QUERY
        else:
            query = _FULLTEXT_QUERY
        if query != _FULLTEXT_QUERY:
            parameters["text"] = request.text
        records = await self._runtime.execute_read(query, parameters)
        return tuple(_ranked_resource(record) for record in records)

    async def _semantic_search(
        self,
        request: ResourceSearchRequest,
        common_parameters: dict[str, Any],
    ) -> tuple[_RankedResource, ...]:
        if request.embedding is None:
            return ()

        parameters = {
            **common_parameters,
            "embedding": list(request.embedding),
            "embedding_model": request.embedding_model,
            "resource_type": _only_value(request.resource_types),
            "status": _only_value(request.statuses),
        }
        if request.scope is not None:
            query = _GRAPH_SCOPED_VECTOR_QUERY
        elif request.candidate_resource_ids is not None:
            query = _ID_SCOPED_VECTOR_QUERY
        else:
            query = _vector_query(request)
        records = await self._runtime.execute_read(query, parameters)
        return tuple(_ranked_resource(record) for record in records)

    def _fuse(
        self,
        lexical: tuple[_RankedResource, ...],
        semantic: tuple[_RankedResource, ...],
        limit: int,
    ) -> tuple[ResourceSearchHit, ...]:
        candidates: dict[ResourceId, _FusionCandidate] = {}

        for rank, resource in enumerate(lexical, start=1):
            candidate = _merge_candidate(candidates, resource)
            if (
                candidate.lexical_rank is None
                or candidate.lexical_projection_version is None
                or resource.projection_version > candidate.lexical_projection_version
            ):
                candidate.lexical_rank = rank
                candidate.lexical_projection_version = resource.projection_version

        for rank, resource in enumerate(semantic, start=1):
            candidate = _merge_candidate(candidates, resource)
            if (
                candidate.semantic_rank is None
                or candidate.semantic_projection_version is None
                or resource.projection_version > candidate.semantic_projection_version
            ):
                candidate.semantic_rank = rank
                candidate.semantic_projection_version = resource.projection_version

        # Concurrent lexical and semantic reads may observe adjacent committed
        # Resource or Semantic Card versions. Only ranks produced by the newest
        # observed pair may participate in fusion; PostgreSQL validates both
        # authoritative versions afterward.
        for candidate in candidates.values():
            projection_version = (
                candidate.source_version,
                candidate.semantic_card_version,
            )
            if candidate.lexical_projection_version != projection_version:
                candidate.lexical_rank = None
                candidate.lexical_projection_version = None
            if candidate.semantic_projection_version != projection_version:
                candidate.semantic_rank = None
                candidate.semantic_projection_version = None

        def ordering(candidate: _FusionCandidate) -> tuple[float, int, int, int, str]:
            lexical_rank = candidate.lexical_rank
            semantic_rank = candidate.semantic_rank
            score = sum(
                1.0 / (self._reciprocal_rank_constant + rank)
                for rank in (lexical_rank, semantic_rank)
                if rank is not None
            )
            missing_rank = len(candidates) + 1
            return (
                -score,
                min(rank for rank in (lexical_rank, semantic_rank) if rank is not None),
                lexical_rank if lexical_rank is not None else missing_rank,
                semantic_rank if semantic_rank is not None else missing_rank,
                str(candidate.resource_id),
            )

        ordered = sorted(candidates.values(), key=ordering)[:limit]
        return tuple(
            ResourceSearchHit(
                resource_id=candidate.resource_id,
                resource_type=candidate.resource_type,
                rank=rank,
                source_version=candidate.source_version,
                semantic_card_version=candidate.semantic_card_version,
                lexical_rank=candidate.lexical_rank,
                semantic_rank=candidate.semantic_rank,
            )
            for rank, candidate in enumerate(ordered, start=1)
        )


def _escape_lucene_text(text: str) -> str:
    """Turn free text into a literal Lucene query while retaining tokenization."""

    # Lower-casing also prevents uppercase AND/OR/NOT tokens from becoming boolean
    # query operators.  Neo4j's standard full-text analyzer lower-cases indexed
    # terms, so this does not reduce matching fidelity for the default schema.
    return _LUCENE_RESERVED.sub(r"\\\1", text.lower())


def _lexical_tokens(text: str) -> list[str]:
    tokens = list(dict.fromkeys(re.findall(r"\w+", text.casefold())))
    return tokens or [text.casefold()]


def _vector_query(request: ResourceSearchRequest) -> str:
    filters = [_VECTOR_FILTER_FRAGMENTS["embedding_model"]]
    if request.resource_types:
        filters.append(
            _VECTOR_FILTER_FRAGMENTS[
                "resource_type" if len(request.resource_types) == 1 else "resource_types"
            ]
        )
    if request.statuses:
        filters.append(
            _VECTOR_FILTER_FRAGMENTS["status" if len(request.statuses) == 1 else "statuses"]
        )
    search_filters = "    WHERE " + "\n      AND ".join(filters)
    return _VECTOR_QUERY_TEMPLATE.format(search_filters=search_filters)


def _only_value(values: frozenset[str] | None) -> str | None:
    """Return the sole filter value without relying on its set iteration order."""

    if values is None or len(values) != 1:
        return None
    return str(next(iter(values)))


def _ranked_resource(record: dict[str, Any]) -> _RankedResource:
    try:
        resource_id = record["resource_id"]
        resource_type = record["resource_type"]
        source_version = record["source_version"]
        semantic_card_version = record["semantic_card_version"]
    except KeyError as error:
        raise RuntimeError("Neo4j Resource Search returned an incomplete record") from error

    if not isinstance(resource_id, str) or not resource_id:
        raise RuntimeError("Neo4j Resource Search returned an invalid resource_id")
    if not isinstance(resource_type, str) or not resource_type:
        raise RuntimeError("Neo4j Resource Search returned an invalid resource_type")
    if (
        isinstance(source_version, bool)
        or not isinstance(source_version, int)
        or source_version < 0
    ):
        raise RuntimeError("Neo4j Resource Search returned an invalid source_version")
    if (
        isinstance(semantic_card_version, bool)
        or not isinstance(semantic_card_version, int)
        or semantic_card_version <= 0
    ):
        raise RuntimeError(
            "Neo4j Resource Search returned an invalid semantic_card_version"
        )

    return _RankedResource(
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType(resource_type),
        source_version=source_version,
        semantic_card_version=semantic_card_version,
    )


def _merge_candidate(
    candidates: dict[ResourceId, _FusionCandidate],
    resource: _RankedResource,
) -> _FusionCandidate:
    candidate = candidates.get(resource.resource_id)
    if candidate is None:
        candidate = _FusionCandidate(
            resource_id=resource.resource_id,
            resource_type=resource.resource_type,
            source_version=resource.source_version,
            semantic_card_version=resource.semantic_card_version,
        )
        candidates[resource.resource_id] = candidate
        return candidate

    # Resource type is immutable.  Seeing two types for one public identity means
    # the projection is corrupt, not merely that two search transactions raced.
    if candidate.resource_type != resource.resource_type:
        raise RuntimeError(
            f"Neo4j returned conflicting Resource types for {resource.resource_id!r}"
        )

    # Lexical and semantic reads may observe adjacent committed Resource or Card
    # versions. The fused candidate addresses the newer pair; _fuse removes every
    # channel rank produced by an older snapshot before calculating scores.
    if resource.projection_version > (
        candidate.source_version,
        candidate.semantic_card_version,
    ):
        candidate.source_version = resource.source_version
        candidate.semantic_card_version = resource.semantic_card_version
    return candidate
