# Manju Frontend (MVP)

Digital twin, sphere and text exploration over the **Project → Topic → Entity** model,
plus ask-with-citations (simulated engine, honestly badged), a Model Studio
(create projects/topics/entities, connect/disconnect, governed connection types)
and a dataset onboarding wizard that writes through the real modeling API.
Design baseline: [`frontend_concepts.md`](./frontend_concepts.md) ·
Contract: the running backend's `/openapi.json` (see [`../backend_api.md`](../backend_api.md));
internal view-model shapes live in `src/api/types.ts`, the `/api/v1` client + adapters in `src/api/v1/`.

## Run

```bash
# everything (Docker storage, migrations, API :8000, workers, frontend :5173):
node mvp/start.mjs --seed        # --seed loads the demo dataset on first run

# frontend alone (expects the API on 127.0.0.1:8000):
cd mvp/frontend && npm install && npm run dev   # :5173, proxies /api/v1 + /health → :8000
```

Raw assets (`download/`, pruned to what's used + licenses) and the optimized output
(`public/models/`) are both in git, so a fresh clone runs immediately. Run
`npm run assets:prepare` only after changing files in `download/` or `asset/`
(then bump `MODEL_VERSION` in `src/views/twin/objects.tsx`).

For a non-proxy deployment set `VITE_API_BASE_URL` (the backend would then need
CORS, which the loopback MVP deliberately does not enable).

### Data layer

All reads/writes go to the real backend (`/api/v1`). Workspace-level graphs,
degree ("salience") ranking, membership marking and topic aggregation are
composed client-side by `src/api/v1/graphStore.ts` from bounded one-hop
domain-graph reads — fine at demo scale; `../integration_analysis.md` §6 keeps
the server-side workspace-graph read as the backend team's backlog for real
scale. Deferred backend capabilities stay honestly gated: Ask answers are
labeled SIMULATED, per-property provenance chips and Document/Object onboarding
wait for the ingestion track.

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
├── api/          # façade (client.ts) + adapters + internal shapes; v1/ holds the
│                 # real /api/v1 client, graph store, view resolver, capabilities
├── state/        # zustand store (selection, project scope, top-N, panels)
├── views/        # twin/ sphere/ explorer/
├── panels/       # ResourcePanel (View renderer), AskDock
├── studio/       # ConnectComposer, ConnectionTypeCreator, PropertyEditor, NewProjectModal
├── onboarding/   # dataset wizard (CSV → real template + topic + entities)
├── startup/      # boot animation (every fresh load; click skips; ?intro=hold pins it)
└── three/        # ManualResizeObserver polyfill, dev frame-advance hook
```

## Dev notes

- `three/manualResize.ts`: some embedded webviews never fire ResizeObserver; the
  polyfill measures immediately and re-checks on an interval — passed to `<Canvas resize>`.
- `three/devAdvance.ts` (dev builds only): `window.__advance(n)` steps r3f frames when
  requestAnimationFrame is suspended (embedded webviews); TwinView/SphereView also
  expose `__twinControls` / `__sphereThree`.
- Model URLs carry a `?v` cache-buster (`MODEL_VERSION` in `src/views/twin/objects.tsx`);
  bump it after re-running the asset pipeline.
- `download/` (raw assets) and `public/models/` (optimized output) are committed;
  licensing is tracked in [`ATTRIBUTIONS.md`](./ATTRIBUTIONS.md).
