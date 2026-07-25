# Manju Frontend Conceptual Baseline (MVP)

> Status: MVP frontend design baseline (v0.2) — implemented; asset table updated to match the built scene
> Last updated: 2026-07-18
> Product design source: [`mvp/README.md`](../README.md)
> Backend conceptual baseline: [`mvp/backend_concepts.md`](../backend_concepts.md)

## 1. Scope

This milestone delivers a **frontend-only** MVP: a TypeScript web application that demonstrates the full Manju exploration and onboarding experience against a **simple, replaceable mock backend**. No real ingestion, retrieval, or AI runs in this milestone. The mock exists solely to exercise every frontend feature over HTTP; the API contract it serves is the deliverable the real Python backend team builds against (see §6).

In scope:

- Three exploration views over the same data: **Digital Twin** (three.js), **Sphere**, **Text Explorer**.
- **Ask panel** that currently behaves as retrieval-shaped search, wire-compatible with the future AI loop.
- **Candidate inbox** for confirming/rejecting AI-proposed Connections (mock-authored candidates).
- **Dataset onboarding wizard** — single or batch, three storage kinds (SQL / Document / Object), UI-complete, committing into mock state.
- **Startup animation** — on every fresh load: glowing-ring reveal into the "Manju" wordmark, then "Welcome to &lt;your company&gt;'s management portal"; pure CSS/SVG, click-to-skip, `?intro=hold` keeps it up for design review.
- Mock backend + OpenAPI contract + backend integration documentation.

Deferred: relationship-authoring screen, storage router (backend team's scope), authentication/RBAC, real AI/GraphRAG loop, Action/Calculation surfaces.

## 2. Core Model in the UI

The frontend presents the backend's Domain model (`Project`, `Topic`, `Entity`) plus `Connection` and `View`. Definitions other than View are not surfaced in this milestone.

| Concept | UI interpretation |
| --- | --- |
| `Project` | A business context: the first-level navigation object in all three views. Projects are **overlays/contexts**, not containers — the same Topic/Entity can serve several Projects. |
| `Topic` | A conceptual group backed by one or more **source datasets** (e.g., Employees = salary table + id→name mapping). Second navigation level. Topic detail lists its sources, template kind, and entity count. |
| `Entity` | One business identity (one employee, one kiln, one truck). Its detail card is the **join across the Topic's datasets**: each property displays per-property provenance (which dataset/record it came from). Third navigation level and the primary click target everywhere. |
| `Connection` | Typed relationship between Domains (`(source, connection_type, target)`), rendered as graph edges (sphere), flow lines/highlights (twin), and "related resources" lists (explorer/entity card). |
| `View` | A JSON View Definition resolved per resource; the frontend ships a **View Renderer** for default `detail` / `table` / `form` views so panels are contract-driven rather than hard-coded. |

Identity rule carried over from the backend baseline: every object is addressed by a single global `resource_id` + `resource_type`. All three views share one selection state (`selected resource_id`), so switching views preserves what you are looking at.

## 3. The Three Views

### 3.1 Digital Twin (flagship)

A bright, daylight three.js scene of **Mock Cement Factory** — a stylized cement factory campus.

**Binding model** (the conceptual glue):

- Every clickable mesh/group binds to exactly **one Entity** (`userData.resource_id`): Kiln Line 2, Silo A, Office Block, Canteen, Truck TRK-118, Sensor Mast 07…
- **Zones** (ground areas) bind to **Topics**: clicking the parking lot selects the Vehicles topic; the office block area links Employees.
- **Projects are overlays**: a project selector highlights connected objects and dims the rest. "IoT Monitoring & Alerts" lights sensor masts + monitored machines and animates telemetry pulses along connection lines; "Plant Operations · BAU" lights the production chain.
- Interactions: hover = outline + name tooltip; click = camera fly-to + right-side resource panel (View-rendered); breadcrumb chip shows Project ▸ Topic ▸ Entity.

**Scene plan and asset usage** (assets from `mvp/frontend/download/`, prepared via the asset pipeline in §8):

| Scene element | Source (as built) |
| --- | --- |
| Rotary kilns (hero centerpieces) | **Procedural** — inclined tube, riding rings, piers, glowing hot zone. (The downloaded "rotary kiln" GLB turned out to be a mislabeled brick kit.) |
| Cement silos / silo bank | **Procedural** cylinders + twin-battery with gallery. (The tank-set GLB is a photogrammetry scan with baked-in ground — dropped.) |
| Quarry: excavators, rock piles, conveyors | `excavator.glb` (optimized 34→7 MB) + procedural rocks + Kenney conveyors |
| Campus buildings: office, mill hall, packing house, warehouse, canteen, QC lab, workshop, gate house, chimneys, water tank | Kenney **City Kit Industrial** (GLB, CC0). (The corporate-office GLB is a glass high-rise — dropped.) |
| Production-line detail: mill machines, packer robot arms, conveyors | Kenney **Factory Kit 3.0** (GLB, CC0) |
| Trucks / forklifts | `volvo truck.glb`, `forklift_with_rig.glb` (optimized) |
| Parking-lot cars | Quaternius **car pack** (CC0; OBJ → GLB in asset prep) |
| Preheater tower, clinker cooler, crusher, IoT sensor masts, roads, zones, trees | Procedural (three.js primitives) |
| Not used in v1 | Quaternius Modular Sci-Fi Factory (interior kit; reserved for a future control-room interior scene) |

Asset notes: the pipeline (`scripts/prepare-assets.mjs`) embeds external textures, compresses textures to WebP ≤1024px, dedups/prunes/welds, quantizes, and decimates the heaviest meshes; raw downloads stay out of git. Sketchfab-sourced GLBs likely carry CC-BY — attributions tracked in `frontend/ATTRIBUTIONS.md` (**owner action: confirm each model's license on its source page**).

### 3.2 Sphere view

The POC's navigation idea, restated on the new hierarchy and re-implemented in three.js (one rendering stack, no canvas-2D port):

- **Galaxy**: one sphere per Project; shared Topics indicated across spheres.
- **Project sphere**: nodes are **Topics** (sized by entity count); edges are entity-level Connections **aggregated to Topic level** (thickness = connection count).
- **Topic drill-in**: a constellation of the **top-N entities** (N user-adjustable, default 50) ranked by salience (connection degree, then recency), plus a search box that pulls any entity into the constellation. Selecting an entity opens the same View-rendered panel as the twin.
- **Layer transitions**: clicking a sphere plays a 60 fps camera dive into it — the view plunges toward the clicked sphere under a color-tinted cover, the next layer swaps in behind it, and the camera settles out; "Back" plays the reverse zoom-out. Delta-clamped so paused tabs can't skip the animation.
- **Navigation**: left-drag rotates, right-drag pans all spheres together in the screen plane, scroll zooms; an **auto-rotate toggle** pauses the ambient spin. Dark canvas background is retained here for contrast (per-view canvas theming; app chrome stays consistent).

### 3.3 Text Explorer

Pure leveled lists for speed and completeness — no graphics:

- **Projects list** → **Project page** (description, member Topics, connection summary) → **Topic page** (sources, template, searchable/paginated entity table) → **Entity page** (properties with provenance, connections, source bindings).
- Search at every level (server-side via the staged Resource Finder), breadcrumbs, keyboard-friendly. Every row deep-links (`?selected=<resource_id>`) and stays in sync with the other two views.

### 3.4 Tool pages (not views)

The three views answer questions about the *workspace*. Questions about the
*system* get their own routed pages behind the topbar **⚙ Tools** dropdown —
deep-linkable, back-button-able, and outside the view-transition curtain, since
they are not part of the twin/sphere/explorer selection spine.

- **AI usage** (`/ai-usage`) — every model call the workspace makes, per use case
  and model: requests, inference time (total / p50 / p95) and spend, priced from
  the Alibaba Cloud rate card with a ¥ CNY / ₹ INR / £ GBP display switch. Reads
  the shared AI ledger through the dev server; see `README.md`.

Adding the next tool page is one entry in `TOOL_PANELS` plus its `<Route>`.

## 4. Ask Panel and Candidate Inbox

**Ask panel** (docked, available in all views). Retrieval is real: the staged Resource Finder (`GET /api/v1/search/resources`) plus the live connection graph and authoritative property values. Generation is real too, but server-side in the Vite dev server (`POST /api/ask` → `frontend/askServer.ts` → DashScope `qwen3.6-plus`), so the API key never reaches the browser. With no key configured the composer degrades to an on-device template and the UI badges the answer `SIMULATED` rather than pretending. The response envelope (`answer`, `citations[]`, `view_hint`, `engine`) is the real AI-loop contract, so moving generation to a backend `/api/v1/ask` is a one-line change in `src/api/v1/ask.ts`.

**Candidate inbox** — *retired 2026-07-24.* The backend has no enrichment pipeline, and a badge counting mock-authored Connection Candidates was the kind of fiction this frontend deliberately avoids. Connection authoring now happens explicitly through the Connect composer, against the real modeling API.

## 5. Onboarding Wizard

"Add data" wizard, UI-complete, committing to mock state (per agreement):

1. **Pick kind** — `SQL` (Snowflake-style: define columns or paste/upload CSV to infer schema, preview rows), `Document` (MongoDB-style: upload/paste JSON docs), `Object` (S3-style: any file, becomes object + metadata).
2. **Batch support** — multi-file drop; per-item kind + target assignment in a review table.
3. **Assign Topic** — attach the dataset as a **source of an existing Topic** or create a new Topic (name + template kind); mirrors the backend rule that content without a Topic is only staging.
4. **Commit** — `POST /api/datasets`; the mock persists to its JSON store; the new source (and Topic, if created) appears in the explorer, sphere, and twin panels immediately and survives restarts.

## 6. Mock Backend and Contract (historical — retired 2026-07-24)

> The mock served its purpose: the frontend now consumes the real backend's
> `/api/v1` (see `../backend_api.md` and `../integration_analysis.md`). The
> fixtures live on as `../scripts/cement_factory_fixture.mjs`, replayed through
> the modeling API by `../scripts/seed_demo.mjs`. This section is kept for the
> contract's design rationale.

Chosen for simplicity (it will be thrown away): **Node.js + Express**, same toolchain as the frontend, no extra runtime. State = JSON fixture files loaded into memory, persisted back on write. Runs with `npm run mock` on `http://localhost:4000`; frontend reads `VITE_API_BASE_URL`.

Contract surface (full schemas in `mock_backend/openapi.yaml`):

| Endpoint | Purpose |
| --- | --- |
| `GET /api/projects`, `GET /api/projects/{id}` | Project list/detail (member topics, connection summary) |
| `GET /api/topics`, `GET /api/topics/{id}` | Topic list/detail (template kind, sources, entity count) |
| `GET /api/topics/{id}/entities?search=&limit=&offset=&sort=` | Entity listing — powers tables, top-N constellation, search |
| `GET /api/entities/{id}` | Entity detail: properties **with provenance**, source bindings |
| `GET /api/entities/{id}/connections` | Entity's Connections |
| `GET /api/graph?project={id}&level=topic\|entity` | Aggregated connection graph for sphere edges / twin overlays |
| `GET /api/resources/search?q=&types=` | Global resource search (Search-Card-shaped results) |
| `POST /api/ask` | Question → `{answer, citations[], view_hint}` (mock: retrieval-templated; real: AI loop, SSE-capable) |
| `GET /api/candidates`, `POST /api/candidates/{id}/confirm|reject` | Connection Candidate flow |
| `POST /api/datasets` | Onboarding commit (single or batch; SQL/Document/Object payload metadata) |
| `GET /api/views/{resource_id}` | Resolve the (default) View Definition for a resource |

Twin scene layout (object positions, which mesh binds to which `resource_id`) is **frontend presentation data** (`frontend/src/scene/scene-config.json`), not an API concern — the real backend never needs a twin endpoint; the scene hydrates itself from the resource APIs above.

Documentation deliverables for the backend team, in `mock_backend/`:

- `openapi.yaml` — the contract, request/response schemas, error envelope.
- `BACKEND_INTEGRATION.md` — how to point the frontend at a real backend (env var, CORS, expected behaviors per endpoint), which backend concepts each endpoint corresponds to (Resource Registry, Retrieval Gateway, Connection Graph, View resolution), pagination/search semantics, and the seams where the real system extends the mock (SSE for `/api/ask`, auth headers, permission filtering).

## 7. Fixture Dataset

One anchor business: **Mock Cement Factory** (reshaped from the POC cement fixtures into the new model; the lamp anchor is dropped).

- **Projects**: `Plant Operations · BAU`, `IoT Monitoring & Alerts`, `Energy Efficiency`.
- **Topics** (with sources): Machinery (asset registry, maintenance records, kiln logs), Buildings (facility registry), Vehicles (fleet registry, GPS telemetry), Sensors (sensor registry, telemetry streams), Employees (salary table, id→name mapping, shift roster), Suppliers (supplier master, purchase orders), Production Batches (clinker batches, mill runs, QC tests).
- **Entities**: every clickable twin object plus enough rows to make search/top-N meaningful (~40 employees, ~15 machines, ~12 sensors, ~10 vehicles, ~8 buildings, suppliers, batches). Each entity's properties carry provenance to their source dataset records; the Employee entities demonstrate the join story (salary + name mapping + roster).
- **Connections**: production chain (`feeds`), monitoring (`monitors`), location (`located_in`), staffing (`operates`), project membership (`connected_to_project`), plus a handful of pending Candidates for the inbox.

## 8. Tech Stack and Repository Structure

- React 18 + TypeScript + Vite; `three` + `@react-three/fiber` + `@react-three/drei` (+ postprocessing for outline/highlight); `zustand` for shared selection/UI state; `react-router` for view routes; plain CSS (design tokens; light chrome with a persisted dark-mode toggle — dark tokens under `:root[data-theme="dark"]`, twin renders a dusk scene when dark; per-view canvas backgrounds).
- Asset pipeline (`npm run assets:prepare`): `@gltf-transform/cli` to compress/optimize heavy GLBs, `obj2gltf` for the Quaternius cars → outputs to `frontend/public/models/`; `download/` stays git-ignored.

```text
mvp/
├── backend_concepts.md
├── frontend_concepts.md        # this document
└── frontend/                   # React + TS + Vite app
    ├── askServer.ts            # dev-server POST /api/ask (keeps the model key server-side)
    ├── usageServer.ts          # dev-server /api/usage over the shared AI spend ledger
    ├── download/               # raw downloaded packs (git-ignored)
    ├── public/models/          # optimized GLBs (generated)
    ├── scripts/                # asset prep
    ├── src/
    │   ├── api/                # façade + v1/ real client, graph store, view resolver
    │   ├── state/              # selection, project overlay, ask state
    │   ├── views/twin/         # scene, sceneConfig.ts, bindings, overlays
    │   ├── views/sphere/       # galaxy / project sphere / constellation
    │   ├── views/explorer/     # leveled lists
    │   ├── panels/             # View Renderer, entity/topic/project panels, ask dock
    │   ├── studio/             # Connect composer, ConnectionType creator, property editor
    │   ├── tools/              # Tools menu + AI usage page, charts, rate cards
    │   ├── onboarding/         # wizard
    │   ├── startup/            # boot animation
    │   ├── transition/         # view curtain
    │   └── three/              # resize polyfill, dev frame-advance hook
    └── ATTRIBUTIONS.md
```

`mock_backend/` was retired on 2026-07-24 together with `manju_frontend/`; both
are recoverable from git history.

## 9. Build Order

1. **M1** — Scaffold, mock backend + fixtures + contract, typed API client, Text Explorer end-to-end.
2. **M2** — Digital Twin: asset prep, scene, bindings, hover/click/fly-to, project overlays, IoT pulses.
3. **M3** — Sphere view (galaxy → topics → top-N constellation + search).
4. **M4** — Ask panel, candidate inbox, onboarding wizard (commit to mock).
5. **M5** — View Renderer polish, shared-selection sync, `BACKEND_INTEGRATION.md`, demo pass.

## 10. Open Items

- Confirm licenses/attribution for the standalone Sketchfab GLBs (owner: user).
- Auth/RBAC, relationship authoring, real AI loop: explicitly out of scope here; contract leaves seams for each.
- Post-MVP: swap mock for real backend (Python), SSE streaming answers, permission-filtered results, custom Views.
