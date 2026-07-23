from __future__ import annotations

import pytest

from manju_backend.ports.object_store import (
    MAX_OBJECT_KEY_BYTES,
    MAX_OBJECT_SIZE_BYTES,
    ObjectNotFound,
    ObjectSnapshot,
    ObjectWrite,
    validate_object_key,
)


def test_object_write_accepts_empty_object_but_rejects_invalid_fields() -> None:
    assert ObjectWrite(key="raw/data.bin", content_length=0).content_type == (
        "application/octet-stream"
    )

    with pytest.raises(ValueError, match="key"):
        ObjectWrite(key=" ", content_length=1)
    with pytest.raises(ValueError, match="content_length"):
        ObjectWrite(key="raw/data.bin", content_length=-1)
    with pytest.raises(ValueError, match="content_length"):
        ObjectWrite(key="raw/data.bin", content_length=True)
    with pytest.raises(ValueError, match="content_type"):
        ObjectWrite(key="raw/data.bin", content_length=1, content_type="")


def test_object_snapshot_validates_stable_raw_metadata() -> None:
    snapshot = ObjectSnapshot(
        key="raw/data.bin",
        content_length=4,
        content_type="application/octet-stream",
        etag="abc123",
    )

    assert snapshot.key == "raw/data.bin"
    assert snapshot.content_length == 4
    assert snapshot.etag == "abc123"

    with pytest.raises(ValueError, match="etag"):
        ObjectSnapshot(
            key="raw/data.bin",
            content_length=4,
            content_type="application/octet-stream",
            etag=" ",
        )


def test_object_not_found_preserves_only_the_opaque_key() -> None:
    error = ObjectNotFound("raw/missing.bin")

    assert error.key == "raw/missing.bin"
    assert "raw/missing.bin" in str(error)


@pytest.mark.parametrize(
    "key",
    (
        ".",
        "..",
        "./raw/data.bin",
        "../raw/data.bin",
        "raw/./data.bin",
        "raw/../data.bin",
        "raw/data.bin/.",
        "raw/data.bin/..",
        "x" * (MAX_OBJECT_KEY_BYTES + 1),
        "\ud800",
    ),
)
def test_object_keys_reject_values_outside_the_portable_s3_subset(key: str) -> None:
    with pytest.raises(ValueError, match="key"):
        ObjectWrite(key=key, content_length=1)
    with pytest.raises(ValueError, match="key"):
        validate_object_key(key)


@pytest.mark.parametrize(
    "key",
    (
        ".hidden",
        "..hidden",
        "raw/.../data.bin",
        "raw/dot./data.bin",
        "raw/.dot/data.bin",
    ),
)
def test_object_keys_only_reject_complete_dot_path_segments(key: str) -> None:
    validate_object_key(key)
    assert ObjectWrite(key=key, content_length=1).key == key


def test_object_length_rejects_values_above_the_s3_portable_limit() -> None:
    assert (
        ObjectWrite(
            key="raw/data.bin",
            content_length=MAX_OBJECT_SIZE_BYTES,
        ).content_length
        == MAX_OBJECT_SIZE_BYTES
    )

    with pytest.raises(ValueError, match="content_length"):
        ObjectWrite(
            key="raw/data.bin",
            content_length=MAX_OBJECT_SIZE_BYTES + 1,
        )
    with pytest.raises(ValueError, match="content_length"):
        ObjectSnapshot(
            key="raw/data.bin",
            content_length=MAX_OBJECT_SIZE_BYTES + 1,
            content_type="application/octet-stream",
            etag="etag",
        )
