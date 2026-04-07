"""Local filesystem storage backend."""

from __future__ import annotations

import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from .base import StorageBackend, StoredFile


def _default_root() -> Path:
    env = os.getenv("DATAFORGE_LOCAL_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return Path.home() / ".dataforge" / "data"


class LocalStorage(StorageBackend):
    """Stores files in a local directory (default: ~/.dataforge/data/)."""

    def __init__(self, root: Path | str | None = None) -> None:
        self.root: Path = Path(root).expanduser().resolve() if root else _default_root()
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Path helpers
    # ------------------------------------------------------------------
    def _path(self, key: str) -> Path:
        # Prevent directory traversal: resolve and ensure inside root.
        candidate = (self.root / key).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"Invalid storage key: {key!r}") from exc
        return candidate

    def local_path(self, key: str) -> str | None:
        return str(self._path(key))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    async def save(self, key: str, data: BinaryIO) -> str:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as f:
            shutil.copyfileobj(data, f)
        return str(target)

    async def save_bytes(self, key: str, data: bytes) -> str:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)

    async def load(self, key: str) -> bytes:
        path = self._path(key)
        if not path.exists():
            raise FileNotFoundError(f"No such key: {key}")
        return path.read_bytes()

    async def delete(self, key: str) -> bool:
        path = self._path(key)
        if not path.exists():
            return False
        path.unlink()
        return True

    async def exists(self, key: str) -> bool:
        return self._path(key).exists()

    async def list_files(self) -> list[dict]:
        results: list[dict] = []
        for entry in sorted(self.root.iterdir()):
            if not entry.is_file():
                continue
            stat = entry.stat()
            sf = StoredFile(
                file_id=entry.name,
                name=entry.name,
                size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
            )
            results.append(sf.to_dict())
        return results
