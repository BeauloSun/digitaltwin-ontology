# Manju Frontend (MVP)

Digital twin, sphere and text exploration over the **Project → Topic → Entity** model,
plus ask-with-citations, a candidate inbox, and a dataset onboarding wizard.
Design baseline: [`frontend_concepts.md`](./frontend_concepts.md) ·
Contract: [`../mock_backend/openapi.yaml`](../mock_backend/openapi.yaml).

## Run

```bash
# 1. mock backend (terminal A)
cd mvp/mock_backend && npm install && npm start          # :4000

# 2. frontend (terminal B) — models are committed, no asset step needed
cd mvp/frontend && npm install && npm run dev            # :5173, proxies /api → :4000
```

Raw assets (`download/`, pruned to what's used + licenses) and the optimized output
(`public/models/`) are both in git, so a fresh clone runs immediately. Run
`npm run assets:prepare` only after changing files in `download/` or `asset/`
(then bump `MODEL_VERSION` in `src/views/twin/objects.tsx`).

To use a real backend instead of the mock: set `VITE_API_BASE_URL` (see
[`../mock_backend/BACKEND_INTEGRATION.md`](../mock_backend/BACKEND_INTEGRATION.md)).

## Views

- **Digital Twin** (`/twin`) — three.js cement plant. Every object/zone binds to a
  `resource_id`; projects are highlight overlays with animated connection pulses.
  Scene layout: `src/views/twin/sceneConfig.ts` (presentation data, not an API concern).
- **Sphere** (`/sphere`) — galaxy of projects → topic nodes with aggregated connection
  arcs → top-N entity constellation (adjustable N + search). Clicking a sphere plays a
  camera dive into the next layer ("Back" reverses it); left-drag rotates, right-drag
  pans, scroll zooms, and auto-rotate is toggleable.
- **Explorer** (`/explorer`) — leveled lists with search/pagination.
- Shared selection: all views select the same resource (`?selected=` deep link); the
  right panel renders every resource through its backend-resolved **View Definition**.
- **View transitions**: switching Twin/Sphere/Explorer plays a sci-fi "materialize
  curtain" — a particle front sweeps across (direction follows nav order), the route
  swaps behind full cover (inside `startTransition`), and the veil holds until the
  incoming view fires `signalViewReady()` (3D views: first rendered frame with no
  pending loads, via `src/three/ReadyBeacon.tsx`) before receding — so heavy scenes
  build behind the cover instead of freezing the unveil. If the hold outlasts the
  sweep, a CSS-compositor loading cluster (floating particles + "MATERIALIZING")
  appears and keeps animating even while the main thread is busy. Capped at 2.5s;
  honors `prefers-reduced-motion`; wall-clock fallbacks guarantee arrival
  (`src/transition/ViewTransition.tsx`).
- **Dark mode**: the 🌙/☀️ topbar toggle flips the whole UI via CSS design tokens
  (`:root[data-theme="dark"]`), persists to `localStorage` (`manju-theme`), defaults to
  the OS preference, and switches the twin between daylight and an **evening scene** —
  street lamps and floodlight masts (always present as scene furniture) switch on with
  warm light pools over the roads and work areas.
- **Company logo**: `asset/company_logo.png` is squared/trimmed by the asset pipeline
  into `public/company_logo.png` and used as the favicon and topbar mark.

## Structure

```text
src/
├── api/          # typed client + contract types
├── state/        # zustand store (selection, project scope, top-N, panels)
├── views/        # twin/ sphere/ explorer/
├── panels/       # ResourcePanel (View renderer), AskDock, InboxDrawer
├── onboarding/   # dataset wizard (sql | document | object, single + batch)
├── startup/      # boot animation (every fresh load; click skips; ?intro=hold pins it)
└── three/        # ManualResizeObserver polyfill, dev frame-advance hook
```

## Dev notes

- `three/manualResize.ts`: some embedded webviews never fire ResizeObserver; the
  polyfill measures immediately and re-checks on an interval — passed to `<Canvas resize>`.
- `three/devAdvance.ts` (dev builds only): `window.__advance(n)` steps r3f frames when
  requestAnimationFrame is suspended; TwinView/SphereView also expose `__twinControls`
  / `__sphereThree`. Paired with the mock's `POST /api/debug/frame` for visual checks.
- Model URLs carry a `?v` cache-buster (`MODEL_VERSION` in `src/views/twin/objects.tsx`);
  bump it after re-running the asset pipeline.
- `download/` (raw assets) and `public/models/` (optimized output) are committed;
  licensing is tracked in [`ATTRIBUTIONS.md`](./ATTRIBUTIONS.md).
