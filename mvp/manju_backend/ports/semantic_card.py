"""Authoritative Semantic Card generation and projection contracts.

Semantic Cards are small, audited derived records.  PostgreSQL owns their
append-only versions and current pointer; Neo4j receives only a rebuildable
projection.  The three hashes deliberately identify different boundaries:

* ``source_input_hash`` identifies the authoritative source snapshot together
  with the generator profile, and is the compare-and-swap guard around a slow
  external Summary request.
* ``card_content_hash`` identifies the complete canonical Semantic Card.
* ``embedding_content_hash`` identifies only the canonical text sent to the
  embedding provider, allowing vectors to be reused when that text is unchanged.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import NewType, Protocol

from .types import (
    RESOURCE_TYPES,
    ProvenanceRef,
    ResourceId,
    ResourceStatus,
    ResourceType,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)

SemanticCardGenerationHandle = NewType("SemanticCardGenerationHandle", str)
SemanticCardProjectionHandle = NewType("SemanticCardProjectionHandle", str)
MAX_SEMANTIC_CARD_BATCH = 500


@dataclass(frozen=True, slots=True)
class SemanticCardDraft:
    """One validated Semantic Card ready for an authoritative publish."""

    resource_id: ResourceId
    resource_type: ResourceType
    status: ResourceStatus
    source_version: int
    name: str
    description: str
    summary: str
    aliases: tuple[str, ...]
    keywords: tuple[str, ...]
    search_text: str
    embedding_text: str
    schema_version: int
    source_input_hash: str
    generator_profile_hash: str
    generator_version: str
    provider: str
    model: str
    prompt_version: str
    provenance_refs: tuple[ProvenanceRef, ...]
    owning_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_non_empty_string(self.status, "status")
        require_non_negative_int(self.source_version, "source_version")
        require_non_empty_string(self.name, "name")
        if not isinstance(self.description, str):
            raise ValueError("description must be a string")
        require_non_empty_string(self.summary, "summary")
        _validate_string_tuple(self.aliases, "aliases")
        _validate_string_tuple(self.keywords, "keywords")
        require_non_empty_string(self.search_text, "search_text")
        require_non_empty_string(self.embedding_text, "embedding_text")
        require_positive_int(self.schema_version, "schema_version")
        for value, name in (
            (self.source_input_hash, "source_input_hash"),
            (self.generator_profile_hash, "generator_profile_hash"),
            (self.generator_version, "generator_version"),
            (self.provider, "provider"),
            (self.model, "model"),
            (self.prompt_version, "prompt_version"),
        ):
            require_non_empty_string(value, name)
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

    @property
    def card_content_hash(self) -> str:
        """Hash the complete canonical card, including generation provenance."""

        return _sha256_json(semantic_card_payload(self))

    @property
    def embedding_content_hash(self) -> str:
        """Hash exactly the text used as the Resource embedding input."""

        return _sha256_text(self.embedding_text)


@dataclass(frozen=True, slots=True)
class SemanticCardSnapshot:
    card_version: int
    card: SemanticCardDraft

    def __post_init__(self) -> None:
        require_positive_int(self.card_version, "card_version")
        if not isinstance(self.card, SemanticCardDraft):
            raise ValueError("card must be a SemanticCardDraft")


@dataclass(frozen=True, slots=True)
class SemanticCardGeneratorProfileState:
    """The singleton generation profile fence owned by PostgreSQL."""

    generator_profile_hash: str | None
    activation_revision: int

    def __post_init__(self) -> None:
        require_non_negative_int(self.activation_revision, "activation_revision")
        if self.activation_revision == 0:
            if self.generator_profile_hash is not None:
                raise ValueError("an uninitialized profile state must not carry a profile hash")
            return
        require_non_empty_string(self.generator_profile_hash, "generator_profile_hash")


@dataclass(frozen=True, slots=True)
class ActivateSemanticCardGeneratorProfile:
    """Explicitly compare-and-swap the singleton active generation profile."""

    generator_profile_hash: str
    expected_activation_revision: int
    expected_generator_profile_hash: str | None

    def __post_init__(self) -> None:
        require_non_empty_string(self.generator_profile_hash, "generator_profile_hash")
        require_non_negative_int(
            self.expected_activation_revision,
            "expected_activation_revision",
        )
        if self.expected_activation_revision == 0:
            if self.expected_generator_profile_hash is not None:
                raise ValueError(
                    "expected_generator_profile_hash must be absent at revision zero"
                )
            return
        require_non_empty_string(
            self.expected_generator_profile_hash,
            "expected_generator_profile_hash",
        )


class SemanticCardGeneratorProfileActivationStatus(StrEnum):
    ACTIVATED = "activated"
    UNCHANGED = "unchanged"
    CONFLICT = "conflict"


@dataclass(frozen=True, slots=True)
class SemanticCardGeneratorProfileActivationOutcome:
    status: SemanticCardGeneratorProfileActivationStatus
    state: SemanticCardGeneratorProfileState
    cancelled_generation_count: int

    def __post_init__(self) -> None:
        if not isinstance(self.status, SemanticCardGeneratorProfileActivationStatus):
            raise ValueError("status must be a SemanticCardGeneratorProfileActivationStatus")
        if not isinstance(self.state, SemanticCardGeneratorProfileState):
            raise ValueError("state must be a SemanticCardGeneratorProfileState")
        require_non_negative_int(
            self.cancelled_generation_count,
            "cancelled_generation_count",
        )
        if (
            self.status is not SemanticCardGeneratorProfileActivationStatus.ACTIVATED
            and self.cancelled_generation_count != 0
        ):
            raise ValueError("only an activated profile may cancel generation jobs")


class SemanticCardGeneratorProfileInactiveError(RuntimeError):
    """Raised when an ordinary worker is configured for a non-active profile."""

    def __init__(
        self,
        requested_generator_profile_hash: str,
        state: SemanticCardGeneratorProfileState,
    ) -> None:
        require_non_empty_string(
            requested_generator_profile_hash,
            "requested_generator_profile_hash",
        )
        if not isinstance(state, SemanticCardGeneratorProfileState):
            raise ValueError("state must be a SemanticCardGeneratorProfileState")
        self.requested_generator_profile_hash = requested_generator_profile_hash
        self.state = state
        super().__init__(
            "Semantic Card generator profile is not active "
            f"(active={state.generator_profile_hash!r}, "
            f"revision={state.activation_revision})"
        )


@dataclass(frozen=True, slots=True)
class EnsureSemanticCardGenerationJobs:
    generator_profile_hash: str
    limit: int = 100

    def __post_init__(self) -> None:
        require_non_empty_string(self.generator_profile_hash, "generator_profile_hash")
        _validate_limit(self.limit)


@dataclass(frozen=True, slots=True)
class SemanticCardGenerationJob:
    handle: SemanticCardGenerationHandle
    resource_id: ResourceId
    resource_type: ResourceType
    status: ResourceStatus
    source_version: int
    name: str
    description: str
    source_input_hash: str
    generator_profile_hash: str
    activation_revision: int
    attempt_count: int
    owning_topic_resource_id: ResourceId | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.handle, "handle")
        require_non_empty_string(self.resource_id, "resource_id")
        if self.resource_type not in RESOURCE_TYPES:
            raise ValueError(f"unknown concrete resource_type: {self.resource_type!r}")
        require_non_empty_string(self.status, "status")
        require_non_negative_int(self.source_version, "source_version")
        require_non_empty_string(self.name, "name")
        if not isinstance(self.description, str):
            raise ValueError("description must be a string")
        require_non_empty_string(self.source_input_hash, "source_input_hash")
        require_non_empty_string(self.generator_profile_hash, "generator_profile_hash")
        require_positive_int(self.activation_revision, "activation_revision")
        require_positive_int(self.attempt_count, "attempt_count")
        if self.resource_type == "entity" and self.owning_topic_resource_id is None:
            raise ValueError("an Entity generation job requires owning_topic_resource_id")
        if self.resource_type != "entity" and self.owning_topic_resource_id is not None:
            raise ValueError("only an Entity generation job may carry owning_topic_resource_id")
        if self.owning_topic_resource_id is not None:
            require_non_empty_string(
                self.owning_topic_resource_id,
                "owning_topic_resource_id",
            )


@dataclass(frozen=True, slots=True)
class SemanticCardGenerationClaim:
    consumer: str
    generator_profile_hash: str
    limit: int = 20
    lease_seconds: int = 120

    def __post_init__(self) -> None:
        require_non_empty_string(self.consumer, "consumer")
        require_non_empty_string(self.generator_profile_hash, "generator_profile_hash")
        _validate_limit(self.limit)
        require_positive_int(self.lease_seconds, "lease_seconds")
        if self.lease_seconds > 3_600:
            raise ValueError("lease_seconds must not exceed 3600")


@dataclass(frozen=True, slots=True)
class ClaimedSemanticCardGenerations:
    claim_token: str | None
    items: tuple[SemanticCardGenerationJob, ...]

    def __post_init__(self) -> None:
        _validate_claim(self.claim_token, self.items, SemanticCardGenerationJob)
        resource_ids = tuple(item.resource_id for item in self.items)
        if len(set(resource_ids)) != len(resource_ids):
            raise ValueError("a generation claim must not contain duplicate Resource IDs")


@dataclass(frozen=True, slots=True)
class ResolveSemanticCardGenerations:
    claim_token: str
    handles: tuple[SemanticCardGenerationHandle, ...]

    def __post_init__(self) -> None:
        _validate_resolution(self.claim_token, self.handles)


@dataclass(frozen=True, slots=True)
class FailSemanticCardGenerations:
    resolution: ResolveSemanticCardGenerations
    retry_after_seconds: int
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.resolution, ResolveSemanticCardGenerations):
            raise ValueError("resolution must be ResolveSemanticCardGenerations")
        require_positive_int(self.retry_after_seconds, "retry_after_seconds")
        if self.retry_after_seconds > 86_400:
            raise ValueError("retry_after_seconds must not exceed 86400")
        require_non_empty_string(self.reason, "reason")


@dataclass(frozen=True, slots=True)
class PublishSemanticCard:
    claim_token: str
    handle: SemanticCardGenerationHandle
    draft: SemanticCardDraft

    def __post_init__(self) -> None:
        require_non_empty_string(self.claim_token, "claim_token")
        require_non_empty_string(self.handle, "handle")
        if not isinstance(self.draft, SemanticCardDraft):
            raise ValueError("draft must be a SemanticCardDraft")


class SemanticCardPublishStatus(StrEnum):
    PUBLISHED = "published"
    UNCHANGED = "unchanged"
    STALE_REJECTED = "stale_rejected"


@dataclass(frozen=True, slots=True)
class SemanticCardPublishOutcome:
    status: SemanticCardPublishStatus
    card: SemanticCardSnapshot | None

    def __post_init__(self) -> None:
        if not isinstance(self.status, SemanticCardPublishStatus):
            raise ValueError("status must be a SemanticCardPublishStatus")
        if self.status in (
            SemanticCardPublishStatus.PUBLISHED,
            SemanticCardPublishStatus.UNCHANGED,
        ):
            if not isinstance(self.card, SemanticCardSnapshot):
                raise ValueError("a successful publish requires a Semantic Card")
        elif self.card is not None:
            raise ValueError("a rejected publish must not return a Semantic Card")


@dataclass(frozen=True, slots=True)
class SemanticCardProjectionChange:
    """One outbox invalidation hydrated with the current authoritative card."""

    handle: SemanticCardProjectionHandle
    event_card_version: int
    attempt_count: int
    current: SemanticCardSnapshot

    def __post_init__(self) -> None:
        require_non_empty_string(self.handle, "handle")
        require_positive_int(self.event_card_version, "event_card_version")
        require_positive_int(self.attempt_count, "attempt_count")
        if not isinstance(self.current, SemanticCardSnapshot):
            raise ValueError("current must be a SemanticCardSnapshot")
        if self.current.card_version < self.event_card_version:
            raise ValueError("current card cannot be older than its projection event")


@dataclass(frozen=True, slots=True)
class SemanticCardProjectionClaim:
    consumer: str
    limit: int = 100
    lease_seconds: int = 60

    def __post_init__(self) -> None:
        require_non_empty_string(self.consumer, "consumer")
        _validate_limit(self.limit)
        require_positive_int(self.lease_seconds, "lease_seconds")
        if self.lease_seconds > 3_600:
            raise ValueError("lease_seconds must not exceed 3600")


@dataclass(frozen=True, slots=True)
class ClaimedSemanticCardProjectionChanges:
    claim_token: str | None
    items: tuple[SemanticCardProjectionChange, ...]

    def __post_init__(self) -> None:
        _validate_claim(self.claim_token, self.items, SemanticCardProjectionChange)
        resource_ids = tuple(item.current.card.resource_id for item in self.items)
        if len(set(resource_ids)) != len(resource_ids):
            raise ValueError("a projection claim must not contain duplicate Resource IDs")


@dataclass(frozen=True, slots=True)
class ResolveSemanticCardProjectionChanges:
    claim_token: str
    handles: tuple[SemanticCardProjectionHandle, ...]

    def __post_init__(self) -> None:
        _validate_resolution(self.claim_token, self.handles)


@dataclass(frozen=True, slots=True)
class FailSemanticCardProjectionChanges:
    resolution: ResolveSemanticCardProjectionChanges
    retry_after_seconds: int
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.resolution, ResolveSemanticCardProjectionChanges):
            raise ValueError("resolution must be ResolveSemanticCardProjectionChanges")
        require_positive_int(self.retry_after_seconds, "retry_after_seconds")
        if self.retry_after_seconds > 86_400:
            raise ValueError("retry_after_seconds must not exceed 86400")
        require_non_empty_string(self.reason, "reason")


class SemanticCardStore(Protocol):
    """Own card generation work, audited versions, and projection invalidations."""

    async def get_generator_profile(
        self,
    ) -> SemanticCardGeneratorProfileState: ...

    async def activate_generator_profile(
        self,
        command: ActivateSemanticCardGeneratorProfile,
    ) -> SemanticCardGeneratorProfileActivationOutcome: ...

    async def ensure_generation_jobs(
        self,
        request: EnsureSemanticCardGenerationJobs,
    ) -> int: ...

    async def claim_generations(
        self,
        claim: SemanticCardGenerationClaim,
    ) -> ClaimedSemanticCardGenerations: ...

    async def publish(
        self,
        request: PublishSemanticCard,
    ) -> SemanticCardPublishOutcome: ...

    async def complete_generations(
        self,
        resolution: ResolveSemanticCardGenerations,
    ) -> None: ...

    async def fail_generations(
        self,
        failure: FailSemanticCardGenerations,
    ) -> None: ...

    async def claim_projection_changes(
        self,
        claim: SemanticCardProjectionClaim,
    ) -> ClaimedSemanticCardProjectionChanges: ...

    async def complete_projection_changes(
        self,
        resolution: ResolveSemanticCardProjectionChanges,
    ) -> None: ...

    async def fail_projection_changes(
        self,
        failure: FailSemanticCardProjectionChanges,
    ) -> None: ...


def semantic_card_source_input_hash(
    *,
    resource_id: ResourceId,
    resource_type: ResourceType,
    status: ResourceStatus,
    source_version: int,
    name: str,
    description: str,
    generator_profile_hash: str,
    owning_topic_resource_id: ResourceId | None,
) -> str:
    """Hash the exact authoritative metadata snapshot supplied to a generator."""

    require_non_empty_string(resource_id, "resource_id")
    if resource_type not in RESOURCE_TYPES:
        raise ValueError(f"unknown concrete resource_type: {resource_type!r}")
    require_non_empty_string(status, "status")
    require_non_negative_int(source_version, "source_version")
    require_non_empty_string(name, "name")
    if not isinstance(description, str):
        raise ValueError("description must be a string")
    require_non_empty_string(generator_profile_hash, "generator_profile_hash")
    if resource_type == "entity" and owning_topic_resource_id is None:
        raise ValueError("an Entity source input requires owning_topic_resource_id")
    if resource_type != "entity" and owning_topic_resource_id is not None:
        raise ValueError("only an Entity source input may carry owning_topic_resource_id")
    return _sha256_json(
        {
            "generator_profile_hash": generator_profile_hash,
            "resource": {
                "description": description,
                "name": name,
                "owning_topic_resource_id": (
                    None if owning_topic_resource_id is None else str(owning_topic_resource_id)
                ),
                "resource_id": str(resource_id),
                "resource_type": str(resource_type),
                "source_version": source_version,
                "status": str(status),
            },
        }
    )


def semantic_card_payload(card: SemanticCardDraft) -> dict[str, object]:
    """Return the canonical JSON object persisted as one audited card version."""

    if not isinstance(card, SemanticCardDraft):
        raise ValueError("card must be a SemanticCardDraft")
    return {
        "aliases": list(card.aliases),
        "description": card.description,
        "embedding_text": card.embedding_text,
        "generation": {
            "generator_profile_hash": card.generator_profile_hash,
            "generator_version": card.generator_version,
            "model": card.model,
            "prompt_version": card.prompt_version,
            "provider": card.provider,
            "source_input_hash": card.source_input_hash,
        },
        "keywords": list(card.keywords),
        "name": card.name,
        "owning_topic_resource_id": (
            None if card.owning_topic_resource_id is None else str(card.owning_topic_resource_id)
        ),
        "provenance_refs": [
            {
                "locator": reference.locator,
                "resource_id": str(reference.resource_id),
                "source_version": reference.source_version,
            }
            for reference in card.provenance_refs
        ],
        "resource_id": str(card.resource_id),
        "resource_type": str(card.resource_type),
        "schema_version": card.schema_version,
        "search_text": card.search_text,
        "source_version": card.source_version,
        "status": str(card.status),
        "summary": card.summary,
    }


def _validate_string_tuple(values: tuple[str, ...], name: str) -> None:
    if not isinstance(values, tuple):
        raise ValueError(f"{name} must be a tuple")
    for value in values:
        require_non_empty_string(value, f"{name} item")
    if len(set(values)) != len(values):
        raise ValueError(f"{name} must not contain duplicates")


def _validate_limit(limit: int) -> None:
    require_positive_int(limit, "limit")
    if limit > MAX_SEMANTIC_CARD_BATCH:
        raise ValueError(f"limit must not exceed {MAX_SEMANTIC_CARD_BATCH}")


def _validate_claim[Item: (SemanticCardGenerationJob, SemanticCardProjectionChange)](
    claim_token: str | None,
    items: tuple[Item, ...],
    expected_type: type[Item],
) -> None:
    if not isinstance(items, tuple) or any(not isinstance(item, expected_type) for item in items):
        raise ValueError(f"items must contain only {expected_type.__name__} values")
    if len(items) > MAX_SEMANTIC_CARD_BATCH:
        raise ValueError(f"items must not contain more than {MAX_SEMANTIC_CARD_BATCH} values")
    if items:
        require_non_empty_string(claim_token, "claim_token")
    elif claim_token is not None:
        raise ValueError("an empty claim must not carry claim_token")


def _validate_resolution(
    claim_token: str,
    handles: tuple[str, ...],
) -> None:
    require_non_empty_string(claim_token, "claim_token")
    if not isinstance(handles, tuple) or not handles:
        raise ValueError("handles must be a non-empty tuple")
    if len(handles) > MAX_SEMANTIC_CARD_BATCH:
        raise ValueError(f"handles must not contain more than {MAX_SEMANTIC_CARD_BATCH} values")
    for handle in handles:
        require_non_empty_string(handle, "handles item")
    if len(set(handles)) != len(handles):
        raise ValueError("handles must not contain duplicates")


def _sha256_json(value: object) -> str:
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return _sha256_text(canonical)


def _sha256_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()
