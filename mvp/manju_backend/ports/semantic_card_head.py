"""Authoritative reads of the current Semantic Card pointer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .resource_registry import validate_resource_id_batch
from .types import ResourceId, require_non_empty_string, require_positive_int


@dataclass(frozen=True, slots=True)
class SemanticCardHead:
    """The PostgreSQL-owned current Semantic Card version for one Resource."""

    resource_id: ResourceId
    card_version: int

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        require_positive_int(self.card_version, "card_version")


class SemanticCardHeadCatalog(Protocol):
    """Read current Semantic Card pointers without exposing authority tables."""

    async def get_semantic_card_heads(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[SemanticCardHead, ...]: ...


def validate_semantic_card_head_resource_ids(
    resource_ids: tuple[ResourceId, ...],
) -> None:
    """Apply the shared bounded Resource batch contract to head reads."""

    validate_resource_id_batch(resource_ids)
