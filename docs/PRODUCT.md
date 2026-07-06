# Manju — Product

## Positioning

A **data ontology platform for traditional businesses**, delivered with a Forward-Deployed
Engineer (FDE). Customers are firms whose data reality is messy and heterogeneous: random
Excels and CSVs, ad-hoc Access/MySQL, ERP exports, files in S3, SaaS apps — and often paper:
hand-written ledgers, shift logs, forms. Manju connects all of it into a typed, navigable
ontology with an AI agent at the core.

**We sell outcomes, not infrastructure:** understand your own data, find the bottlenecks and
silos, trace problems to root causes, cut costs, and automate monitoring of the physical world.

## The five product pillars

1. **Agent at the core.** Users ask questions in natural language; the agent answers with
   evidence citations that link straight into the ontology (GraphRAG over the typed graph).
   Manual browsing is always available — the agent is an accelerator, not a gate.
2. **Understanding, not just storage.** Every dataset carries schema, sample rows, ownership,
   freshness, storage target and its position in the relationship graph. Derived insights —
   structural bottlenecks (betweenness), blast radius, silos, multi-hop anomaly traces — are
   computed from the graph itself.
3. **Practical advice.** The end goal is recommendations grounded in the customer's real data:
   where a data-quality investment pays off most, which supplier batch is driving warranty cost,
   which shift pattern correlates with downtime.
4. **Effortless onboarding, customizable visualization.** Connect a database with scoped
   read-only credentials, drop files, or scan paper (OCR partner → LLM parse → human review →
   commit). Relationships come from guard-railed templates *and* AI discovery, both reviewable.
5. **Physical world included.** IoT devices stream into an opt-in real-time tier; users define
   intent-based agentic monitors that watch streams and trigger warnings/actions.

## The three-layer relation model

This is the backbone of the product (see also the root README):

### Layer 1 — Project ↔ Project (context)

A company's business decomposes into **projects**: product lines / BAU, new initiatives,
monitoring & incident response, one-off programs. Each project contains all the data sources it
needs — structured, semi-structured and unstructured.

**Key rule: dataset membership is non-exclusive.** Datasets are resources. The same employee
table serves Plant Operations *and* Predictive Maintenance; templates from one IPO project serve
the next one. The platform never forces a dataset into exactly one project — users get full
flexibility, and shared datasets are first-class (they are how projects relate to each other).

*POC:* the galaxy view renders one sphere per project; shared datasets appear in every sphere
they belong to, marked with a ring and joined by dashed arcs. Insights recompute per project
scope after drill-in. An "All datasets" view shows the whole-firm union.

### Layer 2 — Dataset ↔ Dataset (semantics)

Within and across projects, datasets are connected by **typed links**: `feeds`, `consumed_by`,
`same_entity`, `aggregated_into`, `references` — each with a join key, cardinality and a
confidence score. Sources of links:

- **Humans** — the team that works on a project connects the data they use daily and declares
  relationships through guard-railed templates plus free-text notes the LLM types.
- **AI** — the agent reads metadata, profiles real data (e.g. by executing queries through
  MCP-style connectors), and proposes relationships with confidence scores. Proposals are
  reviewable; nothing becomes a "fact" silently.

*POC:* the ontology sphere; the Describe Relationships screen adds typed links live.

### Layer 3 — Row ↔ Row (entities)

Users can optionally relate specific rows / primary keys across datasets — and so can the AI:

- a **client** entity → every order of that client in the orders table → dispatches → ledger;
- an **employee** → their shift-roster rows, the kiln logs they wrote, and their payslip PDFs
  stored in S3 (path-convention pinned);
- a **warranty claim** → RMA → sales order → BOM → the exact supplier component batch that
  incoming inspection flagged.

*POC:* row-level traces. In a dataset's detail panel, traceable sample rows are highlighted;
clicking one (or a trace chip) opens the row-relation graph. Solid cyan edges are human-pinned
key joins; dashed amber edges are AI-inferred and show confidence.

## Demo businesses

Two fully-authored verticals live in [`poc/src/data/manju.js`](../poc/src/data/manju.js):

- **Meridian Cement Works** (🏭) — 20 datasets, 4 projects: Plant Operations · BAU, Energy
  Efficiency Initiative, Predictive Maintenance, Export Expansion. Row stories: Customer 360
  (BuildRight Ltd), Asset trace (Kiln Line 2), Employee (R. Okonkwo, incl. S3 payslips).
- **Lumen Vesta Lighting** (💡) — 25 datasets, 4 projects: Manufacturing Ops · BAU, Warranty
  Root-Cause Program, New Product Introduction, Supply-Chain Resilience. Row stories: warranty
  root-cause to supplier batch SB-PWR-1180, Distributor 360, Machine trace (Molder 04).

## What's real vs scripted in the POC

- **Computed live from the graph:** bottleneck (betweenness centrality), blast radius
  (downstream closure), silo detection, per-project scoping, relationship add/remove.
- **Scripted (and labeled "scripted demo" in the UI):** the anomaly call-outs and the GraphRAG
  answers. They cite real nodes but are authored, not generated. Replacing them with a live LLM
  is a known next step.
