"""Abstract storage backend interface.

Implementations live alongside this module (LocalStorage, S3Storage,
SnowflakeStorage). Swap implementations to move from local dev to cloud
without changing business logic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import BinaryIO


@dataclass
class StoredFile:
    """Metadata describing a stored file."""

    file_id: str
    name: str
    size_bytes: int
    modified_at: datetime
    row_count: int | None = None
    column_count: int | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["modified_at"] = self.modified_at.isoformat()
        return d


class StorageBackend(ABC):
    """Abstract interface for file storage."""

    @abstractmethod
    async def save(self, key: str, data: BinaryIO) -> str:
        """Save file, return storage key/path."""

    @abstractmethod
    async def load(self, key: str) -> bytes:
        """Load file by key, return bytes."""

    @abstractmethod
    async def delete(self, key: str) -> bool:
        """Delete file by key."""

    @abstractmethod
    async def list_files(self) -> list[dict]:
        """List all stored files with metadata (name, size, modified date)."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Check whether a key exists in the backend."""

    @abstractmethod
    def local_path(self, key: str) -> str | None:
        """Return a local filesystem path for the key, if available.

        Local backends return a real path; remote backends may return None
        and require callers to use ``load()`` to materialize bytes.
        """
