# Replacing the Mock: Backend Integration Guide

> Audience: the Manju backend team. This folder is a **throwaway** Node mock of the
> frontend contract. Your Python backend replaces it endpoint-for-endpoint; nothing
> in the frontend changes except one environment variable.
> Contract source of truth: [`openapi.yaml`](./openapi.yaml).
> Conceptual grounding: [`mvp/backend_concepts.md`](../backend_concepts.md).

## 1. How the frontend connects

- **Dev default**: the frontend dev server proxies `/api/*` → `http://localhost:4000` (see `frontend/vite.config.ts`). Point the proxy at your service, or:
- **Env var**: set `VITE_API_BASE_URL=https://your-backend` when building/running the frontend; all calls go to `{BASE}/api/...`.
- **CORS**: if the frontend is served from a different origin without the proxy, allow it (`Access-Control-Allow-Origin`) — the mock uses permissive CORS.
- **Auth**: not implemented in this milestone. The client (`frontend/src/api/client.ts`) funnels every request through one `http()` helper — adding an `Authorization` header later is a one-line change. Design your endpoints assuming a bearer token arrives.

## 2. Endpoint → backend concept map

| Endpoint | Backing concept in `backend_concepts.md` |
| --- | --- |
| `GET /api/org` | Deployment/organization metadata (display only). |
| `GET /api/projects`, `/api/projects/{id}` | Resource Registry (PostgreSQL) for Project resources; membership computed from `connected_to_project` Connections in the Connection Graph (Neo4j). |
| `GET /api/topics`, `/api/topics/{id}` | Resource Registry for Topic resources + TopicTemplate (minimal: `kind`, `identity_key`) + **Source Bindings** (`sources[]`). Sources are not Resources — do not give them `resource_id`s. |
| `GET /api/topics/{id}/entities` | Entity listing within a Topic's storage boundary. `search` = lexical match over name/description/property values (Resource Search may power this); `sort=salience` = connection degree from the Connection Graph. Paginated (`limit`/`offset`, `total`). |
| `GET /api/entities/{id}` | Authoritative Entity read: Properties **with per-property provenance** (`source.source_id`, `source.record`), source bindings, owning topic, project refs. Provenance is the join story — every property value names the dataset record it came from. |
| `GET /api/entities/{id}/connections` | Connection Graph expansion, 1 hop, both directions, peers resolved to `ResourceRef`s. Exclude nothing; the frontend filters `connected_to_project` where it wants to. |
| `GET /api/graph?project=&level=&expand=` | Permission-filtered Connection Graph projection. `level=topic` aggregates entity-level connections to topic pairs (`count`). `expand=1` adds 1-hop neighbors of project members with `member:false` — the twin uses this for secondary highlights, the sphere for cross-topic context. |
| `GET /api/resources/search` | Neo4j Resource Search (Search Cards). Non-authoritative addressing; return id/type/name/snippet/score. |
| `POST /api/ask` | The full AI loop (Retrieval Gateway → hybrid retrieval + GraphRAG → evidence-grounded answer). The mock does lexical retrieval with a templated answer — **keep the envelope identical**: `{question, answer, citations[], view_hint, engine}`. |
| `GET /api/candidates`, `POST .../confirm|reject` | AI-generated Connection Candidates (Supporting Artifacts). Confirm = user-approved fixed write command creating the Connection (provenance `ai_confirmed`); reject = dismissed. 409 on double-resolution. |
| `POST /api/datasets` | Ingestion entry: attach a dataset as a Source of an existing/new Topic. The mock stores metadata only; the real backend triggers actual ingestion (staging → Topic assignment per the baseline). Response lists created sources. |
| `GET /api/views/{resourceId}` | View resolution. Default Views are mechanically generated from resource type/TopicTemplate (`generated: true`). The frontend's View Renderer consumes `sections[]` — extend it (new section types) rather than replacing it. |

## 3. Semantics the frontend relies on

- **One id space**: every Project/Topic/Entity is addressed by `resource_id` everywhere (selection state, deep links `?selected=`, citations, graph nodes, twin bindings). No type-specific id spaces.
- **Salience**: integer ranking signal (mock: connection degree). Drives "top N" constellation and default entity ordering. Any monotonic relevance measure works; keep it cheap.
- **Graph `expand=1`** must mark project members with `member: true` and 1-hop context with `member: false` (entity level).
- **Search behavior**: `q` under 2 characters may return empty; the client debounces. Results ranked; `snippet` ≤ ~140 chars.
- **Errors**: `{ "error": { "code": <int>, "message": <string> } }` with matching HTTP status. The client surfaces `message`.
- **Ask streaming (optional upgrade)**: the mock returns one JSON body. The real backend may support `Accept: text/event-stream` — stream `answer` tokens, then a final event carrying `citations` + `view_hint`. The Ask panel is built to adopt this without redesign.

## 4. What the backend does NOT need

- **No twin/scene endpoint.** The 3D scene layout (`frontend/src/views/twin/sceneConfig.ts`) is presentation data; each scene object references a `resource_id` and hydrates from the resource APIs above.
- **No sphere layout endpoint.** Layouts are computed client-side from `/api/graph`.
- **No debug endpoint.** `POST /api/debug/frame` is a dev-tooling helper of the mock only — do not implement.

## 5. Permission model expectations (post-mock)

Per the baseline: search projections never grant permission. When ACLs land, endpoints should over-fetch candidates, recheck authoritative permissions, and filter **before** responding; the frontend assumes every item it receives is readable. `citations` and graph nodes must already be permission-filtered.

## 6. Replacement checklist

1. Implement the endpoints in `openapi.yaml` (FastAPI suggestion: mirror the schemas as Pydantic models; the yaml is small enough to hand-port).
2. Seed with real connectors/ingestion instead of `seed.js`.
3. Run the frontend against it: `cd mvp/frontend && npm run dev` with the proxy target (or `VITE_API_BASE_URL`) pointed at your service.
4. Walk the demo: explorer drill-down → entity provenance panel → twin overlays per project → sphere galaxy/constellation → ask with citations → candidate confirm → wizard commit.
5. Delete `mvp/mock_backend/`.
