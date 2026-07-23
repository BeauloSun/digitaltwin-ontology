from __future__ import annotations

from datetime import UTC, datetime

import pytest
from bson import ObjectId

from manju_backend.ports.document_store import (
    MAX_DOCUMENT_BATCH,
    DocumentKeyBatch,
    DocumentRecord,
    DocumentRecordBatch,
)


def test_document_record_accepts_and_copies_nested_json() -> None:
    body = {
        "title": "example",
        "active": True,
        "count": 3,
        "score": 2.5,
        "missing": None,
        "items": [{"name": "first"}, 2, False],
    }

    record = DocumentRecord(document_key="document-1", body=body)
    body["title"] = "changed"
    body["items"][0]["name"] = "changed"

    assert record.body == {
        "title": "example",
        "active": True,
        "count": 3,
        "score": 2.5,
        "missing": None,
        "items": [{"name": "first"}, 2, False],
    }


def test_document_record_accepts_signed_64_bit_limits_and_unicode_scalars() -> None:
    record = DocumentRecord(
        document_key="document-😀",
        body={
            "minimum": -(1 << 63),
            "maximum": (1 << 63) - 1,
            "emoji": "😀",
            "null-character-value": "before\x00after",
        },
    )

    assert record.body == {
        "minimum": -(1 << 63),
        "maximum": (1 << 63) - 1,
        "emoji": "😀",
        "null-character-value": "before\x00after",
    }


@pytest.mark.parametrize(
    "body",
    (
        b"bytes",
        datetime(2026, 1, 1, tzinfo=UTC),
        ObjectId(),
        (1, 2),
        {1: "non-string key"},
        {"value": float("nan")},
        {"value": float("inf")},
        {"value": float("-inf")},
    ),
)
def test_document_record_rejects_non_json_values(body: object) -> None:
    with pytest.raises(ValueError, match="body"):
        DocumentRecord(document_key="document-1", body=body)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "body",
    (
        1 << 63,
        -(1 << 63) - 1,
        {"bad\x00key": "value"},
        "\ud800",
        {"\udfff": "value"},
    ),
)
def test_document_record_rejects_non_portable_json(body: object) -> None:
    with pytest.raises(ValueError, match="body"):
        DocumentRecord(document_key="document-1", body=body)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("document_key", "namespace"),
    (
        ("\ud800", "documents"),
        ("document-1", "\udfff"),
    ),
)
def test_document_batches_reject_surrogates_in_addressing_strings(
    document_key: str,
    namespace: str,
) -> None:
    with pytest.raises(ValueError, match="surrogate"):
        DocumentKeyBatch(namespace=namespace, document_keys=(document_key,))


def test_document_record_rejects_surrogate_document_key() -> None:
    with pytest.raises(ValueError, match="surrogate"):
        DocumentRecord(document_key="\ud800", body={})


def test_document_record_rejects_recursive_containers() -> None:
    body: list[object] = []
    body.append(body)

    with pytest.raises(ValueError, match="recursive"):
        DocumentRecord(document_key="document-1", body=body)  # type: ignore[arg-type]


def test_key_batch_preserves_order_and_accepts_limit() -> None:
    keys = tuple(f"document-{index}" for index in range(MAX_DOCUMENT_BATCH))

    batch = DocumentKeyBatch(namespace="documents", document_keys=keys)

    assert batch.document_keys == keys


def test_batches_reject_empty_oversized_and_duplicate_values() -> None:
    with pytest.raises(ValueError, match="non-empty tuple"):
        DocumentKeyBatch(namespace="documents", document_keys=())
    with pytest.raises(ValueError, match="more than 500"):
        DocumentKeyBatch(
            namespace="documents",
            document_keys=tuple(f"document-{index}" for index in range(501)),
        )
    with pytest.raises(ValueError, match="duplicates"):
        DocumentKeyBatch(
            namespace="documents",
            document_keys=("document-1", "document-1"),
        )

    first = DocumentRecord(document_key="document-1", body={})
    second = DocumentRecord(document_key="document-1", body={"replacement": True})
    with pytest.raises(ValueError, match="duplicate document keys"):
        DocumentRecordBatch(namespace="documents", items=(first, second))


@pytest.mark.parametrize(
    "namespace",
    (
        "",
        " ",
        " documents",
        "documents ",
        ".documents",
        "documents.",
        "documents..revisions",
        "document$chunks",
        "system.profile",
        "documents\x00archive",
    ),
)
def test_batches_reject_invalid_namespaces(namespace: str) -> None:
    with pytest.raises(ValueError, match="namespace"):
        DocumentKeyBatch(namespace=namespace, document_keys=("document-1",))


def test_batches_accept_portable_dotted_namespaces() -> None:
    batch = DocumentKeyBatch(
        namespace="documents.revisions",
        document_keys=("document-1",),
    )

    assert batch.namespace == "documents.revisions"


def test_record_batch_requires_records() -> None:
    with pytest.raises(ValueError, match="DocumentRecord"):
        DocumentRecordBatch(
            namespace="documents",
            items=(object(),),  # type: ignore[arg-type]
        )
