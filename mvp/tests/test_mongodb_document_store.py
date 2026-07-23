from __future__ import annotations

import asyncio
import traceback
from dataclasses import dataclass
from typing import Any, cast

import pytest
from bson.errors import InvalidBSON, InvalidDocument, InvalidStringData
from pymongo.errors import AutoReconnect

from manju_backend.ports.document_store import (
    DocumentKeyBatch,
    DocumentRecord,
    DocumentRecordBatch,
    DocumentStoreUnavailable,
)
from manju_database.mongodb import MongoDocumentStore, MongoRuntime
from manju_database.mongodb import document_store as document_store_module


class _FakeCursor:
    def __init__(
        self,
        rows: list[dict[str, Any]] | None = None,
        *,
        error: BaseException | None = None,
    ) -> None:
        self._rows = [] if rows is None else rows
        self._error = error
        self.lengths: list[int | None] = []

    async def to_list(self, *, length: int | None = None) -> list[dict[str, Any]]:
        self.lengths.append(length)
        if self._error is not None:
            raise self._error
        return self._rows


class _FakeCollection:
    def __init__(self) -> None:
        self.cursor = _FakeCursor()
        self.find_calls: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self.bulk_calls: list[tuple[list[Any], bool]] = []
        self.delete_calls: list[dict[str, Any]] = []
        self.bulk_error: BaseException | None = None
        self.delete_error: BaseException | None = None

    def find(
        self,
        query: dict[str, Any],
        projection: dict[str, Any],
    ) -> _FakeCursor:
        self.find_calls.append((query, projection))
        return self.cursor

    async def bulk_write(self, operations: list[Any], *, ordered: bool) -> None:
        if self.bulk_error is not None:
            raise self.bulk_error
        self.bulk_calls.append((operations, ordered))

    async def delete_many(self, query: dict[str, Any]) -> None:
        if self.delete_error is not None:
            raise self.delete_error
        self.delete_calls.append(query)


class _FakeRuntime:
    def __init__(self, collection: _FakeCollection) -> None:
        self._collection = collection
        self.namespaces: list[str] = []

    def collection(self, namespace: str) -> _FakeCollection:
        self.namespaces.append(namespace)
        return self._collection


@dataclass
class _Replace:
    query: dict[str, Any]
    replacement: dict[str, Any]
    upsert: bool


def _store() -> tuple[MongoDocumentStore, _FakeRuntime, _FakeCollection]:
    collection = _FakeCollection()
    runtime = _FakeRuntime(collection)
    store = MongoDocumentStore(cast(MongoRuntime, runtime))
    return store, runtime, collection


def test_get_uses_one_in_query_preserves_order_and_omits_missing() -> None:
    store, runtime, collection = _store()
    collection.cursor = _FakeCursor(
        [
            {"_id": "document-1", "body": {"value": 1}},
            {"_id": "document-3", "body": {"value": 3}},
        ]
    )
    query = DocumentKeyBatch(
        namespace="documents",
        document_keys=("document-3", "document-2", "document-1"),
    )

    records = asyncio.run(store.get_documents(query))

    assert records == (
        DocumentRecord(document_key="document-3", body={"value": 3}),
        DocumentRecord(document_key="document-1", body={"value": 1}),
    )
    assert runtime.namespaces == ["documents"]
    assert collection.find_calls == [
        (
            {"_id": {"$in": ["document-3", "document-2", "document-1"]}},
            {"_id": 1, "body": 1},
        )
    ]
    assert collection.cursor.lengths == [3]


def test_replace_uses_unordered_bulk_replace_upserts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, runtime, collection = _store()

    def replace_factory(
        query: dict[str, Any],
        replacement: dict[str, Any],
        *,
        upsert: bool,
    ) -> _Replace:
        return _Replace(query, replacement, upsert)

    monkeypatch.setattr(document_store_module, "ReplaceOne", replace_factory)
    batch = DocumentRecordBatch(
        namespace="documents",
        items=(
            DocumentRecord(document_key="document-1", body={"value": 1}),
            DocumentRecord(document_key="document-2", body=["two"]),
        ),
    )

    asyncio.run(store.replace_documents(batch))

    assert runtime.namespaces == ["documents"]
    assert collection.bulk_calls == [
        (
            [
                _Replace(
                    {"_id": "document-1"},
                    {"_id": "document-1", "body": {"value": 1}},
                    True,
                ),
                _Replace(
                    {"_id": "document-2"},
                    {"_id": "document-2", "body": ["two"]},
                    True,
                ),
            ],
            False,
        )
    ]


def test_delete_uses_one_in_query_and_is_idempotent() -> None:
    store, runtime, collection = _store()
    batch = DocumentKeyBatch(
        namespace="documents",
        document_keys=("document-1", "document-2"),
    )

    asyncio.run(store.delete_documents(batch))
    asyncio.run(store.delete_documents(batch))

    assert runtime.namespaces == ["documents", "documents"]
    assert collection.delete_calls == [
        {"_id": {"$in": ["document-1", "document-2"]}},
        {"_id": {"$in": ["document-1", "document-2"]}},
    ]


@pytest.mark.parametrize("operation", ("get", "replace", "delete"))
def test_pymongo_errors_map_to_stable_sanitized_error(operation: str) -> None:
    store, _, collection = _store()
    secret = "mongodb://user:very-secret@example.invalid/manju"
    driver_error = AutoReconnect(secret)
    keys = DocumentKeyBatch(namespace="documents", document_keys=("document-1",))
    records = DocumentRecordBatch(
        namespace="documents",
        items=(DocumentRecord(document_key="document-1", body={}),),
    )

    if operation == "get":
        collection.cursor = _FakeCursor(error=driver_error)
        call = store.get_documents(keys)
    elif operation == "replace":
        collection.bulk_error = driver_error
        call = store.replace_documents(records)
    else:
        collection.delete_error = driver_error
        call = store.delete_documents(keys)

    with pytest.raises(DocumentStoreUnavailable) as raised:
        asyncio.run(call)

    rendered_traceback = "".join(traceback.format_exception(raised.value))
    assert str(raised.value) == "document store is unavailable"
    assert "very-secret" not in str(raised.value)
    assert "very-secret" not in rendered_traceback
    assert raised.value.__cause__ is None


@pytest.mark.parametrize(
    "encoding_error",
    (
        InvalidDocument("invalid BSON containing very-secret-document-body"),
        InvalidStringData("invalid string data"),
        OverflowError("integer is too large"),
        UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed"),
    ),
    ids=("bson-document", "bson-string", "integer-overflow", "unicode"),
)
def test_replace_maps_residual_encoding_errors_to_stable_value_error(
    encoding_error: BaseException,
) -> None:
    store, _, collection = _store()
    collection.bulk_error = encoding_error
    records = DocumentRecordBatch(
        namespace="documents",
        items=(DocumentRecord(document_key="document-1", body={}),),
    )

    with pytest.raises(ValueError, match="cannot be encoded for storage") as raised:
        asyncio.run(store.replace_documents(records))

    rendered_traceback = "".join(traceback.format_exception(raised.value))
    assert type(raised.value) is ValueError
    assert str(encoding_error) not in rendered_traceback
    assert raised.value.__cause__ is None


@pytest.mark.parametrize("operation", ("get", "replace", "delete"))
def test_invalid_bson_responses_map_to_stable_sanitized_error(operation: str) -> None:
    store, _, collection = _store()
    driver_error = InvalidBSON("damaged response containing very-secret data")
    keys = DocumentKeyBatch(namespace="documents", document_keys=("document-1",))
    records = DocumentRecordBatch(
        namespace="documents",
        items=(DocumentRecord(document_key="document-1", body={}),),
    )

    if operation == "get":
        collection.cursor = _FakeCursor(error=driver_error)
        call = store.get_documents(keys)
    elif operation == "replace":
        collection.bulk_error = driver_error
        call = store.replace_documents(records)
    else:
        collection.delete_error = driver_error
        call = store.delete_documents(keys)

    with pytest.raises(DocumentStoreUnavailable) as raised:
        asyncio.run(call)

    rendered_traceback = "".join(traceback.format_exception(raised.value))
    assert str(raised.value) == "document store is unavailable"
    assert "very-secret" not in str(raised.value)
    assert "very-secret" not in rendered_traceback
    assert raised.value.__cause__ is None


@pytest.mark.parametrize(
    "stored_row",
    (
        {"_id": "document-1"},
        {"_id": 42, "body": {}},
        {"_id": "document-1", "body": b"not-json"},
    ),
    ids=("missing-body", "invalid-key", "invalid-body"),
)
def test_get_maps_damaged_stored_records_to_unavailable(
    stored_row: dict[str, Any],
) -> None:
    store, _, collection = _store()
    collection.cursor = _FakeCursor([stored_row])
    query = DocumentKeyBatch(
        namespace="documents",
        document_keys=("document-1",),
    )

    with pytest.raises(DocumentStoreUnavailable) as raised:
        asyncio.run(store.get_documents(query))

    assert str(raised.value) == "document store is unavailable"
