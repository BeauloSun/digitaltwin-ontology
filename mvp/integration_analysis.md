# Manju MVP Integration Analysis — Frontend ↔ `manju_backend`

> Status: **EXECUTED (v1.0, 2026-07-24)** — `mvp/frontend` now consumes `/api/v1` for
> everything; `mvp/mock_backend` and `mvp/manju_frontend` are deleted. The chosen
> variant was **frontend-only**: the §6 backend gaps (workspace graph, degree
> ranking, property-text search, view resolution) are closed client-side in
> `frontend/src/api/v1/graphStore.ts` + `viewResolver.ts`, and §6 remains the
> backend team's backlog for when data outgrows the client fan-out. The seed
> landed as `scripts/seed_demo.mjs` (`node start.mjs --seed`). Ask ships as an
> honestly-badged SIMULATED engine; Candidates were removed from the product;
> the wizard writes through the real modeling API. Historical analysis below is
> kept as written (v0.1, 2026-07-19).
> Scope: connecting `mvp/frontend` to the real backend (`manju_backend` + `manju_database`), replacing `mvp/mock_backend` where — and only where — the real backend has an authoritative answer.
> Conceptual baseline: [`backend_concepts.md`](./backend_design_en.md) · Current API contract: [`backend_api.md`](./backend_api.md)

Everything in §2 was verified by actually running both stacks side by side (Windows 11, 2026-07-18/19); nothing below is speculative about what exists today.

---

## 1. Summary

The frontend and the real backend already agree on the most important thing: **one opaque `resource_id` space across every store, API, selection state, and deep link**. That alignment makes integration a contract-adaptation problem, not an architecture problem.

They disagree on almost everything else at the HTTP surface — deliberately. The mock (`/api/*`) is a frontend-shaped convenience contract; the real API (`/api/v1`) is shaped by the backend baseline: PostgreSQL-authoritative reads, rebuildable Neo4j projections with explicit staleness (`pending_projection`), cursor pagination, string error codes, and a narrow modeling surface. Per `backend_api.md`, the real contract is authoritative and the frontend adapts to it — this document plans exactly that, under one hard product constraint: **the three views (Digital Twin, Sphere, Explorer) are kept**.

Verdict: **integration is feasible in staged cutovers with no throwaway work**, provided the backend adds two projection-read capabilities that the 3D views cannot live without (workspace graph, §6.1; degree-ranked topic entities, §6.2) and a seed path fills the currently empty databases (§6.7). Ask, connection candidates, and dataset onboarding stay on explicitly-gated mock/unavailable states until their backend contracts are designed — the backend team has already declared them out of the current slice.

The cutover mechanism is cheap and incremental: mock routes live under `/api/*`, real routes under `/api/v1/*`. Both proxy through the Vite dev server simultaneously, so every endpoint migrates independently with no flag day (§7.6).

---

## 2. Verified current state

| Component | State | Evidence (verified live) |
| --- | --- | --- |
| Frontend ↔ mock | ✅ working | All `/api/*` endpoints serve through the Vite proxy (`:5173 → :4000`); demo dataset "Mock Cement Factory" renders in all three views |
| PostgreSQL 18.4 + Neo4j 2026.06 | ✅ run locally | `manju_database/compose.yaml` up + healthy; amd64 images pulled (the `manju_docker/manju-images.tar` archive is Linux ARM64 — unusable on x64 Windows) |
| Schema migrations | ✅ working | `python -m manju_database migrate` → PostgreSQL schema v2 (9 tables), Neo4j schema v2 (vector index, 3 dims without embedding provider) |
| FastAPI `/api/v1` | ✅ working | `/health` ok; create project → resource projection worker drains outbox → lexical `/search/resources` finds it; `/domains/{id}/graph` returns with `pending_projection: false` |
| Projection workers | ✅ working | `resource_projection_cli run` picks up new writes within its poll interval |
| Databases content | ⚠️ empty | Only the two system hierarchy ConnectionTypes exist after migration; **no demo data** |
| Windows parity | ⚠️ shimmed | psycopg async requires a Selector event loop; Windows Python defaults to Proactor. `mvp/start.mjs` embeds the shims for migrations, uvicorn, and workers; team code does not carry them upstream yet (§6.9) |
| One-shot launcher | ✅ delivered | `node mvp/start.mjs [--real|--down]` starts frontend + mock, and with `--real` also databases + migrations + API `:8000` + worker |

---

## 3. Decisions this plan follows

1. **The backend contract is authoritative.** No endpoint is added to the backend just to mimic the mock shape; every addition below is justified in the backend's own terms (authoritative read vs. projection read, staleness reporting, bounded traversal, permission-filter readiness).
2. **The three views survive unchanged in what they *are*.** Twin scene layout (`sceneConfig.ts`), sphere layout math, transitions, selection model, and `?selected=` deep links are presentation concerns bound to `resource_id`s — none of them require a specific HTTP shape. Only the data-fetching layer beneath them changes.
3. **Deferred capabilities are gated, not faked.** Ask Manju, Connection Candidates, and dataset ingestion render explicit "not connected yet" states (per `backend_api.md` §2), keeping their UI intact for the day their contracts land.
4. **Search projections never grant permission; authoritative reads win.** Frontend treats search/graph results as addressing hints and re-reads authoritative data for display — this is already how `find_resources` behaves server-side (every hit re-read from PostgreSQL) and the frontend must not undo it.
5. **Migrate endpoint-by-endpoint, not big-bang.** `/api/*` (mock) and `/api/v1/*` (real) coexist behind the dev proxy until the mock has nothing left to serve.

---

## 4. What the frontend actually needs

Complete inventory of live call sites (from `src/`), grouped by surface. This is the demand side of the plan; nothing else touches the network.

| Surface | Calls today (mock contract) | Real-API answer |
| --- | --- | --- |
| **Explorer** | `projects()`, `topics()`, `project(id)`, `topic(id)`, `topicEntities(id, {search, limit, offset, sort})` | Mostly available now: `GET /resources?resource_type=…`, `GET /topics/{id}`, `GET /topics/{id}/entities` (cursor), scoped `GET /search/resources`. Gaps: membership counts, salience sort, property-text search (§5) |
| **Sphere** | `projects()`, per-project `graph(level=topic)`, `graph(level=topic, expand)`, `topic(id)`, `topicEntities(sort=salience, limit=topN, search)`, `graph(level=entity)` | Blocked on §6.1 (workspace graph) + §6.2 (degree ranking) |
| **Digital Twin** | `projects()`, `graph(level=entity)` (global pulses), `graph(project, level=entity, expand)` (overlays + `member` marking) | Blocked on §6.1; scene hydration per object already served by `GET /resources/{id}` |
| **Shell/topbar** | `org()`, `projects()`, `search(q)`, `candidates('pending')` badge | `org` → static config (§6.6); search → `GET /search/resources` (shape adapter); candidates → gated |
| **ResourcePanel** | `view(resourceId)` then `entity/topic/project` detail; `entityConnections(id)` | `GET /entities/{id}`, `GET /topics/{id}`, `GET /domains/{id}/graph`; view resolution needs §6.5 |
| **AskDock** | `ask(question, scope)` | Deferred by backend — gated (§7.4) |
| **InboxDrawer** | `candidates()`, confirm/reject | Deferred by backend — gated |
| **Onboarding wizard** | `topics()`, `submitDatasets()` | Deferred (ingestion track) — gated |

---

## 5. Gap analysis

### 5.1 Direct mappings — client adaptation only, no backend change

| Mock | Real | Adaptation |
| --- | --- | --- |
| `GET /api/resources/search?q=&types=` | `GET /api/v1/search/resources?q=&resource_type=` | Repeat-param types; hit shape `{resource, match_kind, rank}` → `SearchHit{name, snippet, score}` (snippet = description prefix; score = rank inverse). Bonus surfaced to UI: `mode`, `semantic_available`, `degraded_reason` |
| `GET /api/entities/{id}` | `GET /api/v1/entities/{id}` | Real returns template schema + sparse property values; no provenance/`salience`/`projects[]` (see 5.2/5.4) |
| `GET /api/topics/{id}` | `GET /api/v1/topics/{id}` | Real returns template ref instead of inline `{kind, identity_key}` + no `sources[]` (ingestion-dependent) |
| `GET /api/entities/{id}/connections` | `GET /api/v1/domains/{id}/graph` | Same 1-hop semantics; client derives `direction` + `peer` from `(source, type, target)` + `nodes[]`; new: render `pending_projection` as a non-blocking "refreshing" hint (backend explicitly wants this UX) |
| `GET /api/projects` / `/api/topics` (lists) | `GET /api/v1/resources?resource_type=project\|topic` | Cursor pagination; enrichment fields (counts, color, icon) — see 5.4 |

### 5.2 Gaps that need backend design work (see §6)

| # | Gap | Why the mock had it | Backend-idiomatic answer |
| --- | --- | --- | --- |
| G1 | Project-scoped, level-aggregated graph (`/api/graph`) — **the workhorse of both 3D views** | Twin overlays/pulses; sphere arcs & galaxy | New bounded **workspace graph projection read** (§6.1) |
| G2 | `salience` ranking + top-N entities per topic | Sphere constellation; Explorer default sort | **Connection-degree ranking read** over the graph projection (§6.2) |
| G3 | Entity search matching property values | Explorer search-in-topic | Extend Search Card `search_text` composition (§6.3) |
| G4 | Project membership data (`member_count`, `topics[]` slices, `members[]`, `member: true/false` marking) | Project detail page; twin/sphere member highlighting | Not an API gap — a **data modeling + seed** concern: membership = ordinary Connections to the Project (concepts §5); marking comes with §6.1 |
| G5 | View resolution with generated defaults (`/api/views/{id}`) | ResourcePanel renders every resource through a View | **View resolution application service** returning bound-or-generated default View (§6.5) — concepts §4 already promises exactly this |
| G6 | Per-property provenance (`source.record`) + topic `sources[]` | Provenance chips in entity panel | Deferred with the ingestion/Source-Binding track; UI renders properties without chips until then (§6.8) |
| G7 | `GET /api/org` | Topbar branding | Static frontend config now; trivial deployment-metadata endpoint whenever the backend wants to own it (§6.6) |

### 5.3 Deferred by explicit backend decision (gate, don't build)

`POST /api/ask` (Retrieval Gateway loop), `/api/candidates` + confirm/reject (AI enrichment + user-confirmed writes), `POST /api/datasets` (ingestion). These are pillars of the conceptual baseline (concepts §6, §8) but `backend_api.md` §2 excludes them from the current slice and instructs the frontend to keep them behind explicit unavailable/mock states. The frontend UI for all three already exists and must be preserved — gating, not deletion (§7.4).

### 5.4 Cross-cutting deltas

| Delta | Mock/frontend today | Real | Plan |
| --- | --- | --- | --- |
| Pagination | `limit/offset` + `total` | Opaque cursor, no totals | Explorer moves to cursor "load more"; entity counts come from the workspace graph read or are dropped from list rows (§7.3) |
| Error envelope | `error.code` int | `error.code` string (`version_conflict`, …) | Client already surfaces only `message`; type change + optional code-aware handling for 409s |
| Presentation fields (`color`, `icon`) | Served by mock fixtures | Not resource metadata | Frontend derives deterministically from `resource_id` hash + local overrides; backend stays clean of styling concerns |
| Freshness | Implicit (mock is always consistent) | `pending_projection`, `source_version` | Surface as non-blocking refresh hints; never treat projection lag as missing data |
| CORS / origin | Same-origin via Vite proxy | API binds loopback `:8000`, no CORS middleware | Keep same-origin: dev proxy handles it; no backend change needed until frontend is served from another origin (§7.6) |
| Auth | None (mock) | None yet (loopback-only slice) | Client keeps the single `http()` chokepoint so a bearer header lands in one place when Principal/ACL arrives |

---

## 6. Backend plan

The design-relevant part. Each item is framed the way the backend frames capabilities: what kind of read/write it is, which store answers it, and which invariants it must keep. Contract sketches are illustrative — the running OpenAPI stays the source of truth.

### 6.1 Workspace graph read (new; prerequisite for Twin and Sphere)

**What it is.** A bounded, permission-filterable **projection read** over the Neo4j Connection Graph: "give me the graph around a Project scope, at topic or entity granularity". It generalizes the existing one-hop `domains/{root}/graph` (which stays for panel-level neighborhood reads) to a scoped subgraph with membership marking and level aggregation. It is read-only, rebuildable-source-backed, and must report staleness exactly like the domain graph does.

**Contract sketch.**

```
GET /api/v1/graphs/workspace?project_id={rid}&level=topic|entity&include_context=0|1&limit=500

{
  "scope_project_resource_id": "proj-…" | null,     // null = whole workspace
  "level": "topic" | "entity",
  "nodes": [ { "resource": ResourceResponse,
               "owning_topic_resource_id": "top-…" | null,
               "member": true|false,                 // in scope via Connection to the Project
               "connection_degree": 7 } ],
  "connections": [ { "source_resource_id": "…",
                     "connection_type_resource_id": "…",
                     "target_resource_id": "…",
                     "count": 12 } ],                // aggregated pair count at level=topic
  "pending_projection": false,
  "truncated": false
}
```

**Semantics.**
- *Membership* = any current Connection between a Domain and the scope Project (concepts §5: entering a Project is exactly a structural Connection; no role/context required). System hierarchy Connections (`project_contains_project`) extend scope to child Projects.
- *`level=topic`* aggregates entity-level Connections into `(owning topic, owning topic)` pairs with counts. The Neo4j projection already stamps `owning_topic_resource_id` on entity nodes (used today by topic-scoped search), so this is a pure Cypher aggregation — no new projection data.
- *`include_context=1`* adds one hop of non-member neighbors marked `member: false` (what the mock called `expand=1`; drives twin secondary highlights and sphere cross-topic context). Depth stays hard-capped at one hop, consistent with the deliberate MVP traversal boundary.
- *Invariants*: bounded `limit` + `truncated` flag; `pending_projection` true if any in-scope card/projection is stale; single filter point before response so ACL filtering can slot in later (concepts: over-fetch, recheck, filter before responding); never a substitute for authoritative Resource reads — nodes carry `ResourceResponse` snapshots re-read from PostgreSQL like `find_resources` hits are.

**Placement.** New `WorkspaceGraph` query on the `ConnectionGraph` port (or sibling port), Neo4j adapter in `manju_database/neo4j/connection_graph.py`, application service + route + contract mirroring `DomainGraph*`. Tests mirror `test_domain_graph.py` + `test_neo4j_integration.py`.

**Why not N× domain-graph calls from the client:** the sphere needs per-project topic aggregation for *every* project (galaxy) — that's N×M one-hop calls, unbounded client-side merging, and no consistent staleness/truncation story. One scoped read keeps the budget and the semantics server-side, where the baseline says graph context belongs.

### 6.2 Connection-degree ranking ("salience") 

**What it is.** The mock's `salience` is connection degree — a cheap, monotonic relevance signal. In backend terms this is **Supporting-Artifact-grade projection data**: derived, rebuildable, never authoritative.

**Plan.** Compute degree at read time inside the graph queries (§6.1 already returns `connection_degree` per node; Cypher `COUNT { (n)--() }` is cheap at MVP scale). For the sphere constellation and Explorer's default ordering, add one projection read:

```
GET /api/v1/graphs/topics/{topic_id}/entities?order=degree&q=&limit=25
→ { "items": [ { "resource": ResourceResponse, "connection_degree": 7 } ],
    "pending_projection": false }
```

`q` applies the existing topic-scoped lexical filter. This deliberately does **not** touch `GET /topics/{id}/entities` — the authoritative listing keeps stable cursor pagination and identity ordering; ranked/top-N views are projection reads under `/graphs/`. If degree computation ever gets hot, the resource projection worker can start maintaining a degree property on Search Cards (same outbox, same lease discipline) without changing the contract.

### 6.3 Search Card text: include property values

Today `resource_projection_worker._search_text()` composes `resource_id + name + description` only, so Explorer's "search within topic" would miss matches on property values (employee role, machine model…) that the mock finds. Extend the composition to append the entity's sparse property values (they are in the same authoritative read the worker already performs). The existing `content_hash` guard makes this a clean rebuild: bump projections, workers re-project, no schema change. Keep the text bounded (cap per-property and total length) so cards stay cheap.

### 6.4 Membership ConnectionType (seed-level, not code-level)

Nothing in the backend prevents entity↔project Connections. Customer-created ConnectionTypes now select one platform-governed single endpoint signature through `structure_key`, so membership uses separate semantic types when both granularities are needed: for example `topic_member_of_project` with `directed_topic_to_project`, and later `entity_member_of_project` with `directed_entity_to_project`. The system hierarchy types (`project_contains_project`, `topic_contains_topic`) remain system-managed and are not used for membership. This lands as part of the seed (§6.7), not as an ad-hoc endpoint scope supplied by the client.

### 6.5 View resolution service (bound-or-generated default)

Concepts §4 is explicit: *"If no custom View exists, the system may mechanically generate a default table, form, or detail View … A default View is still a platform-provided, parseable View Definition, not a hard-coded frontend bypass."* The storage side already exists (View Definitions with `surface: detail|list`, `layout: auto|form|table|cards`, `fields[]`; View Bindings per target+surface). What's missing is the resolution read the frontend consumes:

```
GET /api/v1/views/resolve?target_resource_id={rid}&surface=detail
→ { "generated": false, "binding": ViewBindingResponse, "view": DefinitionDetailResponse }
  | { "generated": true,  "view": { spec: ViewSpec } }   // mechanical default, not persisted
```

Generation rules (mechanical, no AI): entity → detail/auto with fields from its TopicTemplate; topic/project → detail/auto composed from Resource metadata + Connections. The frontend's View Renderer maps `ViewSpec` onto its existing section components (`summary`/`properties`/`connections`/…); `layout: auto` reproduces today's default composition, `fields[]` drives explicit property selection. The mock's richer `sections[]` vocabulary collapses into this without losing what the panel renders today.

### 6.6 Deployment/organization metadata

Lowest priority. Short term the topbar reads static frontend config (name/tagline are branding, not Resources). If the backend wants to own it later, a `GET /api/v1/workspace` returning display metadata is a 20-line addition — decide when multi-deployment configuration actually exists.

### 6.7 Seeding the demo dataset through the modeling API

The real databases are empty; the demo lives in `mock_backend/seed.js` fixtures. Port it as a script (suggested: `mvp/scripts/seed_demo.py`, runnable via `uv run`) that replays the dataset through the public modeling API in dependency order:

1. `POST /topic-templates` (one per topic kind; closed SQL property schemas from the fixture `schema` arrays)
2. `POST /topics` (Machinery, Buildings, Employees, …)
3. `POST /entities` (with properties; batched)
4. `POST /connection-types` using governed `structure_key` values (`topic_member_of_project`, plus the business types the fixtures use: `maintains`, `operates`, `located_in`, …)
5. `POST /projects` (Plant Operations, kiln rebuild, …)
6. `POST /connections` (entity↔entity business connections; entity→project memberships)

Idempotency: fixed `resource_id`s from the fixtures + treating `409 resource_already_exists` as success makes the script safely re-runnable. This doubles as the first serious exercise of the modeling API and of projection-worker throughput. `start.mjs --real` can invoke it behind a `--seed` flag once it exists.

### 6.8 Provenance and Sources — explicitly later

Per-property provenance (`source.record`) and topic `sources[]` presuppose Source Bindings and ingestion, which are their own track (concepts §3, Entity Identity). No interim fake: the entity panel renders property values without provenance chips, and the topic panel omits the sources section until the ingestion slice defines the authoritative shape. The frontend keeps the components; they mount when the fields appear.

### 6.9 Windows parity (3-line upstream fix)

psycopg async cannot run on Windows' default Proactor event loop. `mvp/start.mjs` shims every Python entry (Selector policy for CLIs/workers; explicit `loop_factory` for uvicorn because uvicorn 0.51 ignores the policy). Recommended upstream: set `WindowsSelectorEventLoopPolicy` at the top of `manju_database/__main__.py` and both worker CLIs, and document the uvicorn `loop_factory` pattern (or ship a `manju_backend/serve.py`) — then Windows contributors don't depend on the launcher. Also: note in `manju_docker/README.md` that the image tar is ARM64-only; x64 machines pull `postgres:18.4` / `neo4j:2026.06.0` from a registry instead.

---

## 7. Frontend plan

Smaller in design weight, but wide in file touch. Constraint honored throughout: Twin, Sphere, Explorer keep their rendering, interaction, transitions, and selection model — only data plumbing changes.

### 7.1 API client v2

- New `src/api/v1/` module: types generated from the running `/openapi.json` (every operation has a stable `operationId`; `backend_api.md` explicitly asks clients to generate rather than hand-copy) + a thin fetch wrapper reusing the single-chokepoint `http()` pattern (auth-ready).
- The existing `src/api/client.ts` + `types.ts` shrink to the still-mocked capabilities (ask, candidates, datasets) instead of being deleted.
- A small **adapter layer** (`src/api/v1/adapters.ts`) converts v1 responses into the internal shapes the views consume (`SearchHit`, `GraphNode/GraphEdge`, `EntitySummary`…), so view components change minimally and the mock can be swapped out per-endpoint.

### 7.2 Per-view adaptation

| View | Changes | Depends on |
| --- | --- | --- |
| **Explorer** | Lists from `GET /resources` (cursor "load more" replaces offset pages, §7.3); topic detail from `/topics/{id}` + template ref; entity listing from `/topics/{id}/entities`; search-in-topic via scoped `/search/resources`; default sort via degree read | Backend 6.2 for salience sort; 6.3 for property-text search; usable read-only before either |
| **Digital Twin** | `sceneConfig.ts` untouched; global pulses + project overlays from workspace graph (`level=entity`, `include_context=1`); `member` marking drives highlights as today; per-object hydration via `/resources/{id}` | Backend 6.1 + seeded memberships (6.4/6.7) |
| **Sphere** | Galaxy arcs from per-project workspace graph (`level=topic`); constellation from degree read (top-N + search); dive/back, layout math untouched | Backend 6.1 + 6.2 |
| **ResourcePanel** | Resolution via `/views/resolve`; detail reads via `/entities/{id}` / `/topics/{id}` / `/resources/{id}`; connections panel via `/domains/{id}/graph` with `pending_projection` hint | Backend 6.5 (interim: client-side default composition over detail reads) |
| **Shell** | Org from static config; global search via finder adapter (shows `semantic_available`/degradation subtly) | — |

### 7.3 Pagination and counts UX

Cursor pagination is a UX change, not just a type change: offset page controls become "load more"/infinite lists, and "N entities" chips either come from the workspace graph read (topic nodes carry counts at `level=topic`) or disappear from rows where no cheap source exists. Decide per widget rather than adding count endpoints to the backend.

### 7.4 Capability gating (keep the UI, mark it honestly)

A tiny capability probe (`GET /health` reachability + build-time flags) drives three states per feature: `real`, `mock` (dev demo), `unavailable`. AskDock, InboxDrawer, and the onboarding wizard render their full UI in `mock` mode during development and an explicit "engine not connected in this milestone" state when the mock is retired — never silent removal. This is the posture `backend_api.md` prescribes ("keep Ask Manju and other deferred capabilities behind explicit unavailable/mock states").

### 7.5 Presentation metadata

`color`/`icon` move to a frontend concern: deterministic hash of `resource_id` into a curated palette + optional local override map. Backend resources stay presentation-free.

### 7.6 Proxy and environments

`vite.config.ts` gains one rule ahead of the existing one (`/api/v1` → `127.0.0.1:8000`, `/api` → `:4000`). Same-origin in dev means no CORS work; `VITE_API_BASE_URL` continues to serve non-proxy deployments (at which point the backend adds standard CORS middleware — one line, deferred until real). `start.mjs --real` already brings both backends up side by side.

---

## 8. Cutover sequence

Each phase is independently shippable; the demo never breaks because unmigrated calls keep hitting the mock.

| Phase | Content | Backend work | Frontend work | Exit criterion |
| --- | --- | --- | --- | --- |
| **0 — Plumbing** | Proxy rule, v1 client generation, adapter + capability scaffolding | — | `vite.config.ts`, `src/api/v1/*` | Both APIs callable from the app; zero visible change |
| **1 — Seed + Explorer** | Demo data in real DBs; Explorer reads real | 6.7 seed script (+6.4 membership type); optionally 6.3 | Explorer + shell search on v1; cursor UX | Explorer drill-down on real data with mock fully off for those routes |
| **2 — Workspace graph + Twin** | The big backend piece | 6.1 | Twin data layer on v1 | Twin overlays/pulses/member marking from real graph |
| **3 — Ranking + Sphere** | Degree ranking | 6.2 | Sphere data layer on v1 | Sphere galaxy → constellation on real data; `salience` mock retired |
| **4 — View resolution + panel** | Bound-or-generated views | 6.5 | ResourcePanel via `/views/resolve` | Every resource renders through a backend-resolved View (concepts §8 scenario 4 ✅) |
| **5 — Gate + retire** | Honest unavailable states; mock shrinks to ask/candidates/datasets or is deleted with them gated | 6.6 if wanted | 7.4 states; delete migrated mock routes | `mock_backend` serves nothing the real backend owns |

Windows parity (6.9) can land any time; it's independent.

---

## 9. Open questions (numbered, with recommendations)

1. **Workspace graph shape** — one endpoint with `level=topic|entity` (recommended; mirrors how both 3D views think) vs. separate topic-graph/entity-graph endpoints? Backend team owns the final contract.
2. **Membership semantics** — "any Connection touching the Project" (recommended for MVP; matches concepts §5 minimalism) vs. only designated membership ConnectionTypes? Affects §6.1 `member` marking and the seed.
3. **Degree ranking location** — compute-at-read (recommended now) vs. worker-maintained card property? Revisit only if graph reads get hot.
4. **View resolution response** — return the generated default as an unpersisted spec (recommended; keeps Definitions user-authored) vs. materializing default View Definitions per resource?
5. **Counts UX** — accept "load more" without totals (recommended) vs. adding count reads? Baseline discourages speculative aggregate endpoints.
6. **Seed ownership** — port `seed.js` as described (recommended, doubles as modeling-API exercise) vs. backend team seeding from a real connector earlier?
7. **Client generation tooling** — `openapi-typescript` (types-only, recommended: no runtime dependency) vs. a full client generator?
8. **Windows shims upstream** (6.9) — take the 3-line policy fix into `manju_database.__main__` and worker CLIs now? Costs nothing on macOS.

---

## 10. Appendix — environment facts and commands

- **Start everything:** `node mvp/start.mjs --real` (frontend `:5173`, mock `:4000`, real API `:8000` + Swagger `/docs`, Neo4j browser `:7474`). `--down` stops containers; data volumes persist.
- **Local ports:** PostgreSQL maps to host **5433** on this machine (a native PostgreSQL service owns 5432); `start.mjs` auto-detects and keeps compose + DSN consistent.
- **Dev credentials (overridable via env, baked into volumes on first start):** PostgreSQL `manju` / `manju-dev-password` / db `manju`; Neo4j `neo4j` / `manju-dev-password`.
- **Migrations (manual):** `uv run python -m manju_database migrate --database postgresql|neo4j --config manju_database/config.local.toml [--vector-dimensions 3]` (+ Selector-loop shim on Windows — or use `start.mjs --real`, which embeds it).
- **Docker images:** `postgres:18.4`, `neo4j:2026.06.0` pulled amd64 and cached; `manju_docker/manju-images.tar` is ARM64-only (Apple Silicon) — do not `docker load` it on x64.
- **Embedding/semantic search:** optional; without `MANJU_EMBEDDING_*` env the finder runs lexical with `degraded_reason: embedding_provider_not_configured` and the Neo4j vector index is created at 3 dimensions. Configuring a real provider later requires re-migrating/rebuilding the vector index with matching dimensions.
- **Verified end-to-end loop (2026-07-18):** `POST /projects` → outbox → `resource_projection_cli` → `GET /search/resources` hit → `GET /domains/{id}/graph` `pending_projection: false`.
