"""Storage-neutral value types shared by backend capability ports.

These types deliberately contain no database concepts.  In particular, a
``ResourceId`` is the same public address regardless of which adapter serves a
request, and the concrete Resource type vocabulary remains backend-owned.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, NewType

ResourceId = NewType("ResourceId", str)
ResourceType = NewType("ResourceType", str)
ResourceStatus = NewType("ResourceStatus", str)

# Domain and Definition are categories derived from these concrete Resource
# types; neither category is itself a valid ``resource_type`` value.
DOMAIN_RESOURCE_TYPES: Final[frozenset[ResourceType]] = frozenset(
    ResourceType(value) for value in ("entity", "project", "topic")
)
DEFINITION_RESOURCE_TYPES: Final[frozenset[ResourceType]] = frozenset(
    ResourceType(value)
    for value in ("topic_template", "connection_type", "view", "action", "calculation")
)
RESOURCE_TYPES: Final[frozenset[ResourceType]] = DOMAIN_RESOURCE_TYPES | DEFINITION_RESOURCE_TYPES


def require_non_empty_string(value: str, field_name: str) -> None:
    """Reject missing identifiers and other blank string values."""

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def require_non_negative_int(value: int, field_name: str) -> None:
    """Validate source and projection versions without accepting booleans."""

    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")


def require_positive_int(value: int, field_name: str) -> None:
    """Validate bounded query limits without accepting booleans."""

    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class ProvenanceRef:
    """A lightweight reference to evidence supporting a graph projection.

    ``locator`` may identify a passage, row, or object fragment inside the
    referenced Resource.  It is an opaque backend value, never a database ID.
    """

    resource_id: ResourceId
    source_version: int | None = None
    locator: str | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.resource_id, "resource_id")
        if self.source_version is not None:
            require_non_negative_int(self.source_version, "source_version")
        if self.locator is not None:
            require_non_empty_string(self.locator, "locator")
