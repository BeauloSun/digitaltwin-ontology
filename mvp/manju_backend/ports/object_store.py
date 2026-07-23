"""Storage-neutral access to authoritative raw object bytes.

The Port deliberately models only stable object-storage behavior.  Document
parsing, chunks, summaries, and provider-specific bucket concepts remain outside
this contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import BinaryIO, Protocol

from .types import require_non_empty_string, require_non_negative_int

MAX_OBJECT_KEY_BYTES = 1024
MAX_OBJECT_SIZE_BYTES = 5 * 1024**4


class ObjectNotFound(LookupError):
    """Raised when a requested object key does not exist."""

    def __init__(self, key: str) -> None:
        _validate_object_key(key)
        self.key = key
        super().__init__(f"object not found: {key!r}")


class ObjectStoreUnavailable(RuntimeError):
    """Raised when object storage cannot complete a requested operation."""


@dataclass(frozen=True, slots=True)
class ObjectWrite:
    """Description of one bounded stream uploaded under an opaque object key."""

    key: str
    content_length: int
    content_type: str = "application/octet-stream"

    def __post_init__(self) -> None:
        _validate_object_key(self.key)
        _validate_content_length(self.content_length)
        require_non_empty_string(self.content_type, "content_type")


@dataclass(frozen=True, slots=True)
class ObjectSnapshot:
    """Stable metadata returned after an object read or write."""

    key: str
    content_length: int
    content_type: str
    etag: str

    def __post_init__(self) -> None:
        _validate_object_key(self.key)
        _validate_content_length(self.content_length)
        require_non_empty_string(self.content_type, "content_type")
        require_non_empty_string(self.etag, "etag")


class ObjectStore(Protocol):
    """Stream raw bytes without exposing an S3 or MinIO client."""

    async def put(self, request: ObjectWrite, source: BinaryIO) -> ObjectSnapshot: ...

    async def stat(self, key: str) -> ObjectSnapshot | None: ...

    async def download(self, key: str, destination: BinaryIO) -> ObjectSnapshot: ...

    async def remove(self, key: str) -> None: ...


def validate_object_key(value: str) -> None:
    """Validate the portable S3-compatible subset used by every adapter."""

    _validate_object_key(value)


def _validate_object_key(value: str) -> None:
    require_non_empty_string(value, "key")
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("key must be valid UTF-8") from error
    if len(encoded) > MAX_OBJECT_KEY_BYTES:
        raise ValueError(f"key must not exceed {MAX_OBJECT_KEY_BYTES} UTF-8 bytes")
    if any(segment in {".", ".."} for segment in value.split("/")):
        raise ValueError("key must not contain '.' or '..' path segments")


def _validate_content_length(value: int) -> None:
    require_non_negative_int(value, "content_length")
    if value > MAX_OBJECT_SIZE_BYTES:
        raise ValueError(f"content_length must not exceed {MAX_OBJECT_SIZE_BYTES} bytes")
