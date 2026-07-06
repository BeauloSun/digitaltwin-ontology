# Manju — Design Notes (retired from the POC UI)

> On 2026-07-06 the POC's System Design area was slimmed down to two tabs:
> **A1 Architecture Explorer** (now scenario-aware) and **A2 Deployment Scenarios**.
> The Tech-Choice Board, Data Flows, Storage Router and editable Design Notes tabs were
> removed from the UI — a demo doesn't need long-form documentation on screen. Their full
> content is preserved here for review. The interactive dependency logic still lives in
> `poc/src/App.jsx` (`DECISIONS()` / `resolve()`), which continues to label the architecture
> diagram's nodes.

---

## 1. Tech-Choice Board

Every layer exposes curated, business-feasible options. Swapping a choice propagates
downstream (see dependency rules at the end). **Bold** = default.

| Layer | Options | Rationale / trade-off |
|---|---|---|
| Ingestion · ELT + CDC | **Fivetran** · Airbyte (self-host) · Estuary Flow | Fivetran: managed, broadest catalog, zero infra / higher per-row cost. Airbyte: open-source, data stays in-tenant, pairs with Debezium CDC / one more deployment to run. Estuary: streaming-CDC, one tool for batch + real-time / smaller catalog. |
| Data-pipeline orchestration | **Dagster** · Airflow · Prefect | Dagster: asset-centric with native lineage — ideal for the ontology asset graph / learning curve. Airflow: ubiquitous, easy hiring / task-centric, needs OpenLineage/Marquez. Prefect: pythonic, light / same lineage caveat. |
| App-workflow orchestration | **Temporal** · Restate | Temporal: durable execution for long human-in-the-loop onboarding, battle-tested / a cluster to run. Restate: single binary, fast to stand up / younger ecosystem. |
| Streaming backbone (opt-in) | **Confluent (Kafka)** · Redpanda | Confluent: richest connector + ksqlDB ecosystem / premium pricing at low volume. Redpanda: Kafka-compatible, ZooKeeper-free, BYOC / smaller managed ecosystem. |
| Lakehouse table format | **Apache Iceberg** · Delta Lake | Iceberg: vendor-neutral, broad engine support / needs a REST catalog. Delta: mature on Databricks, UniForm interop / nudges the warehouse to Databricks. |
| Warehouse / analytics engine | **Snowflake** · Databricks | Snowflake: low-ops elastic, pairs with Iceberg + Open Catalog / compute cost at scale. Databricks: lakehouse + Unity Catalog + ML in one / forces Delta. |
| Document store | **MongoDB Atlas** · Consolidated (multi-model) | Mongo: flexible schema for OCR'd ledgers, Atlas Vector built in / separate store. Consolidated: fold docs into the graph store — only valid with ArangoDB. |
| Ontology graph store | **Neo4j Aura** · ArangoDB · FalkorDB | Neo4j: mature graph algorithms + native vector index / doc + vector separate. Arango: multi-model consolidates the data plane / fewer graph-algo libraries. Falkor: in-memory, very low latency / smaller ecosystem. |
| Vector store · GraphRAG | **Standalone (pgvector / Pinecone)** · Atlas Vector · In-graph | Standalone: dedicated ANN, independent scaling / one more service. Atlas: reuse the doc store (requires Mongo). In-graph: vectors next to the graph / couples scaling. |
| IaC · provisioning | **Pulumi Automation API** · Terraform/OpenTofu · Crossplane | Pulumi: IaC as a library driven by the agent — best for per-customer stacks. Terraform: industry standard / remote state backend. Crossplane: K8s-native control loops / forces Kubernetes runtime. |
| B2B identity | **WorkOS** · Auth0 · Clerk | WorkOS: enterprise SSO + SCIM out of the box / per-connection pricing. Auth0: mature, flexible / SSO+SCIM at higher tiers. Clerk: fast DX / younger on enterprise SCIM. |
| Secrets | **HashiCorp Vault** · Cloud Secrets Manager | Vault: dynamic leased secrets, cloud-agnostic / a cluster to operate. Managed: nothing to run / less dynamic-secret depth. |
| Control-plane runtime | **Kubernetes** · Serverless containers | K8s: portable, required by Crossplane / cluster ops. Serverless (Fargate/Cloud Run): cheaper at low scale / incompatible with Crossplane. |

**Locked picks (not up for swap in the POC):**
- **Primary LLM — Claude**: OCR-JSON parsing, schema inference, relationship reasoning, storage routing and GraphRAG — one model across the spine.
- **Sphere renderer — canvas/Three.js-style projection**: the signature rotatable data-topology sphere.
- **OCR — contracted partner API**: black-box with a fixed JSON contract.

**Dependency rules** (`resolve()` in `App.jsx`, still active):
- Crossplane ⇒ runtime forced to Kubernetes (conflict-level).
- Databricks ⇔ Delta Lake (either choice forces the other; Snowflake pairs with Iceberg).
- ArangoDB ⇒ documents consolidated into the graph store ⇒ vectors in-graph.
- Atlas Vector requires MongoDB as the document store, else falls back to in-graph.

## 2. Data Flows (the four pillars)

**Pillar 1 — Connect · OCR · Parse:** capture source (Excel/CSV, DB/S3, paper scan) →
OCR partner returns JSON → Claude turns OCR JSON into a typed dataset + inferred schema →
FDE + SME human review, correct schema/keys/types, commit → dataset lands in the scoped
object zone (S3 landing).

**Pillar 2 — Describe → Ontology:** per-dataset guard-railed description → relationship
templates ("A feeds B on key with cardinality") + free text → LLM emits typed objects, link
types, join keys → typed links written to the graph store → 3D sphere renders (islands
allowed).

**Pillar 3 — Storage Route → Provision:** profile the dataset (source type, structure,
volume, freshness, residency) → router decides connect-in-place vs ingest-and-store + target
store (Claude + rules) → plan preview → provisioner creates managed resources in the customer
stack → credentials wired via the vault, health verified.

**Pillar 4 — Continuous Ingestion:** pick mode (re-scan paper, file drop, DB CDC, batch ELT,
IoT) → scheduled jobs or log-based CDC capture changes → optional streaming tier
(broker → stream processing) → idempotent upserts into lakehouse/doc store → freshness & lag
tracked, backfill on schema drift.

## 3. Storage Router (decision logic)

Inputs: source type (paper / database / S3 / SaaS / loose files), structure quality (messy /
semi / clean), volume (low / mid / high), freshness need (batch / near-real-time / streaming),
residency constraint (none / must stay in source / region-locked).

- **Connect in place** when the source is already a governed modern store (DB / S3 / SaaS),
  structure is at least semi-clean, **and** a residency constraint exists → scoped read-only
  credentials (read replica / read-only bucket / scoped token); no new managed storage;
  lineage references the external source.
- **Ingest & store** otherwise. Messy or paper sources → document store (OCR'd, irregular,
  evolving schema). Clean relational at volume → lakehouse tables + warehouse.
- Ingestion mode follows freshness: streaming → broker + stream processing; near-real-time →
  CDC (Debezium on the self-host path); paper → scheduled re-scan; default scheduled batch ELT.

## 4. Design Notes (rendered with default tech choices)

**Ontology model.** Datasets become typed objects; natural-language relationships become
typed links (feeds, consumed-by, same-entity, aggregated-into, references) with a join key,
cardinality and a confidence score. The graph lives in Neo4j Aura, with documents in MongoDB
Atlas. Links are versioned so the ontology can evolve without losing lineage.

**Storage consolidation.** Relational/analytic data sits on Apache Iceberg queried by
Snowflake; a separate Open Catalog (Polaris) governs Iceberg metadata. Messy/doc data is in
MongoDB Atlas; embeddings in a standalone vector store.

**Provisioning & tenancy.** Each customer gets a dedicated single-tenant data plane,
provisioned and torn down by the shared control plane using Pulumi Automation API (IaC as a
library driven by the onboarding agent). Control-plane runtime: Kubernetes.

**Lineage & ops.** Fivetran provides managed connectors and CDC. Dagster gives asset-native
lineage end-to-end. Every dataset and link is traceable source-to-insight.

**Security & tenancy.** Per-tenant isolation with least-privilege scoped credentials.
Identity via WorkOS (enterprise SSO + SCIM). Source and resource secrets in a self-hosted
HashiCorp Vault with dynamic, leased secrets. Encryption in transit and at rest; full audit
logging; PII tagging carried on the ontology.

**Security & compliance.** Authorization is layered like the data: project-level access (who
sees which sphere), dataset-level grants, and row/column-level security for entity data — the
same three layers the ontology models. Encryption everywhere (TLS 1.3, AES-256), per-tenant
keys with BYOK on dedicated tiers. AI-specific controls: an LLM egress gateway with PII
redaction + zero-retention API terms, prompt-injection filtering on retrieved context, and
AI-written relationships always landing as reviewable suggestions — never silent facts.
Compliance roadmap: SOC 2 Type II → ISO 27001 → industry add-ons (GDPR DPAs, residency
pinning) per market.

**Deployment profiles.** One logical architecture, four physical bindings (kept live in the
POC's Deployment Scenarios tab): shared multi-tenant SaaS on a consolidated Postgres stack;
hybrid BYOC where IaC provisions the data plane inside the customer's cloud account; dedicated
single-tenant VPC with BYOK; fully air-gapped on-prem with a self-hosted LLM and signed
offline updates. Tenants can graduate between profiles because the ontology layer is identical.

**Cost & right-sizing.** Traditional firms are often low-volume — default to simple scheduled
batch. The streaming/IoT tier (Confluent + Flink) is strictly opt-in, reserved for customers
with real-time sensors or high event volume.

**Phased plan & risks.** POC: cement + lamp anchors on mock data. Pilot: one real customer,
FDE-led onboarding, 5–10 datasets, batch only. GA: multi-tenant control plane, opt-in
streaming, SSO/SCIM, billing. Top risks: OCR quality on poor scans, relationship-authoring
fidelity, per-tenant cost at low volume.

**Glossary.** Ontology — typed graph of datasets + relationships (the semantic layer).
Control plane — multi-tenant orchestrator. Data plane — one customer's isolated stack.
Storage router — decides connect-in-place vs ingest-and-store. GraphRAG — retrieval over
graph paths for cited NL answers.
