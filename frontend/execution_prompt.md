# Claude Code Prompt — Data Cleaning Desktop Application (3 MVPs)

## Project Overview

Build three MVP variants of a **desktop data cleaning application** called **"DataForge"**. Each variant uses a different frontend framework but shares the same Python backend engine. The goal is to evaluate which desktop shell + UI framework combo feels best before committing to one.

The project root should contain:

```
dataforge/
├── backend/                  # Shared Python backend (used by all 3 MVPs)
│   ├── pyproject.toml
│   ├── src/
│   │   └── dataforge_engine/
│   │       ├── __init__.py
│   │       ├── server.py           # FastAPI server (entry point)
│   │       ├── routes/
│   │       │   ├── __init__.py
│   │       │   ├── files.py        # Upload, list, delete endpoints
│   │       │   └── transforms.py   # Data transformation endpoints
│   │       ├── engine/
│   │       │   ├── __init__.py
│   │       │   ├── loader.py       # File loading (CSV, Parquet, Excel, JSON)
│   │       │   └── transforms.py   # Polars-based transformations
│   │       └── storage/
│   │           ├── __init__.py
│   │           ├── base.py         # Abstract StorageBackend interface
│   │           ├── local.py        # LocalStorage implementation (functional)
│   │           ├── s3.py           # S3Storage stub/template
│   │           └── snowflake.py    # SnowflakeStorage stub/template
│   ├── tests/
│   │   └── ...
│   └── README.md
│
├── mvp-electron/             # MVP 1: Electron + React
│   ├── package.json
│   ├── electron/
│   │   ├── main.ts           # Electron main process
│   │   └── preload.ts
│   ├── src/                  # React app
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── services/         # API client calling backend
│   │   └── styles/
│   └── README.md
│
├── mvp-tauri/                # MVP 2: Tauri + React
│   ├── package.json
│   ├── src-tauri/
│   │   ├── Cargo.toml
│   │   ├── src/
│   │   │   ├── main.rs       # Tauri main, spawns Python sidecar
│   │   │   └── lib.rs
│   │   └── tauri.conf.json
│   ├── src/                  # React app (can share components with Electron)
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── services/         # API client + Tauri invoke wrappers
│   │   └── styles/
│   └── README.md
│
├── mvp-flutter/              # MVP 3: Flutter Desktop
│   ├── pubspec.yaml
│   ├── lib/
│   │   ├── main.dart
│   │   ├── screens/
│   │   ├── widgets/
│   │   ├── services/         # HTTP client calling backend
│   │   └── models/
│   └── README.md
│
└── README.md                 # Top-level overview, how to run each MVP
```

---

## 1. Shared Python Backend (`backend/`)

### Tech Stack
- **Python 3.11+**
- **FastAPI** with Uvicorn
- **Polars** for all data transformations
- **Pydantic** for request/response models

### Server (`server.py`)
- Run on `localhost:8787` by default
- CORS enabled for local dev (origins: `http://localhost:*`)
- Graceful shutdown handling
- Health check endpoint at `GET /health`

### Storage Abstraction (`storage/`)

```python
# base.py
from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO

class StorageBackend(ABC):
    """Abstract interface for file storage. Swap implementations
    to move from local dev to cloud without changing business logic."""

    @abstractmethod
    async def save(self, key: str, data: BinaryIO) -> str:
        """Save file, return storage key/path."""
        ...

    @abstractmethod
    async def load(self, key: str) -> bytes:
        """Load file by key, return bytes."""
        ...

    @abstractmethod
    async def delete(self, key: str) -> bool:
        """Delete file by key."""
        ...

    @abstractmethod
    async def list_files(self) -> list[dict]:
        """List all stored files with metadata (name, size, modified date)."""
        ...
```

```python
# local.py — FULLY IMPLEMENT THIS
class LocalStorage(StorageBackend):
    """Stores files in a local directory (default: ~/.dataforge/data/)"""
    # Full working implementation: save, load, delete, list_files
    # Create the directory if it doesn't exist
    # Return file metadata (name, size_bytes, modified_at, row_count preview)
```

```python
# s3.py — STUB TEMPLATE
class S3Storage(StorageBackend):
    """AWS S3 storage backend.

    Configuration:
        bucket_name: str
        prefix: str = "dataforge/"
        region: str = "us-east-1"

    Requires: boto3, aws credentials configured

    TODO:
        - Implement save() using s3.put_object()
        - Implement load() using s3.get_object()
        - Implement delete() using s3.delete_object()
        - Implement list_files() using s3.list_objects_v2()
        - Add multipart upload for large files
        - Add presigned URL generation for direct browser uploads
    """
    def __init__(self, bucket_name: str, prefix: str = "dataforge/", region: str = "us-east-1"):
        self.bucket_name = bucket_name
        self.prefix = prefix
        self.region = region
        # self.client = boto3.client("s3", region_name=region)

    # All methods raise NotImplementedError with helpful messages
```

```python
# snowflake.py — STUB TEMPLATE
class SnowflakeStorage(StorageBackend):
    """Snowflake Lakehouse storage backend.

    Configuration:
        account: str
        warehouse: str
        database: str
        schema: str
        stage: str = "@~"  # user stage

    Requires: snowflake-connector-python

    TODO:
        - Implement save() using PUT to stage
        - Implement load() using GET from stage
        - Implement delete() using REMOVE from stage
        - Implement list_files() using LIST @stage
        - Add support for external stages (S3-backed)
        - Add Iceberg table integration
    """
    # All methods raise NotImplementedError with helpful messages
```

### Storage Configuration
Use a simple config approach — environment variable or config file:
```python
# In server.py startup
STORAGE_BACKEND = os.getenv("DATAFORGE_STORAGE", "local")
# "local" -> LocalStorage()
# "s3" -> S3Storage(bucket=os.getenv("DATAFORGE_S3_BUCKET"))
# "snowflake" -> SnowflakeStorage(account=os.getenv("SNOWFLAKE_ACCOUNT"), ...)
```

### File Routes (`routes/files.py`)
- `POST /api/files/upload` — Upload CSV/Parquet/Excel/JSON file, store via StorageBackend, return file_id and preview (first 100 rows)
- `GET /api/files` — List uploaded files with metadata
- `GET /api/files/{file_id}/preview` — Return first N rows as JSON (with column types, null counts, unique counts)
- `GET /api/files/{file_id}/schema` — Return column names, dtypes, null counts, sample values
- `DELETE /api/files/{file_id}` — Delete file
- `GET /api/files/{file_id}/download` — Download the current (possibly transformed) file

### Transform Routes (`routes/transforms.py`)
- `POST /api/transform/fill-nulls` — Fill nulls with strategy (mean, median, mode, constant, forward-fill, backward-fill) per column
- `POST /api/transform/remove-duplicates` — Remove duplicate rows, optionally by subset of columns
- `POST /api/transform/drop-columns` — Drop specified columns
- `POST /api/transform/rename-columns` — Rename columns via mapping
- `POST /api/transform/cast-types` — Cast column types (string, int, float, date, bool)
- `POST /api/transform/filter-rows` — Filter rows by condition (equals, contains, greater than, less than, is null, is not null)
- `POST /api/transform/sort` — Sort by columns (asc/desc)
- `POST /api/transform/add-column` — Add computed column (expression-based)
- `POST /api/transform/trim-whitespace` — Trim whitespace from string columns
- `POST /api/transform/standardize-case` — Upper/lower/title case for string columns

Each transform endpoint should:
1. Accept `file_id` and transform-specific parameters
2. Load the file via StorageBackend
3. Apply the Polars transformation
4. Save the result back (overwrite or create new version)
5. Return updated preview + stats (row count before/after, columns affected)

### Transform Engine (`engine/transforms.py`)
All transformations use **Polars** (not Pandas). Each function should:
- Accept a `polars.DataFrame` and parameters
- Return a `polars.DataFrame`
- Be pure functions (no side effects)
- Include docstrings with parameter descriptions

### Loader (`engine/loader.py`)
- Auto-detect file type by extension
- CSV: handle common delimiters (comma, tab, semicolon, pipe), encoding detection
- Parquet: direct Polars read
- Excel: read first sheet by default, option to specify sheet
- JSON: handle records-oriented and columnar JSON
- Return a `polars.DataFrame` in all cases

---

## 2. MVP 1: Electron + React (`mvp-electron/`)

### Tech Stack
- **Electron** (latest stable)
- **React 18+** with TypeScript
- **Vite** as bundler
- **TanStack Table** for data grid
- **Tailwind CSS** for styling
- Communicates with backend via HTTP (`http://localhost:8787`)

### Electron Main Process (`electron/main.ts`)
- On app startup: spawn the Python backend as a child process (`uvicorn dataforge_engine.server:app --port 8787`)
- Wait for health check to pass before showing the window
- On app quit: gracefully shut down the Python process
- Set reasonable window defaults (1280x800, min 1024x600)
- Title bar: use custom frameless window with custom title bar for modern look

### Packaging
- Use **electron-builder** for packaging
- Windows: NSIS installer (.exe)
- macOS: DMG with drag-to-Applications
- Bundle the Python backend using **PyInstaller** (create a single executable from the FastAPI app) so users don't need Python installed
- In `electron-builder` config: include the PyInstalled binary as an extra resource

---

## 3. MVP 2: Tauri + React (`mvp-tauri/`)

### Tech Stack
- **Tauri v2** (latest stable)
- **React 18+** with TypeScript
- **Vite** as bundler
- **TanStack Table** for data grid
- **Tailwind CSS** for styling
- Communicates with backend via Tauri sidecar (Python) OR HTTP fallback

### Tauri Rust Side (`src-tauri/`)
- Configure Python backend as a **Tauri sidecar**
- In `tauri.conf.json`, register the PyInstalled backend binary as an external binary/sidecar
- On startup: launch the sidecar, wait for health check
- On quit: kill the sidecar
- Optionally define Tauri commands that proxy to the Python API (for tighter integration), or just call HTTP directly from the React frontend — implement both patterns and comment which is which

### Packaging
- Tauri's built-in bundler handles:
  - Windows: NSIS or MSI installer
  - macOS: .dmg / .app bundle
- Bundle the PyInstalled Python backend as an external sidecar binary in the Tauri bundle

---

## 4. MVP 3: Flutter Desktop (`mvp-flutter/`)

### Tech Stack
- **Flutter** (latest stable, desktop-enabled)
- **Dart**
- **dio** or **http** package for API calls
- **data_table_2** or **pluto_grid** for data grid
- Communicates with backend via HTTP (`http://localhost:8787`)

### Architecture
- Use a clean architecture pattern: screens → widgets → services → models
- `services/api_service.dart` — HTTP client wrapping all backend calls
- `services/process_manager.dart` — Spawns and manages the Python backend process on startup/shutdown
- `models/` — Dart data classes matching the API response shapes
- `screens/home_screen.dart` — Main screen with file list, upload, and data preview
- `screens/transform_screen.dart` — Transformation panel with options

### Packaging
- Windows: MSIX or use **Inno Setup** to create .exe installer
- macOS: Standard `.app` bundle, wrap in `.dmg` using `create-dmg`
- Bundle the PyInstalled Python backend alongside the Flutter app

---

## 5. UI/UX Design Specification (applies to ALL three MVPs)

### Design Language
Create a **refined, professional data-tool aesthetic** — think "Bloomberg Terminal meets modern design." Not generic Material/Bootstrap. The UI should feel like a premium desktop tool, not a web app.

### Layout (all three MVPs should implement this same layout concept)
```
┌─────────────────────────────────────────────────────────┐
│  ☰  DataForge                              ─  □  ✕    │  ← Custom title bar (dark)
├──────────┬──────────────────────────────────────────────┤
│          │                                              │
│  FILES   │   DATA PREVIEW                               │
│          │   ┌──────────────────────────────────────┐   │
│  📄 a.csv│   │  Col1  │ Col2   │ Col3  │ Col4  │   │   │
│  📄 b.csv│   │  val   │ val    │ NULL  │ val   │   │   │
│  📄 c.par│   │  val   │ val    │ val   │ NULL  │   │   │
│          │   │  ...   │ ...    │ ...   │ ...   │   │   │
│          │   └──────────────────────────────────────┘   │
│          │                                              │
│  [+] Add │   COLUMN STATS BAR                           │
│          │   ┌────┐ ┌────┐ ┌────┐ ┌────┐               │
│──────────│   │type│ │null│ │uniq│ │dist│  ← per column  │
│          │   └────┘ └────┘ └────┘ └────┘               │
│ TRANSFORMS   ──────────────────────────────────────────│
│          │                                              │
│ Fill Null│   TRANSFORM PANEL (slides up when active)    │
│ Rm Dupes │   ┌──────────────────────────────────────┐   │
│ Drop Cols│   │  Configure: Fill Nulls                │   │
│ Rename   │   │  Column: [dropdown]                   │   │
│ Cast Type│   │  Strategy: [mean|median|mode|const]   │   │
│ Filter   │   │  [Preview Changes]  [Apply]           │   │
│ Sort     │   └──────────────────────────────────────┘   │
│ Trim     │                                              │
│ Case     │   STATUS BAR: "42,831 rows × 12 cols | 3 nulls in Col3"
└──────────┴──────────────────────────────────────────────┘
```

### Theming
- Dark mode by default (with light mode toggle)
- Accent color: a distinctive teal/cyan (#0ACDCF) against dark charcoal (#1A1A2E)
- Null cells should be visually distinct — subtle red/amber tint or a placeholder badge
- Use monospace font for data cells, proportional font for UI chrome
- Smooth transitions when applying transforms (brief highlight on changed cells)

### Key Interactions
- **Drag-and-drop** file upload onto the main area
- **Click a column header** to see column stats popover (type, nulls, top values, distribution sparkline)
- **Right-click column header** for quick actions (rename, drop, cast type, sort)
- **Transform panel** slides in from the bottom/right when a transform is selected
- **Before/after preview** when configuring a transform — show a diff of what will change before applying
- **Undo** support — keep a transform history stack, allow stepping back
- **Status bar** at the bottom showing row count, column count, memory usage, active file

---

## 6. Development & Build Instructions

Each MVP folder should have its own README with:
1. Prerequisites (Node.js version, Rust toolchain for Tauri, Flutter SDK, Python 3.11+)
2. How to install dependencies
3. How to start the Python backend in dev mode
4. How to start the frontend in dev mode
5. How to build for production (create installer)
6. Known limitations of the MVP

The top-level README should:
1. Explain the project structure
2. Describe the three MVPs and their trade-offs
3. Provide a quick-start for each
4. Explain the shared backend architecture
5. Explain the storage abstraction and how to switch backends

---

## 7. Implementation Priority

Build in this order:
1. **Backend first** — get the FastAPI server running with all endpoints, LocalStorage, and Polars transforms. Test with curl/httpie.
2. **Electron MVP** — most familiar/documented stack, get the UI right here first.
3. **Tauri MVP** — port the React UI (share as much component code as possible), configure sidecar.
4. **Flutter MVP** — build from scratch in Dart, same layout and interactions.

---

## 8. Important Constraints

- **Do NOT use Pandas.** All data operations must use **Polars**.
- **Do NOT hardcode file paths.** Use the StorageBackend abstraction everywhere.
- **TypeScript strict mode** for all React code.
- **Type hints everywhere** in Python code.
- All API responses should include consistent error shapes: `{"error": "message", "detail": "..."}`.
- Handle large files gracefully — stream uploads, paginate previews (don't load 1M rows into the frontend).
- The frontend should poll/query the backend — no WebSocket needed for MVP (but note where WebSockets would be beneficial for future: progress bars on large transforms).
- Test files to include: generate a sample `test_data.csv` (1000 rows, 10 columns, with intentional nulls, duplicates, mixed types, whitespace issues) for testing all transforms.

---

## 9. Non-Goals for MVP (Explicitly Exclude)

- No user authentication
- No multi-user support
- No real-time collaboration
- No data pipeline/DAG builder
- No SQL query editor
- No chart/visualization features
- No plugin system
- No cloud storage implementation (just the stubs)
- No automated testing (but structure code to be testable)
