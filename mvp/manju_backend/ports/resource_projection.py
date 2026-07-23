"""Worker-facing contracts for rebuildable Resource projections.

``projection_generation`` is a monotonic per-Resource projection epoch shared by
the Search Card and every artifact task spawned from it.  It is not an independent
counter per artifact type: a clear or newer semantic content hash advances the
guard so a late Embedding cannot resurface invalidated material.  A still-leased
Embedding for an unchanged content hash may be carried into a newer Resource epoch
by the storage adapter without another provider call.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .types import (
    DOMAIN_RESOURCE_TYPES,
    RESOURCE_TYPES,
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
)


@dataclass(frozen=True, slots=True)
class ResourceIdentityProjection:
    """Stable graph identity projected independently from searchable material."""

    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_non_negative_int(self.source_version, "source_version")
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")


@dataclass(frozen=True, slots=True)
class SearchCardProjection:
    """A mechanically generated Resource search document."""

    resource_id: ResourceId
    resource_type: ResourceType
    status: ResourceStatus
    source_version: int
    search_text: str
    content_hash: str
    generator_version: str
    projection_generation: int
    owning_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        _validate_projection_identity(
            self.resource_id,
            self.source_version,
            self.projection_generation,
        )
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_non_empty_string(self.status, "status")
        require_non_empty_string(self.search_text, "search_text")
        require_non_empty_string(self.content_hash, "content_hash")
        require_non_empty_string(self.generator_version, "generator_version")
        if self.resource_type == "entity" and self.owning_topic_resource_id is None:
            raise ValueError("an Entity Search Card requires owning_topic_resource_id")
        if self.resource_type != "entity" and self.owning_topic_resource_id is not None:
            raise ValueError("only an Entity Search Card may carry owning_topic_resource_id")
        if self.owning_topic_resource_id is not None:
            require_non_empty_string(
                self.owning_topic_resource_id,
                "owning_topic_resource_id",
            )


@dataclass(frozen=True, slots=True)
class SemanticCardProjection:
    """Rebuildable Neo4j projection of one PostgreSQL-authoritative Semantic Card."""

    resource_id: ResourceId
    resource_type: ResourceType
    status: ResourceStatus
    source_version: int
    card_version: int
    schema_version: int
    name: str
    summary: str
    aliases: tuple[str, ...]
    keywords: tuple[str, ...]
    search_text: str
    embedding_text: str
    source_input_hash: str
    card_content_hash: str
    embedding_content_hash: str
    generator_profile_hash: str
    generator_version: str
    provider: str
    model: str
    prompt_version: str
    provenance_refs: tuple[ProvenanceRef, ...]
    owning_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        _validate_projection_identity(
            self.resource_id,
            self.source_version,
            self.card_version,
        )
        if self.card_version == 0:
            raise ValueError("card_version must be positive")
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_non_empty_string(self.status, "status")
        require_non_negative_int(self.schema_version, "schema_version")
        if self.schema_version == 0:
            raise ValueError("schema_version must be positive")
        for value, name in (
            (self.name, "name"),
            (self.summary, "summary"),
            (self.search_text, "search_text"),
            (self.embedding_text, "embedding_text"),
            (self.source_input_hash, "source_input_hash"),
            (self.card_content_hash, "card_content_hash"),
            (self.embedding_content_hash, "embedding_content_hash"),
            (self.generator_profile_hash, "generator_profile_hash"),
            (self.generator_version, "generator_version"),
            (self.provider, "provider"),
            (self.model, "model"),
            (self.prompt_version, "prompt_version"),
        ):
            require_non_empty_string(value, name)
        _validate_projection_strings(self.aliases, "aliases")
        _validate_projection_strings(self.keywords, "keywords")
        if not isinstance(self.provenance_refs, tuple) or not self.provenance_refs:
            raise ValueError("provenance_refs must be a non-empty tuple")
        if any(not isinstance(item, ProvenanceRef) for item in self.provenance_refs):
            raise ValueError("provenance_refs must contain only ProvenanceRef values")
        if len(set(self.provenance_refs)) != len(self.provenance_refs):
            raise ValueError("provenance_refs must not contain duplicates")
        if self.resource_type == "entity" and self.owning_topic_resource_id is None:
            raise ValueError("an Entity Semantic Card requires owning_topic_resource_id")
        if self.resource_type != "entity" and self.owning_topic_resource_id is not None:
            raise ValueError("only an Entity Semantic Card may carry owning_topic_resource_id")
        if self.owning_topic_resource_id is not None:
            require_non_empty_string(
                self.owning_topic_resource_id,
                "owning_topic_resource_id",
            )


@dataclass(frozen=True, slots=True)
class EmbeddingProjection:
    """An embedding result whose content hash identifies its Search Card input.

    ``source_version`` and ``projection_generation`` identify the card claimed by
    the producer.  A writer may promote a still-leased result to a newer current
    card only when the content hash is unchanged; unleased writes remain bound to
    the exact supplied epoch.
    """

    resource_id: ResourceId
    source_version: int
    embedding: tuple[float, ...]
    model_version: str
    content_hash: str
    projection_generation: int
    claim_token: str | None = None

    def __post_init__(self) -> None:
        _validate_projection_identity(
            self.resource_id,
            self.source_version,
            self.projection_generation,
        )
        if not isinstance(self.embedding, tuple) or not self.embedding:
            raise ValueError("embedding must be a non-empty tuple")
        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            for value in self.embedding
        ):
            raise ValueError("embedding values must be finite numbers")
        require_non_empty_string(self.model_version, "model_version")
        require_non_empty_string(self.content_hash, "content_hash")
        if self.claim_token is not None:
            require_non_empty_string(self.claim_token, "claim_token")


@dataclass(frozen=True, slots=True)
class DomainSummaryProjection:
    """A rebuildable AI Summary for a Domain graph projection."""

    resource_id: ResourceId
    resource_type: ResourceType
    source_version: int
    summary: str
    content_hash: str
    model_version: str
    projection_generation: int
    provenance_refs: tuple[ProvenanceRef, ...]

    def __post_init__(self) -> None:
        _validate_projection_identity(
            self.resource_id,
            self.source_version,
            self.projection_generation,
        )
        require_non_empty_string(self.resource_type, "resource_type")
        if self.resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ValueError("a Domain Summary requires a Domain resource_type")
        require_non_empty_string(self.summary, "summary")
        require_non_empty_string(self.content_hash, "content_hash")
        require_non_empty_string(self.model_version, "model_version")
        if not isinstance(self.provenance_refs, tuple) or not self.provenance_refs:
            raise ValueError("provenance_refs must be a non-empty tuple")
        if len(set(self.provenance_refs)) != len(self.provenance_refs):
            raise ValueError("provenance_refs must not contain duplicates")
        if any(not isinstance(reference, ProvenanceRef) for reference in self.provenance_refs):
            raise ValueError("provenance_refs items must be ProvenanceRef values")


@dataclass(frozen=True, slots=True)
class SearchMaterialClear:
    """Clear rebuildable search material while preserving Resource graph identity.

    Storage adapters must retain the physical Resource/Domain endpoint and its
    Connections.  Only the optional searchable label plus Search Card, Embedding,
    Summary, lease, and retry projections are removed.
    """

    resource_id: ResourceId
    source_version: int
    projection_generation: int

    def __post_init__(self) -> None:
        _validate_projection_identity(
            self.resource_id,
            self.source_version,
            self.projection_generation,
        )


@dataclass(frozen=True, slots=True)
class SearchCardProjectionBatch:
    items: tuple[SearchCardProjection, ...]

    def __post_init__(self) -> None:
        _validate_projection_batch(self.items, SearchCardProjection)


@dataclass(frozen=True, slots=True)
class ResourceIdentityProjectionBatch:
    items: tuple[ResourceIdentityProjection, ...]

    def __post_init__(self) -> None:
        _validate_projection_batch(self.items, ResourceIdentityProjection)


@dataclass(frozen=True, slots=True)
class SemanticCardProjectionBatch:
    items: tuple[SemanticCardProjection, ...]

    def __post_init__(self) -> None:
        _validate_projection_batch(self.items, SemanticCardProjection)


@dataclass(frozen=True, slots=True)
class EmbeddingProjectionBatch:
    items: tuple[EmbeddingProjection, ...]

    def __post_init__(self) -> None:
        _validate_projection_batch(self.items, EmbeddingProjection)


@dataclass(frozen=True, slots=True)
class DomainSummaryProjectionBatch:
    items: tuple[DomainSummaryProjection, ...]

    def __post_init__(self) -> None:
        _validate_projection_batch(self.items, DomainSummaryProjection)


@dataclass(frozen=True, slots=True)
class SearchMaterialClearBatch:
    items: tuple[SearchMaterialClear, ...]

    def __post_init__(self) -> None:
        _validate_projection_batch(self.items, SearchMaterialClear)


class ProjectionWriteStatus(StrEnum):
    """Minimal result vocabulary for idempotent projection writes."""

    APPLIED = "applied"
    UNCHANGED = "unchanged"
    IDENTITY_CONFLICT = "identity_conflict"
    STALE_REJECTED = "stale_rejected"
    RESOURCE_NOT_PROJECTED = "resource_not_projected"
    SOURCE_NOT_READY = "source_not_ready"


@dataclass(frozen=True, slots=True)
class ProjectionWriteOutcome:
    resource_id: ResourceId
    status: ProjectionWriteStatus

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if not isinstance(self.status, ProjectionWriteStatus):
            raise ValueError("status must be a ProjectionWriteStatus")


@dataclass(frozen=True, slots=True)
class ProjectionWriteResult:
    outcomes: tuple[ProjectionWriteOutcome, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.outcomes, tuple) or not self.outcomes:
            raise ValueError("outcomes must be a non-empty tuple")
        if any(not isinstance(outcome, ProjectionWriteOutcome) for outcome in self.outcomes):
            raise ValueError("outcomes items must be ProjectionWriteOutcome values")
        resource_ids = {outcome.resource_id for outcome in self.outcomes}
        if len(resource_ids) != len(self.outcomes):
            raise ValueError("outcomes must not contain duplicate resource IDs")


class ResourceProjectionWriter(Protocol):
    """Write independently produced artifacts within one guarded projection epoch."""

    async def upsert_resource_identities(
        self,
        batch: ResourceIdentityProjectionBatch,
    ) -> ProjectionWriteResult: ...

    async def upsert_search_cards(
        self,
        batch: SearchCardProjectionBatch,
    ) -> ProjectionWriteResult: ...

    async def upsert_semantic_cards(
        self,
        batch: SemanticCardProjectionBatch,
    ) -> ProjectionWriteResult: ...

    async def replace_embeddings(
        self,
        batch: EmbeddingProjectionBatch,
    ) -> ProjectionWriteResult: ...

    async def replace_domain_summaries(
        self,
        batch: DomainSummaryProjectionBatch,
    ) -> ProjectionWriteResult: ...

    async def clear_search_material(
        self,
        batch: SearchMaterialClearBatch,
    ) -> ProjectionWriteResult: ...


def _validate_projection_identity(
    resource_id: ResourceId,
    source_version: int,
    projection_generation: int,
) -> None:
    require_non_empty_string(resource_id, "resource_id")
    require_non_negative_int(source_version, "source_version")
    require_non_negative_int(projection_generation, "projection_generation")


def _validate_projection_batch[
    ProjectionItem: (
        ResourceIdentityProjection,
        SearchCardProjection,
        SemanticCardProjection,
        EmbeddingProjection,
        DomainSummaryProjection,
        SearchMaterialClear,
    )
](
    items: tuple[ProjectionItem, ...],
    expected_type: type[ProjectionItem],
) -> None:
    if not isinstance(items, tuple) or not items:
        raise ValueError("items must be a non-empty tuple")
    if any(not isinstance(item, expected_type) for item in items):
        raise ValueError(f"items must contain only {expected_type.__name__} values")
    resource_ids = {item.resource_id for item in items}
    if len(resource_ids) != len(items):
        raise ValueError("items must not contain duplicate resource IDs")


def _validate_projection_strings(values: tuple[str, ...], name: str) -> None:
    if not isinstance(values, tuple):
        raise ValueError(f"{name} must be a tuple")
    for value in values:
        require_non_empty_string(value, f"{name} item")
    if len(set(values)) != len(values):
        raise ValueError(f"{name} must not contain duplicates")
