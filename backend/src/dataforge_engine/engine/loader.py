"""File loaders. All loaders return a polars.DataFrame."""

from __future__ import annotations

import io
from pathlib import Path

import polars as pl


SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".parquet", ".pq", ".xlsx", ".xls", ".json", ".ndjson"}


class UnsupportedFileTypeError(ValueError):
    """Raised when a file extension is not recognized."""


def detect_extension(name: str) -> str:
    return Path(name).suffix.lower()


def load_file(path_or_bytes: str | Path | bytes, name: str | None = None) -> pl.DataFrame:
    """Load a file into a polars DataFrame.

    Args:
        path_or_bytes: A filesystem path OR raw bytes payload.
        name: Filename hint, required when ``path_or_bytes`` is bytes.

    Returns:
        polars.DataFrame
    """
    if isinstance(path_or_bytes, (str, Path)):
        path = Path(path_or_bytes)
        ext = detect_extension(path.name)
        return _load_path(path, ext)

    if name is None:
        raise ValueError("`name` is required when loading from bytes")
    ext = detect_extension(name)
    return _load_bytes(path_or_bytes, ext)


def _load_path(path: Path, ext: str) -> pl.DataFrame:
    if ext == ".csv":
        return _read_csv_smart(path)
    if ext == ".tsv":
        return pl.read_csv(path, separator="\t")
    if ext in {".parquet", ".pq"}:
        return pl.read_parquet(path)
    if ext in {".xlsx", ".xls"}:
        return pl.read_excel(path)
    if ext == ".json":
        try:
            return pl.read_json(path)
        except Exception:
            return pl.read_ndjson(path)
    if ext == ".ndjson":
        return pl.read_ndjson(path)
    raise UnsupportedFileTypeError(f"Unsupported file type: {ext}")


def _load_bytes(data: bytes, ext: str) -> pl.DataFrame:
    buf = io.BytesIO(data)
    if ext == ".csv":
        return _read_csv_smart_bytes(data)
    if ext == ".tsv":
        return pl.read_csv(buf, separator="\t")
    if ext in {".parquet", ".pq"}:
        return pl.read_parquet(buf)
    if ext in {".xlsx", ".xls"}:
        return pl.read_excel(buf)
    if ext == ".json":
        try:
            return pl.read_json(buf)
        except Exception:
            buf.seek(0)
            return pl.read_ndjson(buf)
    if ext == ".ndjson":
        return pl.read_ndjson(buf)
    raise UnsupportedFileTypeError(f"Unsupported file type: {ext}")


def _read_csv_smart(path: Path) -> pl.DataFrame:
    """Try common delimiters; fall back to comma."""
    sample = path.read_bytes()[:8192]
    sep = _guess_separator(sample)
    return pl.read_csv(path, separator=sep, infer_schema_length=1000, ignore_errors=True)


def _read_csv_smart_bytes(data: bytes) -> pl.DataFrame:
    sep = _guess_separator(data[:8192])
    return pl.read_csv(io.BytesIO(data), separator=sep, infer_schema_length=1000, ignore_errors=True)


def _guess_separator(sample: bytes) -> str:
    candidates = [",", "\t", ";", "|"]
    try:
        text = sample.decode("utf-8", errors="ignore")
    except Exception:
        return ","
    first_line = text.splitlines()[0] if text else ""
    counts = {c: first_line.count(c) for c in candidates}
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] > 0 else ","
