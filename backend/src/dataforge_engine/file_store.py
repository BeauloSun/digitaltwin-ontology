"""Glue between StorageBackend and the polars engine.

Files are stored as parquet under a UUID-based key. The original filename is
preserved in a tiny in-memory index (also persisted on disk as JSON for
restart durability when using LocalStorage).
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from .engine import loader
from .storage.base import StorageBackend
from .storage.local import LocalStorage


_INDEX_KEY = "_index.json"


class FileStore:
    """High-level facade: upload, list, load DataFrames, save DataFrames."""

    def __init__(self, backend: StorageBackend) -> None:
        self.backend = backend
        self._index: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # Index persistence (best-effort)
    # ------------------------------------------------------------------
    async def load_index(self) -> None:
        try:
            raw = await self.backend.load(_INDEX_KEY)
            self._index = json.loads(raw.decode("utf-8"))
        except FileNotFoundError:
            self._index = {}
        except NotImplementedError:
            self._index = {}

    async def _save_index(self) -> None:
        payload = json.dumps(self._index, indent=2).encode("utf-8")
        if isinstance(self.backend, LocalStorage):
            await self.backend.save_bytes(_INDEX_KEY, payload)
        else:
            try:
                await self.backend.save(_INDEX_KEY, io.BytesIO(payload))
            except NotImplementedError:
                pass

    # ------------------------------------------------------------------
    # Upload / list / delete
    # ------------------------------------------------------------------
    async def upload(self, original_name: str, data: bytes) -> dict:
        df = loader.load_file(data, name=original_name)
        file_id = uuid.uuid4().hex
        key = f"{file_id}.parquet"
        buf = io.BytesIO()
        df.write_parquet(buf)
        buf.seek(0)
        if isinstance(self.backend, LocalStorage):
            await self.backend.save_bytes(key, buf.getvalue())
        else:
            await self.backend.save(key, buf)

        meta = {
            "file_id": file_id,
            "key": key,
            "original_name": original_name,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "row_count": df.height,
            "column_count": df.width,
            "size_bytes": len(data),
        }
        self._index[file_id] = meta
        await self._save_index()
        return meta

    async def list(self) -> list[dict]:
        return list(self._index.values())

    async def get_meta(self, file_id: str) -> dict:
        if file_id not in self._index:
            raise KeyError(file_id)
        return self._index[file_id]

    async def delete(self, file_id: str) -> bool:
        meta = self._index.pop(file_id, None)
        if meta is None:
            return False
        await self.backend.delete(meta["key"])
        await self._save_index()
        return True

    async def load_df(self, file_id: str) -> pl.DataFrame:
        meta = await self.get_meta(file_id)
        local = self.backend.local_path(meta["key"])
        if local and Path(local).exists():
            return pl.read_parquet(local)
        data = await self.backend.load(meta["key"])
        return pl.read_parquet(io.BytesIO(data))

    async def save_df(self, file_id: str, df: pl.DataFrame) -> dict:
        meta = await self.get_meta(file_id)
        buf = io.BytesIO()
        df.write_parquet(buf)
        if isinstance(self.backend, LocalStorage):
            await self.backend.save_bytes(meta["key"], buf.getvalue())
        else:
            buf.seek(0)
            await self.backend.save(meta["key"], buf)
        meta["row_count"] = df.height
        meta["column_count"] = df.width
        meta["size_bytes"] = buf.tell()
        meta["modified_at"] = datetime.now(timezone.utc).isoformat()
        self._index[file_id] = meta
        await self._save_index()
        return meta
