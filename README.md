# Manju — Data Ontology Platform

> **One-line pitch:** we connect a traditional business's messy, scattered data — Excels, ERPs,
> paper ledgers, S3 buckets, IoT sensors — into a living, typed ontology that both humans and an
> AI agent can navigate, so the firm can finally use its own data to drive efficiency, cut costs
> and make better decisions. Sold with a Forward-Deployed Engineer (FDE) who sits with each
> customer during onboarding.

This README is the **canonical entry point** for the repo. It captures the product intent, the
core data model, the repo layout, and enough context to pick the work back up cold.

---

## Who it's for

Traditional, non-tech companies anywhere in the world — cement factories, lamp manufacturers,
foundries, food processors, logistics firms, financial-services back offices — that want an
**effortless digital transformation**:

1. **Ask the agent anything** about any dataset connected to the platform, or browse the data
   manually, and understand both the data and the business insight behind it.
2. Get **practical, evidence-cited advice** (efficiency, cost, risk) computed from their real data.
3. **Onboard data with near-zero effort** — clean or messy, digital or paper (OCR → LLM parse →
   human review), with highly customizable visualization of how everything relates.
4. Connect **physical-world IoT devices** for real-time analysis, and set up agentic processes
   that monitor streams and trigger warnings based on user intent.

## The core data model: three layers of relations

Everything in Manju hangs off three nested relation layers. This is the product's backbone and
the thing the POC demonstrates end-to-end:

| Layer | Relation | What it means | In the POC |
|---|---|---|---|
| **1. Project ↔ Project** | membership & overlap | A firm decomposes into **projects** (a product line / BAU, a new initiative, monitoring & incident response…). Each project contains the data sources it needs. **Membership is non-exclusive** — a dataset is a *resource* and can serve several projects at once (the employee table serves both Plant Ops and Predictive Maintenance; an IPO template serves the next IPO project too). | The **galaxy view**: one small sphere per project, shared datasets ringed and joined by dashed arcs. Click a sphere to drill in. |
| **2. Dataset ↔ Dataset** | typed links | Teams connect the data they use day-to-day; they can declare relationships (`feeds`, `references`, `same_entity`, `aggregated_into`, `consumed_by` on a join key with cardinality), and the AI proposes more by reading metadata or querying sources (e.g. via MCP connectors) — each with a confidence score, always reviewable. | The classic **ontology sphere**: dots = datasets, lines = typed relationships. "Describe Relationships" adds links live. |
| **3. Row ↔ Row** | entity joins | Users (or the AI) relate specific rows/primary keys across datasets: one client entity → all its orders; one employee → their shift logs and their payslip PDFs in S3; one warranty claim → the supplier batch that caused it. | **Row-level traces**: click a highlighted sample row (or a trace chip) in the dataset detail to open the row-relation graph — solid edges are human-pinned key joins, dashed amber edges are AI-inferred with confidence. |

Human-authored and AI-discovered relations coexist at every layer; AI suggestions are visually
distinct and never silently become facts.

## Repo layout

| Path | Status | What it is |
|---|---|---|
| **`mvp/`** | ✅ **the product — start here** | The real stack: FastAPI `/api/v1` + PostgreSQL/Neo4j/MongoDB/MinIO + four projection workers, and the React frontend with the Digital Twin, the **Ontology Sphere** and the Explorer. `node mvp/start.mjs --seed` brings all of it up on `:5173`. |
| **`poc/`** | ✅ explainer deck | Four interactive graphs for sharing the design with the team: **G1 Core Model** (the Semantic Twin ontology), **G2 System Design** (what is built vs pending, with a ranked pending list), **G3 User Journey** (every function a person can trigger, and which are live), **G4 Deployment** (the four physical bindings). The ontology sphere that used to live here now ships for real in `mvp/frontend`. |
| **`docs/`** | ✅ canonical | [`PRODUCT.md`](docs/PRODUCT.md) — product vision & the three-layer model in detail. [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system design: stack, deployment profiles, security, scaling, roadmap. [`design-notes.md`](docs/design-notes.md) — the tech-choice board, data flows, storage-router logic and design notes retired from the POC UI. |
| `frontend/` | 🗄️ legacy | An earlier standalone React UI experiment (landing / auth / workspace / canvas). Superseded by `poc/`. |
| `backend/` | 🗄️ archived exploration | A parallel "operational intelligence OS" kernel experiment (Go + PostgreSQL digestion engine, object store). Not the canonical direction; kept for reference — the ingestion/discovery code may be reusable later. |
| `llm_api_call_example/` | 🔧 utility | Minimal Qwen API call example (Python). |

**Historical design doc:** a large Chinese-language design document (`design.md`, an
"AI-native universal object graph platform" spec) was intentionally removed from the working
tree. It is preserved in git history (commit `1a57c5a`) but is **not** the canonical direction —
the POC vision described here is.

## Quickstart

```bash
cd poc
npm install
npm run dev        # http://localhost:5273
```

`npm run build` produces a production build (also the fastest compile check).
The selected graph, layout and zoom persist in `localStorage` (`manju-poc-v2`).

The POC sits on **:5273** so it can run beside the MVP, which owns `:5173`.

For the real product — the one with data behind it — run `node mvp/start.mjs --seed` instead
(frontend `:5173`, API `:8000`, stores in Docker). Both can be up at once.

## Where this stands (session pickup)

Decisions made 2026-07-06 (product owner):

1. **The POC vision is canonical.** Older design docs are archived, not merged.
2. The demo and the design docs cover **four deployment profiles**: shared multi-tenant SaaS,
   hybrid (SaaS control plane + customer-VPC data plane), dedicated single-tenant VPC, and
   on-prem/air-gapped — all animated in the System Design → Deployment Scenarios tab.
3. Projects render as a **galaxy of spheres with drill-in** (layer 1), and
4. Row-level relations render as an **interactive drill-in trace** (layer 3).

Built accordingly, and since carried into the MVP: the galaxy → project → topic sphere with its
morph transitions now runs against the real backend in
[`mvp/frontend/src/views/sphere/SphereView.tsx`](mvp/frontend/src/views/sphere/SphereView.tsx),
while `poc/` became the four-graph explainer described above.

Natural next steps: real ingestion behind the Connect screen, a live LLM behind "Ask the
ontology" (it is a scripted demo today — labeled as such in the UI), project-level access
control mockups, and an IoT/alerting demo surface for requirement #5.
