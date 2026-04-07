# DataForge Backend

Shared Python backend used by every DataForge MVP frontend. FastAPI + Polars,
no Pandas, with a swappable storage backend (`local`, `s3` stub, `snowflake`
stub).

## Prerequisites

- Python 3.11+ (tested on 3.13.7)

## Setup (dev)

```bash
# from the repo root
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -e backend     # Windows
# source backend/.venv/bin/activate && pip install -e backend  # macOS/Linux
```

## Run

```bash
backend/.venv/Scripts/python.exe -m uvicorn dataforge_engine.server:app \
    --port 8787 --host 127.0.0.1
```

Or via the console script:

```bash
backend/.venv/Scripts/dataforge-server.exe
```

Health check: `GET http://127.0.0.1:8787/health`.

## Storage backend selection

```bash
# Local (default): files saved under ~/.dataforge/data/
DATAFORGE_STORAGE=local

# S3 (stub): set bucket and credentials, then implement storage/s3.py
DATAFORGE_STORAGE=s3
DATAFORGE_S3_BUCKET=my-bucket
DATAFORGE_S3_PREFIX=dataforge/
DATAFORGE_S3_REGION=us-east-1

# Snowflake (stub): set account/credentials, then implement storage/snowflake.py
DATAFORGE_STORAGE=snowflake
SNOWFLAKE_ACCOUNT=...
SNOWFLAKE_WAREHOUSE=...
SNOWFLAKE_DATABASE=...
SNOWFLAKE_SCHEMA=...
```

`DATAFORGE_LOCAL_ROOT` overrides the local storage root (handy for tests).

## API surface

- `GET  /health`
- `POST /api/files/upload` — multipart upload (`file`)
- `GET  /api/files` — list files
- `GET  /api/files/{id}/preview?limit=&offset=`
- `GET  /api/files/{id}/schema`
- `DELETE /api/files/{id}`
- `GET  /api/files/{id}/download?fmt=csv|parquet|json`
- `POST /api/transform/fill-nulls`
- `POST /api/transform/remove-duplicates`
- `POST /api/transform/drop-columns`
- `POST /api/transform/rename-columns`
- `POST /api/transform/cast-types`
- `POST /api/transform/filter-rows`
- `POST /api/transform/sort`
- `POST /api/transform/add-column`
- `POST /api/transform/trim-whitespace`
- `POST /api/transform/standardize-case`

All transforms accept `{"file_id": "..."}` plus their parameters and return
`{"file": meta, "preview": [...], "schema": [...], "stats": {...}}`.

## Smoke test

```bash
backend/.venv/Scripts/python.exe backend/tests/smoke_test.py
```

Exercises upload, preview, dedup, fill-nulls, trim, case, filter, sort,
download, and delete via FastAPI's TestClient.

## Sample data

```bash
backend/.venv/Scripts/python.exe backend/sample_data/generate.py
```

Generates `backend/sample_data/test_data.csv` (1050 rows × 10 cols, with
intentional nulls, duplicates, mixed case, and whitespace).

## Packaging (deferred)

The `pyproject.toml` declares an optional `package` extra pulling in
`pyinstaller`. To produce a standalone binary later:

```bash
backend/.venv/Scripts/pip install -e "backend[package]"
backend/.venv/Scripts/pyinstaller --onefile \
    --name dataforge-server \
    backend/src/dataforge_engine/server.py
```

The Electron MVP's `electron-builder` config already references
`backend/dist/dataforge-server` as an `extraResource`.
