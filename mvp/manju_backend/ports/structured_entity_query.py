"""Bounded, storage-neutral reads for structured SQL Topic Properties."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .domain_model import PropertyScalar, PropertyValue, _is_property_scalar
from .resource_registry import MAX_RESOURCE_BATCH
from .types import (
    ResourceId,
    require_non_empty_string,
    require_non_negative_int,
    require_positive_int,
)

MAX_TOPIC_QUERY_PAGE = 200


@dataclass(frozen=True, slots=True)
class EntityPropertyRead:
    resource_ids: tuple[ResourceId, ...]
    property_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_non_empty_unique_strings(self.resource_ids, "resource_ids", MAX_RESOURCE_BATCH)
        if not isinstance(self.property_keys, tuple):
            raise ValueError("property_keys must be a tuple")
        for key in self.property_keys:
            require_non_empty_string(key, "property_keys item")
        if len(set(self.property_keys)) != len(self.property_keys):
            raise ValueError("property_keys must not contain duplicates")


class PropertyFilterOperator(StrEnum):
    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IN = "in"


type PropertyFilterValue = PropertyScalar | tuple[PropertyScalar, ...]


@dataclass(frozen=True, slots=True)
class PropertyFilter:
    property_key: str
    operator: PropertyFilterOperator
    value: PropertyFilterValue

    def __post_init__(self) -> None:
        require_non_empty_string(self.property_key, "property_key")
        if not isinstance(self.operator, PropertyFilterOperator):
            raise ValueError("operator must be a PropertyFilterOperator")
        if self.operator is PropertyFilterOperator.IN:
            if not isinstance(self.value, tuple) or not self.value:
                raise ValueError("IN requires a non-empty tuple value")
            if len(self.value) > 100:
                raise ValueError("IN must not contain more than 100 values")
            if any(not _is_property_scalar(item) for item in self.value):
                raise ValueError("IN values must be supported Property scalars")
        elif isinstance(self.value, tuple):
            raise ValueError("only IN accepts a tuple value")
        elif not _is_property_scalar(self.value):
            raise ValueError("value must be a supported Property scalar")


class SortDirection(StrEnum):
    ASC = "asc"
    DESC = "desc"


@dataclass(frozen=True, slots=True)
class PropertyOrder:
    property_key: str
    direction: SortDirection = SortDirection.ASC

    def __post_init__(self) -> None:
        require_non_empty_string(self.property_key, "property_key")
        if not isinstance(self.direction, SortDirection):
            raise ValueError("direction must be a SortDirection")


@dataclass(frozen=True, slots=True)
class TopicEntityQuery:
    topic_resource_id: ResourceId
    filters: tuple[PropertyFilter, ...] = ()
    order_by: tuple[PropertyOrder, ...] = ()
    property_keys: tuple[str, ...] = ()
    cursor: str | None = None
    limit: int = 50

    def __post_init__(self) -> None:
        require_non_empty_string(self.topic_resource_id, "topic_resource_id")
        if not isinstance(self.filters, tuple) or any(
            not isinstance(item, PropertyFilter) for item in self.filters
        ):
            raise ValueError("filters must contain only PropertyFilter values")
        if len(self.filters) > 20:
            raise ValueError("filters must not contain more than 20 values")
        if not isinstance(self.order_by, tuple) or any(
            not isinstance(item, PropertyOrder) for item in self.order_by
        ):
            raise ValueError("order_by must contain only PropertyOrder values")
        if len(self.order_by) > 5:
            raise ValueError("order_by must not contain more than 5 values")
        if not isinstance(self.property_keys, tuple):
            raise ValueError("property_keys must be a tuple")
        for key in self.property_keys:
            require_non_empty_string(key, "property_keys item")
        if len(set(self.property_keys)) != len(self.property_keys):
            raise ValueError("property_keys must not contain duplicates")
        if self.cursor is not None:
            require_non_empty_string(self.cursor, "cursor")
        require_positive_int(self.limit, "limit")
        if self.limit > MAX_TOPIC_QUERY_PAGE:
            raise ValueError(f"limit must not exceed {MAX_TOPIC_QUERY_PAGE}")


@dataclass(frozen=True, slots=True)
class EntityPropertySnapshot:
    entity_resource_id: ResourceId
    topic_resource_id: ResourceId
    source_version: int
    property_values: tuple[PropertyValue, ...]

    def __post_init__(self) -> None:
        require_non_empty_string(self.entity_resource_id, "entity_resource_id")
        require_non_empty_string(self.topic_resource_id, "topic_resource_id")
        require_non_negative_int(self.source_version, "source_version")
        if not isinstance(self.property_values, tuple) or any(
            not isinstance(item, PropertyValue) for item in self.property_values
        ):
            raise ValueError("property_values must contain only PropertyValue values")
        keys = [item.key for item in self.property_values]
        if len(set(keys)) != len(keys):
            raise ValueError("property_values must not contain duplicate keys")


@dataclass(frozen=True, slots=True)
class EntityPropertyPage:
    items: tuple[EntityPropertySnapshot, ...]
    next_cursor: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or any(
            not isinstance(item, EntityPropertySnapshot) for item in self.items
        ):
            raise ValueError("items must contain only EntityPropertySnapshot values")
        if len(self.items) > MAX_TOPIC_QUERY_PAGE:
            raise ValueError(f"items must not contain more than {MAX_TOPIC_QUERY_PAGE} values")
        if self.next_cursor is not None:
            require_non_empty_string(self.next_cursor, "next_cursor")


class StructuredEntityQuery(Protocol):
    async def read_entities(
        self, request: EntityPropertyRead
    ) -> tuple[EntityPropertySnapshot, ...]: ...

    async def query_topic(self, request: TopicEntityQuery) -> EntityPropertyPage: ...


def _validate_non_empty_unique_strings(
    values: tuple[str, ...], field_name: str, maximum: int
) -> None:
    if not isinstance(values, tuple) or not values:
        raise ValueError(f"{field_name} must be a non-empty tuple")
    if len(values) > maximum:
        raise ValueError(f"{field_name} must not contain more than {maximum} values")
    for value in values:
        require_non_empty_string(value, f"{field_name} item")
    if len(set(values)) != len(values):
        raise ValueError(f"{field_name} must not contain duplicates")
