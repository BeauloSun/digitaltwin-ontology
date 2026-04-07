# DataForge — Electron + React MVP

Desktop shell built with **Electron 32**, **React 18**, **Vite 5**,
**TanStack Table**, and **Tailwind CSS**. Talks to the shared FastAPI engine
in `../backend/`.

## Prerequisites

- Node.js 18+ (tested with v24.11.1)
- The backend venv set up (see `../backend/README.md`)

## Install

```bash
cd mvp-electron
npm install
```

## Develop

In one terminal:

```bash
npm run dev          # vite dev server on http://localhost:5173
```

In another:

```bash
npm run dev:electron # builds main process, launches Electron
```

Or run both at once:

```bash
npm run dev:all
```

The Electron main process spawns the Python backend itself using
`backend/.venv/Scripts/python.exe -m uvicorn dataforge_engine.server:app
--port 8787` and waits for the `/health` endpoint before showing the window.
You do **not** need to start the backend manually in dev.

## Build (web + main)

```bash
npm run build
```

Outputs `dist/` (renderer bundle) and `dist-electron/` (compiled Electron
main + preload). No installer is produced — see the next section for that.

## Package (deferred)

`electron-builder` is configured in `package.json`. Producing an installer
requires the PyInstalled backend binary at `../backend/dist/dataforge-server`
to exist (see backend README). When ready:

```bash
npm run package:win   # NSIS installer (Windows)
npm run package:mac   # DMG (macOS)
```

## Project layout

```
electron/
  main.ts        custom title-bar window, spawns backend, /health gate
  preload.ts     contextBridge: exposes window.dataforge.{backendUrl,window}
src/
  App.tsx        layout + drag/drop + state
  components/    TitleBar, Sidebar, DataGrid, TransformPanel, StatusBar
  services/api.ts  typed fetch client for the backend
  hooks/useBackendHealth.ts  polling health probe
  styles/index.css  Tailwind base + scrollbar / cell tokens
```

## Known limitations

- No undo stack yet (transforms are applied in place server-side).
- The "add column" expression builder isn't surfaced in the UI yet (the
  backend endpoint exists).
- Custom title-bar window controls only render when running inside Electron;
  in `vite dev` they're hidden.
- Large files: backend pages 200 rows for the preview only; exporting the
  full file uses `GET /api/files/{id}/download`.
