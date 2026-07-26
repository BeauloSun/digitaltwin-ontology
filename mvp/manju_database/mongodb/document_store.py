"""MongoDB implementation of the model-neutral DocumentStore port."""

from __future__ import annotations

from typing import Any

from bson.errors import InvalidBSON, InvalidDocument, InvalidStringData
from pymongo import ReplaceOne
from pymongo.errors import PyMongoError

from manju_backend.ports.document_store import (
    DocumentKeyBatch,
    DocumentRecord,
    DocumentRecordBatch,
    DocumentStore,
    DocumentStoreUnavailable,
)

from .runtime import MongoRuntime


class MongoDocumentStore(DocumentStore):
    """Store opaque JSON bodies without introducing document-domain semantics."""

    def __init__(self, runtime: MongoRuntime) -> None:
        self._runtime = runtime

    async def get_documents(
        self,
        query: DocumentKeyBatch,
    ) -> tuple[DocumentRecord, ...]:
        collection = self._runtime.collection(query.namespace)
        try:
            cursor = collection.find(
                {"_id": {"$in": list(query.document_keys)}},
                {"_id": 1, "body": 1},
            )
            rows = await cursor.to_list(length=len(query.document_keys))
        except (InvalidBSON, PyMongoError):
            raise _unavailable() from None

        try:
            records_by_key: dict[str, DocumentRecord] = {}
            for row in rows:
                document = _record(row)
                records_by_key[document.document_key] = document
        except (KeyError, TypeError, ValueError):
            raise _unavailable() from None
        return tuple(
            records_by_key[document_key]
            for document_key in query.document_keys
            if document_key in records_by_key
        )

    async def replace_documents(self, batch: DocumentRecordBatch) -> None:
        collection = self._runtime.collection(batch.namespace)
        operations = [
            ReplaceOne(
                {"_id": item.document_key},
                {
                    "_id": item.document_key,
                    "body": item.body,
                },
                upsert=True,
            )
            for item in batch.items
        ]
        try:
            await collection.bulk_write(operations, ordered=False)
        except (InvalidDocument, InvalidStringData, OverflowError, UnicodeEncodeError):
            raise _invalid_document() from None
        except (InvalidBSON, PyMongoError):
            raise _unavailable() from None

    async def delete_documents(self, batch: DocumentKeyBatch) -> None:
        collection = self._runtime.collection(batch.namespace)
        try:
            await collection.delete_many(
                {"_id": {"$in": list(batch.document_keys)}},
            )
        except (InvalidBSON, PyMongoError):
            raise _unavailable() from None


def _record(value: dict[str, Any]) -> DocumentRecord:
    return DocumentRecord(
        document_key=value["_id"],
        body=value["body"],
    )


def _unavailable() -> DocumentStoreUnavailable:
    return DocumentStoreUnavailable("document store is unavailable")


def _invalid_document() -> ValueError:
    return ValueError("document batch cannot be encoded for storage")
