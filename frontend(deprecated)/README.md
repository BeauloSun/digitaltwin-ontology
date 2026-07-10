# Manju Frontend (legacy experiment)

> **Status: 🗄️ legacy.** This standalone React UI (landing / auth / workspace / canvas) predates
> the canonical POC and is superseded by [`poc/`](../poc/README.md). Kept for reference; not
> part of the current demo. See the root [README](../README.md) for the canonical direction.

A React frontend built with Vite, React 18, and vanilla CSS.

## Getting started

```bash
npm install
npm run dev     # http://localhost:5173 (conflicts with poc/ — run one at a time)
```

| Command           | Description                           |
| ----------------- | ------------------------------------- |
| `npm run dev`     | Start the Vite dev server with HMR    |
| `npm run build`   | Produce an optimized production build |
| `npm run preview` | Serve the production build locally    |
| `npm run lint`    | Lint JS/JSX sources with ESLint       |

## Layout

```
src/
  main.jsx            React bootstrap
  App.jsx             Route/state shell (landing / auth / workspace)
  styles/index.css    Design tokens + global styles
  data/catalog.js     Static catalog: sources, agents, type metadata
  pages/              Landing, Auth, Workspace, Canvas
```
