from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest

from manju_backend.ports.document_store import (
    DocumentKeyBatch,
    DocumentRecord,
    DocumentRecordBatch,
)
from manju_database.config import MongoSettings
from manju_database.mongodb import MongoDocumentStore, MongoHealth, MongoRuntime

pytestmark = pytest.mark.skipif(
    not os.environ.get("MANJU_MONGODB_INTEGRATION_URI"),
    reason="set MANJU_MONGODB_INTEGRATION_URI to run against an isolated MongoDB",
)


def test_mongodb_runtime_ping_and_health() -> None:
    asyncio.run(_exercise_runtime())


def test_mongodb_document_store_round_trip() -> None:
    asyncio.run(_exercise_document_store())


async def _exercise_runtime() -> None:
    database = os.environ.get("MANJU_MONGODB_INTEGRATION_DATABASE", "manju")
    settings = MongoSettings(
        connection_name="integration_document",
        uri=os.environ["MANJU_MONGODB_INTEGRATION_URI"],
        database=database,
    )

    async with MongoRuntime(settings) as runtime:
        health = await runtime.health()

    assert health == MongoHealth(database=database, ok=1.0)


async def _exercise_document_store() -> None:
    database = os.environ.get("MANJU_MONGODB_INTEGRATION_DATABASE", "manju")
    settings = MongoSettings(
        connection_name="integration_document",
        uri=os.environ["MANJU_MONGODB_INTEGRATION_URI"],
        database=database,
    )
    first_key = f"integration-{uuid4()}"
    second_key = f"integration-{uuid4()}"
    missing_key = f"integration-{uuid4()}"
    keys = DocumentKeyBatch(
        namespace="manju_document_store_integration",
        document_keys=(second_key, missing_key, first_key),
    )
    stored_keys = DocumentKeyBatch(
        namespace=keys.namespace,
        document_keys=(first_key, second_key),
    )

    async with MongoRuntime(settings) as runtime:
        store = MongoDocumentStore(runtime)
        try:
            await store.replace_documents(
                DocumentRecordBatch(
                    namespace=keys.namespace,
                    items=(
                        DocumentRecord(first_key, {"order": 1}),
                        DocumentRecord(second_key, ["second", 2]),
                    ),
                )
            )
            records = await store.get_documents(keys)
            assert records == (
                DocumentRecord(second_key, ["second", 2]),
                DocumentRecord(first_key, {"order": 1}),
            )
        finally:
            await store.delete_documents(stored_keys)
            await store.delete_documents(stored_keys)

        assert await store.get_documents(stored_keys) == ()
