"""Neo4j writer for rebuildable Resource search and Summary projections."""

from __future__ import annotations

from typing import Any

from manju_backend.ports.resource_projection import (
    DomainSummaryProjection,
    DomainSummaryProjectionBatch,
    EmbeddingProjection,
    EmbeddingProjectionBatch,
    ProjectionWriteOutcome,
    ProjectionWriteResult,
    ProjectionWriteStatus,
    ResourceIdentityProjection,
    ResourceIdentityProjectionBatch,
    SearchCardProjection,
    SearchCardProjectionBatch,
    SearchMaterialClear,
    SearchMaterialClearBatch,
    SemanticCardProjection,
    SemanticCardProjectionBatch,
)
from manju_backend.ports.types import DOMAIN_RESOURCE_TYPES, ResourceId
from manju_database.neo4j._values import encode_provenance_refs
from manju_database.neo4j.runtime import Neo4jRuntime

_RESOURCE_IDENTITY_QUERY = """
CYPHER 25
UNWIND $items AS item
MERGE (resource:Resource {resource_id: item.resource_id})
SET resource._projection_write_serial =
    coalesce(resource._projection_write_serial, 0) + 1
WITH resource, item,
     CASE
       WHEN resource.resource_type IS NOT NULL
            AND resource.resource_type <> item.resource_type
         THEN 'identity_conflict'
       WHEN coalesce(resource.source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.source_version = item.source_version
            AND resource.resource_type = item.resource_type
            AND ((item.is_domain AND (resource:Domain))
                 OR (NOT item.is_domain AND NOT (resource:Domain)))
         THEN 'unchanged'
       ELSE 'applied'
     END AS outcome
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
  SET resource.resource_type = item.resource_type,
      resource.source_version = item.source_version
)
FOREACH (_ IN CASE WHEN outcome = 'applied' AND item.is_domain THEN [1] ELSE [] END |
  SET resource:Domain
)
FOREACH (_ IN CASE WHEN outcome = 'applied' AND NOT item.is_domain THEN [1] ELSE [] END |
  REMOVE resource:Domain
)
RETURN item.resource_id AS resource_id, outcome AS status
"""

# Every write first increments an internal serial.  Besides being useful when
# diagnosing Worker retries, the dependent SET expression makes Neo4j acquire the
# node's write lock before the version predicates are read.  This prevents an old
# task that waited behind a newer task from overwriting the newer projection.
# Applying a Search Card invalidates its Summary in the same transaction.  Its
# Embedding state is invalidated only when the deterministic Search Card content
# hash changes.  When the hash is unchanged, an existing vector and any active
# semantic lease/backoff remain valid; their epoch metadata is advanced atomically
# with the card.  Merely hiding a genuinely stale vector after ANN retrieval would
# let it consume the index's top-k candidate budget and reduce recall.
_SEARCH_CARD_QUERY = """
CYPHER 25
UNWIND $items AS item
// Resource identity and Connection endpoints outlive the rebuildable Search Card.
MERGE (resource:Resource {resource_id: item.resource_id})
SET resource._projection_write_serial =
    coalesce(resource._projection_write_serial, 0) + 1
WITH resource, item,
     CASE
       WHEN resource.resource_type IS NOT NULL
            AND resource.resource_type <> item.resource_type
         THEN 'identity_conflict'
       WHEN coalesce(resource.source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN coalesce(resource.material_clear_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.material_clear_source_version = item.source_version
            AND coalesce(resource.material_clear_projection_generation, -1)
                >= item.projection_generation
         THEN 'stale_rejected'
       WHEN coalesce(resource.search_card_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.search_card_source_version = item.source_version
            AND coalesce(resource.search_card_projection_generation, -1)
                > item.projection_generation
         THEN 'stale_rejected'
       WHEN resource.search_card_source_version = item.source_version
            AND resource.search_card_projection_generation = item.projection_generation
            AND (resource:SearchableResource)
            AND resource.resource_type = item.resource_type
            AND resource.status = item.status
            AND resource.search_text = item.search_text
            AND resource.search_card_content_hash = item.content_hash
            AND resource.search_card_generator_version = item.generator_version
            AND coalesce(resource.owning_topic_resource_id, '') =
                coalesce(item.owning_topic_resource_id, '')
         THEN 'unchanged'
       WHEN resource.search_card_source_version = item.source_version
            AND resource.search_card_projection_generation = item.projection_generation
         THEN 'stale_rejected'
       ELSE 'applied'
     END AS outcome
WITH resource, item, outcome,
     CASE
       WHEN resource.search_card_content_hash = item.content_hash THEN true
       ELSE false
     END AS same_semantic_input,
     CASE
       WHEN resource.embedding IS NOT NULL
            AND resource.embedding_model IS NOT NULL
            AND resource.embedding_content_hash = item.content_hash
         THEN true
       ELSE false
     END AS has_reusable_embedding
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
  SET resource:SearchableResource
  SET resource.resource_type = item.resource_type,
      resource.status = item.status,
      resource.source_version = item.source_version,
      resource.search_text = item.search_text,
      resource.search_card_source_version = item.source_version,
      resource.search_card_content_hash = item.content_hash,
      resource.search_card_generator_version = item.generator_version,
      resource.search_card_projection_generation = item.projection_generation,
      resource.owning_topic_resource_id = item.owning_topic_resource_id
  REMOVE resource.summary,
         resource.summary_model,
         resource.summary_source_version,
         resource.summary_content_hash,
         resource.summary_projection_generation,
         resource.summary_provenance_refs
)
// A vector is a projection of the semantic content, not of every authoritative
// Resource revision.  Promote it to the new guarded epoch when its input hash is
// unchanged so vector search remains current without another provider call.
FOREACH (_ IN CASE
                WHEN outcome = 'applied'
                     AND same_semantic_input
                     AND has_reusable_embedding
                  THEN [1]
                ELSE []
              END |
  SET resource.embedding_source_version = item.source_version,
      resource.embedding_content_hash = item.content_hash,
      resource.embedding_projection_generation = item.projection_generation
)
// Keep a current lease or retry/backoff when the semantic input is unchanged,
// even if no reusable vector exists yet.  An in-flight worker can finish against
// the new epoch under the same token instead of making a second provider call.
FOREACH (_ IN CASE
                WHEN outcome = 'applied'
                     AND same_semantic_input
                     AND NOT has_reusable_embedding
                  THEN [1]
                ELSE []
              END |
  REMOVE resource.embedding,
         resource.embedding_model,
         resource.embedding_source_version,
         resource.embedding_content_hash,
         resource.embedding_projection_generation
)
// A different hash is a different semantic input.  Clear both the vector and
// lease state so no result derived from the previous text can resurface.
FOREACH (_ IN CASE
                WHEN outcome = 'applied' AND NOT same_semantic_input
                  THEN [1]
                ELSE []
              END |
  REMOVE resource.embedding,
         resource.embedding_model,
         resource.embedding_source_version,
         resource.embedding_content_hash,
         resource.embedding_projection_generation,
         resource.embedding_claim_token,
         resource.embedding_claim_model,
         resource.embedding_lease_until,
         resource.embedding_retry_after,
         resource.embedding_attempt_count,
         resource.embedding_error_reason,
         resource.embedding_error_model
)
FOREACH (_ IN CASE WHEN outcome = 'applied' AND item.is_domain THEN [1] ELSE [] END |
  SET resource:Domain
)
FOREACH (_ IN CASE WHEN outcome = 'applied' AND NOT item.is_domain THEN [1] ELSE [] END |
  REMOVE resource:Domain
)
RETURN item.resource_id AS resource_id, outcome AS status
"""

_SEMANTIC_CARD_QUERY = """
CYPHER 25
UNWIND $items AS item
MERGE (resource:Resource {resource_id: item.resource_id})
SET resource._projection_write_serial =
    coalesce(resource._projection_write_serial, 0) + 1
WITH resource, item,
     CASE
       WHEN resource.resource_type IS NOT NULL
            AND resource.resource_type <> item.resource_type
         THEN 'identity_conflict'
       WHEN coalesce(resource.source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN coalesce(resource.material_clear_source_version, -1) >= item.source_version
         THEN 'stale_rejected'
       WHEN coalesce(resource.semantic_card_version, -1) > item.card_version
         THEN 'stale_rejected'
       WHEN resource.semantic_card_version = item.card_version
            AND resource.semantic_card_content_hash = item.card_content_hash
            AND resource.search_card_source_version = item.source_version
            AND resource.search_card_content_hash = item.embedding_content_hash
            AND resource.search_text = item.search_text
            AND resource.embedding_text = item.embedding_text
            AND resource.summary = item.summary
            AND resource.name = item.name
            AND resource.aliases = item.aliases
            AND resource.keywords = item.keywords
            AND coalesce(resource.owning_topic_resource_id, '') =
                coalesce(item.owning_topic_resource_id, '')
            AND (resource:SearchableResource)
         THEN 'unchanged'
       WHEN resource.semantic_card_version = item.card_version
         THEN 'stale_rejected'
       ELSE 'applied'
     END AS outcome
WITH resource, item, outcome,
     coalesce(resource.search_card_content_hash = item.embedding_content_hash, false)
       AS same_embedding_input,
     resource.embedding IS NOT NULL
       AND resource.embedding_model IS NOT NULL
       AND resource.embedding_content_hash = item.embedding_content_hash
       AS has_reusable_embedding
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
  SET resource:SearchableResource
  SET resource.resource_type = item.resource_type,
      resource.status = item.status,
      resource.source_version = item.source_version,
      resource.name = item.name,
      resource.summary = item.summary,
      resource.aliases = item.aliases,
      resource.keywords = item.keywords,
      resource.search_text = item.search_text,
      resource.embedding_text = item.embedding_text,
      resource.owning_topic_resource_id = item.owning_topic_resource_id,
      resource.semantic_card_version = item.card_version,
      resource.semantic_card_schema_version = item.schema_version,
      resource.semantic_card_source_input_hash = item.source_input_hash,
      resource.semantic_card_content_hash = item.card_content_hash,
      resource.semantic_card_generator_profile_hash = item.generator_profile_hash,
      resource.semantic_card_generator_version = item.generator_version,
      resource.semantic_card_provider = item.provider,
      resource.semantic_card_model = item.model,
      resource.semantic_card_prompt_version = item.prompt_version,
      resource.semantic_card_provenance_refs = item.provenance_refs,
      resource.search_card_source_version = item.source_version,
      resource.search_card_content_hash = item.embedding_content_hash,
      resource.search_card_generator_version = item.generator_version,
      resource.search_card_projection_generation = item.card_version,
      resource.summary_model = item.model,
      resource.summary_source_version = item.source_version,
      resource.summary_content_hash = item.card_content_hash,
      resource.summary_projection_generation = item.card_version,
      resource.summary_provenance_refs = item.provenance_refs
)
FOREACH (_ IN CASE
                WHEN outcome = 'applied'
                     AND same_embedding_input
                     AND has_reusable_embedding
                  THEN [1]
                ELSE []
              END |
  SET resource.embedding_source_version = item.source_version,
      resource.embedding_content_hash = item.embedding_content_hash,
      resource.embedding_projection_generation = item.card_version
)
FOREACH (_ IN CASE
                WHEN outcome = 'applied'
                     AND same_embedding_input
                     AND NOT has_reusable_embedding
                  THEN [1]
                ELSE []
              END |
  REMOVE resource.embedding,
         resource.embedding_model,
         resource.embedding_source_version,
         resource.embedding_content_hash,
         resource.embedding_projection_generation
)
FOREACH (_ IN CASE
                WHEN outcome = 'applied' AND NOT same_embedding_input
                  THEN [1]
                ELSE []
              END |
  REMOVE resource.embedding,
         resource.embedding_model,
         resource.embedding_source_version,
         resource.embedding_content_hash,
         resource.embedding_projection_generation,
         resource.embedding_claim_token,
         resource.embedding_claim_model,
         resource.embedding_lease_until,
         resource.embedding_retry_after,
         resource.embedding_attempt_count,
         resource.embedding_error_reason,
         resource.embedding_error_model
)
FOREACH (_ IN CASE WHEN outcome = 'applied' AND item.is_domain THEN [1] ELSE [] END |
  SET resource:Domain
)
FOREACH (_ IN CASE WHEN outcome = 'applied' AND NOT item.is_domain THEN [1] ELSE [] END |
  REMOVE resource:Domain
)
RETURN item.resource_id AS resource_id, outcome AS status
"""

_EMBEDDING_QUERY = """
CYPHER 25
UNWIND $items AS item
OPTIONAL MATCH (resource:SearchableResource {resource_id: item.resource_id})
FOREACH (_ IN CASE WHEN resource IS NULL THEN [] ELSE [1] END |
  SET resource._projection_write_serial =
      coalesce(resource._projection_write_serial, 0) + 1
)
WITH resource, item,
     CASE
       WHEN resource IS NOT NULL
            AND item.claim_token IS NOT NULL
            AND coalesce(resource.embedding_claim_token, '') = item.claim_token
            AND coalesce(resource.embedding_claim_model, '') = item.model_version
            AND resource.embedding_lease_until IS NOT NULL
            AND resource.embedding_lease_until > datetime()
         THEN true
       ELSE false
     END AS owns_current_lease
WITH resource, item, owns_current_lease,
     CASE
       WHEN owns_current_lease
            AND resource.search_card_source_version = resource.source_version
            AND resource.search_card_projection_generation IS NOT NULL
            AND resource.search_card_content_hash = item.content_hash
            AND item.source_version <= resource.source_version
            AND item.projection_generation <=
                resource.search_card_projection_generation
         THEN true
       ELSE false
     END AS can_carry_leased_result
WITH resource, item, owns_current_lease, can_carry_leased_result,
     CASE
       WHEN resource IS NULL
         THEN 'resource_not_projected'
       WHEN resource.source_version IS NULL
         THEN 'source_not_ready'
       WHEN item.source_version > resource.source_version
         THEN 'source_not_ready'
       WHEN item.source_version < resource.source_version
            AND NOT can_carry_leased_result
         THEN 'stale_rejected'
       WHEN coalesce(resource.material_clear_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.material_clear_source_version = item.source_version
            AND coalesce(resource.material_clear_projection_generation, -1)
                >= item.projection_generation
         THEN 'stale_rejected'
       WHEN resource.search_card_source_version IS NULL
         THEN 'source_not_ready'
       WHEN resource.search_card_source_version <> resource.source_version
         THEN 'source_not_ready'
       WHEN resource.search_card_projection_generation IS NULL
            OR (
              resource.search_card_projection_generation < item.projection_generation
              AND NOT can_carry_leased_result
            )
         THEN 'source_not_ready'
       WHEN resource.search_card_projection_generation > item.projection_generation
            AND NOT can_carry_leased_result
         THEN 'stale_rejected'
       WHEN resource.search_card_content_hash IS NULL
         THEN 'source_not_ready'
       // source_version alone cannot distinguish two Search Card generations.
       // The input hash prevents a late same-version embedding from resurfacing.
       WHEN resource.search_card_content_hash <> item.content_hash
         THEN 'stale_rejected'
       WHEN coalesce(resource.embedding_source_version, -1) > resource.source_version
         THEN 'stale_rejected'
       WHEN resource.embedding_source_version = resource.source_version
            AND coalesce(resource.embedding_projection_generation, -1)
                > resource.search_card_projection_generation
         THEN 'stale_rejected'
       WHEN resource.embedding_source_version = resource.source_version
            AND resource.embedding_projection_generation =
                resource.search_card_projection_generation
            AND resource.embedding_model = item.model_version
            AND resource.embedding_content_hash = item.content_hash
            AND resource.embedding = item.embedding
         THEN 'unchanged'
       // A leased semantic task may replace the model for the same Search Card,
       // or finish after a non-semantic Resource revision, but only while it
       // still owns that exact lease and the content hash remains current.
       WHEN item.claim_token IS NOT NULL AND NOT can_carry_leased_result
         THEN 'stale_rejected'
       // Unleased writes remain useful for deterministic maintenance imports, but
       // cannot race or replace material protected by the semantic lease protocol.
       WHEN item.claim_token IS NULL
            AND resource.embedding_claim_token IS NOT NULL
         THEN 'stale_rejected'
       WHEN item.claim_token IS NULL
            AND (
              item.source_version <> resource.source_version
              OR item.projection_generation <>
                 resource.search_card_projection_generation
            )
         THEN 'stale_rejected'
       WHEN item.claim_token IS NULL
            AND resource.embedding_source_version = resource.source_version
            AND resource.embedding_projection_generation =
                resource.search_card_projection_generation
         THEN 'stale_rejected'
       ELSE 'applied'
     END AS outcome
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
  SET resource.embedding = item.embedding,
      resource.embedding_model = item.model_version,
      resource.embedding_source_version = resource.source_version,
      resource.embedding_content_hash = item.content_hash,
      resource.embedding_projection_generation =
          resource.search_card_projection_generation
)
RETURN item.resource_id AS resource_id, outcome AS status
"""

_DOMAIN_SUMMARY_QUERY = """
CYPHER 25
UNWIND $items AS item
OPTIONAL MATCH (resource:SearchableResource {resource_id: item.resource_id})
FOREACH (_ IN CASE WHEN resource IS NULL THEN [] ELSE [1] END |
  SET resource._projection_write_serial =
      coalesce(resource._projection_write_serial, 0) + 1
)
WITH resource, item,
     CASE
       WHEN resource IS NULL
         THEN 'resource_not_projected'
       WHEN resource.source_version IS NULL
         THEN 'source_not_ready'
       WHEN item.source_version > resource.source_version
         THEN 'source_not_ready'
       WHEN item.source_version < resource.source_version
         THEN 'stale_rejected'
       WHEN NOT (resource:Domain) OR resource.resource_type <> item.resource_type
         THEN 'stale_rejected'
       WHEN coalesce(resource.material_clear_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.material_clear_source_version = item.source_version
            AND coalesce(resource.material_clear_projection_generation, -1)
                >= item.projection_generation
         THEN 'stale_rejected'
       WHEN resource.search_card_source_version IS NULL
         THEN 'source_not_ready'
       WHEN resource.search_card_source_version <> item.source_version
         THEN 'source_not_ready'
       WHEN resource.search_card_projection_generation IS NULL
            OR resource.search_card_projection_generation < item.projection_generation
         THEN 'source_not_ready'
       WHEN resource.search_card_projection_generation > item.projection_generation
         THEN 'stale_rejected'
       WHEN coalesce(resource.summary_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.summary_source_version = item.source_version
            AND coalesce(resource.summary_projection_generation, -1)
                > item.projection_generation
         THEN 'stale_rejected'
       WHEN resource.summary_source_version = item.source_version
            AND resource.summary_projection_generation = item.projection_generation
            AND resource.summary_model = item.model_version
            AND resource.summary_content_hash = item.content_hash
            AND resource.summary = item.summary
            AND resource.summary_provenance_refs = item.provenance_refs
         THEN 'unchanged'
       WHEN resource.summary_source_version = item.source_version
            AND resource.summary_projection_generation = item.projection_generation
         THEN 'stale_rejected'
       ELSE 'applied'
     END AS outcome
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
  SET resource.summary = item.summary,
      resource.summary_model = item.model_version,
      resource.summary_source_version = item.source_version,
      resource.summary_content_hash = item.content_hash,
      resource.summary_projection_generation = item.projection_generation,
      resource.summary_provenance_refs = item.provenance_refs
)
RETURN item.resource_id AS resource_id, outcome AS status
"""

_CLEAR_SEARCH_MATERIAL_QUERY = """
CYPHER 25
UNWIND $items AS item
// Clear the optional search projection while retaining the physical Resource
// endpoint, Domain identity, and every attached Connection.
OPTIONAL MATCH (resource:Resource {resource_id: item.resource_id})
FOREACH (_ IN CASE WHEN resource IS NULL THEN [] ELSE [1] END |
  SET resource._projection_write_serial =
      coalesce(resource._projection_write_serial, 0) + 1
)
WITH resource, item,
     CASE
       WHEN resource IS NULL
         THEN 'resource_not_projected'
       WHEN resource.source_version > item.source_version
         THEN 'stale_rejected'
       WHEN coalesce(resource.material_clear_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.material_clear_source_version = item.source_version
            AND coalesce(resource.material_clear_projection_generation, -1)
                > item.projection_generation
         THEN 'stale_rejected'
       WHEN coalesce(resource.search_card_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.search_card_source_version = item.source_version
            AND coalesce(resource.search_card_projection_generation, -1)
                > item.projection_generation
         THEN 'stale_rejected'
       WHEN coalesce(resource.embedding_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.embedding_source_version = item.source_version
            AND coalesce(resource.embedding_projection_generation, -1)
                > item.projection_generation
         THEN 'stale_rejected'
       WHEN coalesce(resource.summary_source_version, -1) > item.source_version
         THEN 'stale_rejected'
       WHEN resource.summary_source_version = item.source_version
            AND coalesce(resource.summary_projection_generation, -1)
                > item.projection_generation
         THEN 'stale_rejected'
       WHEN resource.material_clear_source_version = item.source_version
            AND resource.material_clear_projection_generation = item.projection_generation
            AND NOT (resource:SearchableResource)
            AND resource.search_card_source_version IS NULL
            AND resource.embedding_source_version IS NULL
            AND resource.summary_source_version IS NULL
         THEN 'unchanged'
       ELSE 'applied'
     END AS outcome
FOREACH (_ IN CASE WHEN outcome = 'applied' THEN [1] ELSE [] END |
  SET resource.source_version = item.source_version,
      resource.material_clear_source_version = item.source_version,
      resource.material_clear_projection_generation = item.projection_generation
  REMOVE resource:SearchableResource
  REMOVE resource.search_text,
         resource.embedding_text,
         resource.name,
         resource.aliases,
         resource.keywords,
         resource.search_card_source_version,
         resource.search_card_content_hash,
         resource.search_card_generator_version,
         resource.search_card_projection_generation,
         resource.semantic_card_version,
         resource.semantic_card_schema_version,
         resource.semantic_card_source_input_hash,
         resource.semantic_card_content_hash,
         resource.semantic_card_generator_profile_hash,
         resource.semantic_card_generator_version,
         resource.semantic_card_provider,
         resource.semantic_card_model,
         resource.semantic_card_prompt_version,
         resource.semantic_card_provenance_refs,
         resource.embedding,
         resource.embedding_model,
         resource.embedding_source_version,
         resource.embedding_content_hash,
         resource.embedding_projection_generation,
         resource.embedding_claim_token,
         resource.embedding_claim_model,
         resource.embedding_lease_until,
         resource.embedding_retry_after,
         resource.embedding_attempt_count,
         resource.embedding_error_reason,
         resource.embedding_error_model,
         resource.summary,
         resource.summary_model,
         resource.summary_source_version,
         resource.summary_content_hash,
         resource.summary_projection_generation,
         resource.summary_provenance_refs
)
RETURN item.resource_id AS resource_id, outcome AS status
"""

type _ProjectionItem = (
    ResourceIdentityProjection
    | SearchCardProjection
    | SemanticCardProjection
    | EmbeddingProjection
    | DomainSummaryProjection
    | SearchMaterialClear
)


class Neo4jResourceProjectionWriter:
    """Maintain optional projections on stable ``Resource`` graph identities."""

    def __init__(self, runtime: Neo4jRuntime) -> None:
        self._runtime = runtime

    async def upsert_resource_identities(
        self,
        batch: ResourceIdentityProjectionBatch,
    ) -> ProjectionWriteResult:
        records = await self._runtime.execute_write(
            _RESOURCE_IDENTITY_QUERY,
            {
                "items": [
                    {
                        "resource_id": str(item.resource_id),
                        "resource_type": str(item.resource_type),
                        "source_version": item.source_version,
                        "is_domain": item.resource_type in DOMAIN_RESOURCE_TYPES,
                    }
                    for item in batch.items
                ]
            },
        )
        return _write_result(batch.items, records)

    async def upsert_search_cards(
        self,
        batch: SearchCardProjectionBatch,
    ) -> ProjectionWriteResult:
        records = await self._runtime.execute_write(
            _SEARCH_CARD_QUERY,
            {
                "items": [
                    {
                        "resource_id": str(item.resource_id),
                        "resource_type": str(item.resource_type),
                        "status": str(item.status),
                        "source_version": item.source_version,
                        "search_text": item.search_text,
                        "content_hash": item.content_hash,
                        "generator_version": item.generator_version,
                        "projection_generation": item.projection_generation,
                        "owning_topic_resource_id": (
                            None
                            if item.owning_topic_resource_id is None
                            else str(item.owning_topic_resource_id)
                        ),
                        "is_domain": item.resource_type in DOMAIN_RESOURCE_TYPES,
                    }
                    for item in batch.items
                ]
            },
        )
        return _write_result(batch.items, records)

    async def upsert_semantic_cards(
        self,
        batch: SemanticCardProjectionBatch,
    ) -> ProjectionWriteResult:
        records = await self._runtime.execute_write(
            _SEMANTIC_CARD_QUERY,
            {
                "items": [
                    {
                        "resource_id": str(item.resource_id),
                        "resource_type": str(item.resource_type),
                        "status": str(item.status),
                        "source_version": item.source_version,
                        "card_version": item.card_version,
                        "schema_version": item.schema_version,
                        "name": item.name,
                        "summary": item.summary,
                        "aliases": list(item.aliases),
                        "keywords": list(item.keywords),
                        "search_text": item.search_text,
                        "embedding_text": item.embedding_text,
                        "source_input_hash": item.source_input_hash,
                        "card_content_hash": item.card_content_hash,
                        "embedding_content_hash": item.embedding_content_hash,
                        "generator_profile_hash": item.generator_profile_hash,
                        "generator_version": item.generator_version,
                        "provider": item.provider,
                        "model": item.model,
                        "prompt_version": item.prompt_version,
                        "provenance_refs": encode_provenance_refs(item.provenance_refs),
                        "owning_topic_resource_id": (
                            None
                            if item.owning_topic_resource_id is None
                            else str(item.owning_topic_resource_id)
                        ),
                        "is_domain": item.resource_type in DOMAIN_RESOURCE_TYPES,
                    }
                    for item in batch.items
                ]
            },
        )
        return _write_result(batch.items, records)

    async def replace_embeddings(
        self,
        batch: EmbeddingProjectionBatch,
    ) -> ProjectionWriteResult:
        records = await self._runtime.execute_write(
            _EMBEDDING_QUERY,
            {
                "items": [
                    {
                        "resource_id": str(item.resource_id),
                        "source_version": item.source_version,
                        "embedding": list(item.embedding),
                        "model_version": item.model_version,
                        "content_hash": item.content_hash,
                        "projection_generation": item.projection_generation,
                        "claim_token": item.claim_token,
                    }
                    for item in batch.items
                ]
            },
        )
        return _write_result(batch.items, records)

    async def replace_domain_summaries(
        self,
        batch: DomainSummaryProjectionBatch,
    ) -> ProjectionWriteResult:
        records = await self._runtime.execute_write(
            _DOMAIN_SUMMARY_QUERY,
            {
                "items": [
                    {
                        "resource_id": str(item.resource_id),
                        "resource_type": str(item.resource_type),
                        "source_version": item.source_version,
                        "summary": item.summary,
                        "content_hash": item.content_hash,
                        "model_version": item.model_version,
                        "projection_generation": item.projection_generation,
                        # Neo4j properties cannot contain maps.  Canonical JSON
                        # strings retain every provenance field while remaining a
                        # deterministic, index-independent LIST<STRING> value.
                        "provenance_refs": encode_provenance_refs(item.provenance_refs),
                    }
                    for item in batch.items
                ]
            },
        )
        return _write_result(batch.items, records)

    async def clear_search_material(
        self,
        batch: SearchMaterialClearBatch,
    ) -> ProjectionWriteResult:
        records = await self._runtime.execute_write(
            _CLEAR_SEARCH_MATERIAL_QUERY,
            {
                "items": [
                    {
                        "resource_id": str(item.resource_id),
                        "source_version": item.source_version,
                        "projection_generation": item.projection_generation,
                    }
                    for item in batch.items
                ]
            },
        )
        return _write_result(batch.items, records)


def _write_result(
    items: tuple[_ProjectionItem, ...],
    records: tuple[dict[str, Any], ...],
) -> ProjectionWriteResult:
    statuses: dict[ResourceId, ProjectionWriteStatus] = {}
    for record in records:
        resource_id_value = record.get("resource_id")
        status_value = record.get("status")
        if not isinstance(resource_id_value, str) or not resource_id_value:
            raise RuntimeError("Neo4j projection write returned an invalid resource_id")
        if not isinstance(status_value, str):
            raise RuntimeError("Neo4j projection write returned an invalid status")

        resource_id = ResourceId(resource_id_value)
        if resource_id in statuses:
            raise RuntimeError(
                f"Neo4j projection write returned duplicate outcome for {resource_id!r}"
            )
        try:
            statuses[resource_id] = ProjectionWriteStatus(status_value)
        except ValueError as error:
            raise RuntimeError(
                f"Neo4j projection write returned unknown status {status_value!r}"
            ) from error

    expected_ids = {item.resource_id for item in items}
    if set(statuses) != expected_ids:
        raise RuntimeError("Neo4j projection write did not return exactly one outcome per item")

    # UNWIND does not promise row order.  Reconstructing the original batch order
    # keeps the Port deterministic for Worker logging and retry decisions.
    return ProjectionWriteResult(
        outcomes=tuple(
            ProjectionWriteOutcome(
                resource_id=item.resource_id,
                status=statuses[item.resource_id],
            )
            for item in items
        )
    )
