# DataForge

A desktop data-cleaning tool. Built as a small set of MVPs that share one
Python engine but explore different desktop UI stacks.

## Project layout

```
backend/        Shared Python engine: FastAPI + Polars
                Pluggable storage (local / S3 stub / Snowflake stub)
mvp-electron/   MVP 1: Electron 32 + React 18 + Vite + Tailwind  (built)
mvp-tauri/      MVP 2: Tauri 2 + React (deferred)
mvp-flutter/    MVP 3: Flutter Desktop  (deferred)
execution_prompt.md  Original spec
```

This session built the **backend** and the **Electron MVP** end-to-end.
Tauri and Flutter scaffolds are deferred to later sessions per project
priority.

## Quick start

### 1. Backend

```bash
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -e backend       # Windows
# source backend/.venv/bin/activate && pip install -e backend    # macOS/Linux

# generate sample data
backend/.venv/Scripts/python.exe backend/sample_data/generate.py

# smoke test
backend/.venv/Scripts/python.exe backend/tests/smoke_test.py
```

You normally don't need to run the backend manually — the Electron MVP
spawns it as a child process. To run it standalone:

```bash
backend/.venv/Scripts/python.exe -m uvicorn dataforge_engine.server:app \
    --port 8787
```

### 2. Electron MVP

```bash
cd mvp-electron
npm install
npm run dev:all       # spins up Vite + Electron together
```

See `mvp-electron/README.md` for details and packaging notes.

## Backend architecture

- `dataforge_engine.server` — FastAPI app, CORS for `localhost:*`, lifespan
  hook builds the configured `StorageBackend` and a `FileStore` facade.
- `dataforge_engine.engine.loader` — Auto-detects CSV / TSV / Parquet /
  Excel / JSON / NDJSON. Returns a `polars.DataFrame`. CSV uses a small
  delimiter sniffer.
- `dataforge_engine.engine.transforms` — Pure Polars functions:
  `fill_nulls`, `remove_duplicates`, `drop_columns`, `rename_columns`,
  `cast_types`, `filter_rows`, `sort`, `add_column`, `trim_whitespace`,
  `standardize_case`, plus `schema_summary` / `preview_rows` helpers.
- `dataforge_engine.routes.files` — Upload / list / preview / schema /
  download / delete.
- `dataforge_engine.routes.transforms` — One endpoint per transform; each
  loads the file via `FileStore`, applies the function, and writes the
  result back.
- `dataforge_engine.file_store.FileStore` — Glue between `StorageBackend`
  and Polars. Stores everything as Parquet under a UUID key, persists a
  small JSON index so the file list survives restarts.

### Storage abstraction

`storage/base.py` defines `StorageBackend` (`save`, `load`, `delete`,
`list_files`, `exists`, `local_path`). Three implementations:

- `LocalStorage` — fully implemented; default root `~/.dataforge/data/`,
  override with `DATAFORGE_LOCAL_ROOT`.
- `S3Storage` — stub. Constructor takes `bucket_name`, `prefix`, `region`;
  every method raises `NotImplementedError` with a hint pointing at the
  exact boto3 call to make.
- `SnowflakeStorage` — stub for stage-backed storage; same shape.

Switch backends with `DATAFORGE_STORAGE=local|s3|snowflake`.

## Notes & decisions

- Polars only — no Pandas anywhere.
- TypeScript strict mode is on for the Electron MVP.
- The Electron main process gates window creation on `/health`, so the UI
  never shows before the backend is reachable.
- Packaging (`pyinstaller`, `electron-builder`) is configured but not
  invoked in this session — see the per-MVP READMEs for the commands.
- Tauri and Flutter MVPs were intentionally deferred. Their folders should
  reuse `backend/` unchanged and ideally share the React component code with
  `mvp-electron/src/components`.
