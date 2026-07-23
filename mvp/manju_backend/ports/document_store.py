"""Model-neutral storage contract for JSON-compatible documents."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from .types import require_non_empty_string

MAX_DOCUMENT_BATCH = 500
_MIN_SIGNED_64_BIT_INTEGER = -(1 << 63)
_MAX_SIGNED_64_BIT_INTEGER = (1 << 63) - 1

type JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]


class DocumentStoreUnavailable(RuntimeError):
    """Raised when the configured document store cannot complete an operation."""


@dataclass(frozen=True, slots=True)
class DocumentRecord:
    """One opaque JSON value addressed by a caller-owned stable key."""

    document_key: str
    body: JsonValue

    def __post_init__(self) -> None:
        _validate_document_key(self.document_key, "document_key")
        object.__setattr__(self, "body", _normalize_json(self.body))


@dataclass(frozen=True, slots=True)
class DocumentKeyBatch:
    """A bounded ordered set of keys within one logical namespace."""

    namespace: str
    document_keys: tuple[str, ...]

    def __post_init__(self) -> None:
        _validate_namespace(self.namespace)
        _validate_batch(self.document_keys, "document_keys")
        for document_key in self.document_keys:
            _validate_document_key(document_key, "document_keys item")
        if len(set(self.document_keys)) != len(self.document_keys):
            raise ValueError("document_keys must not contain duplicates")


@dataclass(frozen=True, slots=True)
class DocumentRecordBatch:
    """A bounded replace-upsert batch within one logical namespace."""

    namespace: str
    items: tuple[DocumentRecord, ...]

    def __post_init__(self) -> None:
        _validate_namespace(self.namespace)
        _validate_batch(self.items, "items")
        if any(not isinstance(item, DocumentRecord) for item in self.items):
            raise ValueError("items must contain only DocumentRecord values")
        document_keys = {item.document_key for item in self.items}
        if len(document_keys) != len(self.items):
            raise ValueError("items must not contain duplicate document keys")


class DocumentStore(Protocol):
    """Batch access to opaque JSON documents.

    Reads preserve the caller's key order and omit missing documents. Replacements
    are full-document upserts, and deletes are idempotent.
    """

    async def get_documents(
        self,
        query: DocumentKeyBatch,
    ) -> tuple[DocumentRecord, ...]: ...

    async def replace_documents(self, batch: DocumentRecordBatch) -> None: ...

    async def delete_documents(self, batch: DocumentKeyBatch) -> None: ...


def _validate_namespace(value: str) -> None:
    require_non_empty_string(value, "namespace")
    _validate_unicode_scalar_string(value, "namespace")
    if value != value.strip():
        raise ValueError("namespace must not have leading or trailing whitespace")
    if "\x00" in value:
        raise ValueError("namespace must not contain null bytes")
    if "$" in value:
        raise ValueError("namespace must not contain '$'")
    if value.startswith(".") or value.endswith(".") or ".." in value:
        raise ValueError("namespace contains an invalid dot sequence")
    if value.startswith("system."):
        raise ValueError("namespace must not use the reserved 'system.' prefix")


def _validate_document_key(value: str, field_name: str) -> None:
    require_non_empty_string(value, field_name)
    _validate_unicode_scalar_string(value, field_name)


def _validate_batch(values: tuple[object, ...], field_name: str) -> None:
    if not isinstance(values, tuple) or not values:
        raise ValueError(f"{field_name} must be a non-empty tuple")
    if len(values) > MAX_DOCUMENT_BATCH:
        raise ValueError(f"{field_name} must not contain more than {MAX_DOCUMENT_BATCH} values")


def _normalize_json(value: object) -> JsonValue:
    return _normalize_json_value(value, active_container_ids=set())


def _normalize_json_value(
    value: object,
    *,
    active_container_ids: set[int],
) -> JsonValue:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        _validate_unicode_scalar_string(value, "body strings")
        return value
    if isinstance(value, int):
        if not _MIN_SIGNED_64_BIT_INTEGER <= value <= _MAX_SIGNED_64_BIT_INTEGER:
            raise ValueError("body integers must be within the signed 64-bit range")
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("body numbers must be finite")
        return value
    if isinstance(value, list):
        return _normalize_json_list(value, active_container_ids=active_container_ids)
    if isinstance(value, dict):
        return _normalize_json_object(value, active_container_ids=active_container_ids)
    raise ValueError("body must contain only JSON-compatible values")


def _normalize_json_list(
    value: list[object],
    *,
    active_container_ids: set[int],
) -> list[JsonValue]:
    container_id = id(value)
    if container_id in active_container_ids:
        raise ValueError("body must not contain recursive containers")
    active_container_ids.add(container_id)
    try:
        return [
            _normalize_json_value(item, active_container_ids=active_container_ids) for item in value
        ]
    finally:
        active_container_ids.remove(container_id)


def _normalize_json_object(
    value: dict[object, object],
    *,
    active_container_ids: set[int],
) -> dict[str, JsonValue]:
    container_id = id(value)
    if container_id in active_container_ids:
        raise ValueError("body must not contain recursive containers")
    active_container_ids.add(container_id)
    try:
        normalized: dict[str, JsonValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("body object keys must be strings")
            if "\x00" in key:
                raise ValueError("body object keys must not contain null bytes")
            _validate_unicode_scalar_string(key, "body object keys")
            normalized[key] = _normalize_json_value(
                item,
                active_container_ids=active_container_ids,
            )
        return normalized
    finally:
        active_container_ids.remove(container_id)


def _validate_unicode_scalar_string(value: str, field_name: str) -> None:
    if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise ValueError(f"{field_name} must not contain Unicode surrogate code points")
