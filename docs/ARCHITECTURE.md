# Manju — System Design

The interactive version of this document is the **System Design** area of the POC webapp
(`poc/`), now two tabs: a **scenario-aware Architecture Explorer** (animated data pulses;
trust-boundary zones recolor/relabel per deployment scenario) and the animated **Deployment
Scenarios** view. The former Tech-Choice Board, Data Flows, Storage Router and Design Notes
tabs were retired from the UI on 2026-07-06 — their full content is preserved in
[`design-notes.md`](design-notes.md). This file is the prose companion so the design survives
outside the app.

## 1. Logical architecture

Two planes, one agentic spine:

- **Control plane (multi-tenant, ours):** operator webapp + desktop client, control-plane API,
  identity (enterprise SSO + SCIM), durable workflow engine for human-in-the-loop onboarding
  (Temporal), programmatic IaC provisioner (Pulumi), secrets vault. It orchestrates and
  provisions — it never holds customer business data.
- **Data plane (one per customer or pooled, depending on tier):** ingestion (ELT + CDC
  connectors, file drop, OCR partner for paper), object landing zone, lakehouse tables +
  analytics engine, document store for messy/OCR data, the **ontology graph store** (the
  semantic layer: typed datasets + typed links + row-level entity joins), vector store for
  GraphRAG, opt-in streaming/IoT tier (broker + stream processing).
- **Agentic layer:** LLM parse + schema inference (paper → typed dataset), the storage router
  (connect-in-place vs ingest-and-store), human review as a first-class step, and the insight
  engine (graph algorithms + GraphRAG with citations).

### Default stack and current alternatives (full board in [design-notes.md](design-notes.md))

| Layer | Default | Alternatives | Note |
|---|---|---|---|
| Ingestion (ELT+CDC) | Fivetran | Airbyte self-host (+Debezium), Estuary | self-host keeps data in-tenant |
| Pipeline orchestration | Dagster | Airflow, Prefect (+OpenLineage) | asset-native lineage |
| App workflows | Temporal | Restate | durable human-in-the-loop onboarding |
| Streaming (opt-in) | Confluent | Redpanda | strictly opt-in per tenant |
| Lakehouse format | Iceberg | Delta (forces Databricks) | dependency propagation modeled |
| Analytics engine | Snowflake | Databricks | |
| Document store | MongoDB Atlas | consolidated multi-model | for OCR'd/messy data |
| Ontology graph | Neo4j Aura | ArangoDB (multi-model), FalkorDB | the semantic core |
| Vector store | standalone (pgvector/Pinecone) | Atlas Vector, in-graph | GraphRAG |
| IaC | Pulumi Automation API | Terraform/OpenTofu, Crossplane | per-customer stacks from code |
| Identity | WorkOS | Auth0, Clerk | SSO + SCIM |
| Secrets | HashiCorp Vault | cloud secrets manager | dynamic, leased creds |
| Runtime | Kubernetes | serverless containers | Crossplane forces K8s |
| LLM | Claude (locked) | — | parse, routing, relationship reasoning, GraphRAG |

### Two storage profiles (cost realism)

The full default stack is right for scale-out tenants but is a heavy per-tenant floor. The
design therefore defines two profiles with an **identical ontology layer** on top:

- **Consolidated profile** (shared SaaS, air-gapped, small tenants): one PostgreSQL instance
  covers relational + document (JSONB) + graph + vector (pgvector) needs. Cheap, on-prem
  friendly, one thing to operate.
- **Scale-out profile** (dedicated VPC, hybrid at scale): lakehouse + warehouse + dedicated
  graph/vector/document stores as per the tech board.

Because the ontology layer is identical, a tenant can graduate from consolidated to scale-out
without re-onboarding.

## 2. Deployment profiles

Same logical architecture, four physical bindings (animated in the app):

| | Shared SaaS ($) | Hybrid · BYOC ($$) | Dedicated VPC ($$$) | Air-gapped ($$$$) |
|---|---|---|---|---|
| Isolation | logical: per-tenant schema + row-level security | physical for data: plane in customer's cloud account | dedicated VPC + stores, BYOK | complete; no route to us |
| Data residency | our cloud, region of choice | customer's own region | pinned region per contract | customer datacenter |
| LLM | shared API behind egress gateway (PII redaction, zero retention) | in-VPC endpoint or self-hosted | per-tenant egress gateway or in-VPC | self-hosted open weights on customer GPUs |
| Ops | fully pooled | we operate control plane; stack runs in their account via cross-account IaC | fully managed by us | on-site deploy, signed offline updates |
| Target | SMBs, pilots | mid-market/enterprise with sovereignty needs | confidential but ops-averse | government, defense, regulated |

Only tenant metadata, health signals and provisioning commands ever cross the hybrid boundary;
raw data and derived insights stay in the customer VPC.

## 3. Security & compliance

- **Authorization mirrors the three data layers:** project-level access (who sees which
  sphere) → dataset-level grants → row/column-level security on entity data.
- **Encryption:** TLS 1.3 in transit, AES-256 at rest, per-tenant keys; BYOK on dedicated
  tiers; secrets in Vault with dynamic leases; least-privilege scoped source credentials.
- **AI-specific controls:** LLM egress gateway (PII redaction + audit + zero-retention API
  terms), prompt-injection filtering on retrieved context, and the rule that **AI-discovered
  relationships are suggestions with confidence — never silent facts** (human review promotes
  them; the UI renders the difference at every layer).
- **Audit:** full audit log of connects, reads, relationship changes, agent actions.
- **Compliance roadmap:** SOC 2 Type II → ISO 27001 → market add-ons (GDPR DPAs, residency
  pinning, sector rules). Air-gapped releases ship SBOMs and signatures.

## 4. Scale & operations notes

- Per-tenant provisioning is code (IaC) — the fleet must be stampable and reproducible; that is
  the prerequisite for the dedicated-VPC tier.
- Lineage end-to-end (asset-native via Dagster, or OpenLineage otherwise); freshness/lag
  tracking per dataset; backfill on schema drift.
- Streaming/IoT is opt-in per tenant to protect the cost floor; alerting/agentic monitors sit
  on the stream tier.
- Known gaps to design next: SLOs + DR/backup policy, ontology schema versioning & migration,
  connector SDK, multi-region strategy, in-product access-control administration.

## 5. Roadmap

- **POC (now):** two authored verticals, three relation layers demonstrated, system design
  explorable, deployment scenarios animated. GraphRAG answers + anomaly call-outs scripted and
  labeled.
- **Pilot:** one real customer, FDE-led onboarding, 5–10 datasets, batch only, live LLM behind
  "ask the ontology", consolidated storage profile.
- **GA:** multi-tenant control plane, opt-in streaming, SSO/SCIM, billing, hybrid + dedicated
  VPC tiers, SOC 2.

Top risks: OCR quality on poor scans, relationship-authoring fidelity, per-tenant infra cost at
low volume, LLM quality gap in air-gapped deployments.
