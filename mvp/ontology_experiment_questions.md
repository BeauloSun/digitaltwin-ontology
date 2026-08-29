# Ontology Connection Experiment — Decisions & Open Questions

> **Purpose.** Two competing designs for Manju's connection/relationship layer, run head-to-head
> on two realistic, messy mock datasets (a mega bank and an expanded cement factory). The goal of
> the prerequisite work is to reach a **data-onboarded state** for both scenarios — clean schema,
> dirty data, no relationships yet — so each team can then apply whatever agentic method or
> algorithm they like, on identical data, for human review.
>
> **Round 1 is answered and condensed into §2–§3 below.** Round 2 open questions are in §4 —
> fill in the `**Answer:**` blocks there.
>
> Status: `Round 1 settled · Round 2 open`
> Created 2026-08-09 · Updated 2026-08-29 · Baseline: branch `poc/mvp` @ `27bba0c`
> Round 1 questions and verbatim answers are preserved in this file's git history.

---

## 1. The two approaches

| Short name | Approach |
|---|---|
| **`algo-catalog`** (Option A) | Pre-determined relationship catalog in the database + deterministic matching/join algorithms + light AI + a forward-deployment engineer configuring relationships with the client. |
| **`llm-native`** (Option B) | An LLM establishes relationships from natural language, run across all datasets to build connections among projects, topics, and entities. |

Use these two names everywhere — no personal ownership is assigned (per Round 1).

Unknown under test: which produces the better relationship graph, and which costs less in API spend.

---

## 2. Settled decisions (Round 1)

### 2.1 Experiment design

| # | Decision |
|---|---|
| **D-01** | **No pre-authored gold standard.** Both approaches produce relationships, load them into the MVP UI, and **humans review the result**. Judgement is "which produced a better semantic/logical digital twin of the client's company". |
| **D-02** | **Two hard metrics captured during the build stage:** (1) token cost to generate all relationships for the whole "client onboarding" run; (2) wall-clock time to generate the full relationship set. |
| **D-03** | **Entity resolution is in scope** for both datasets — same party under different names and different ID schemes (`customer_id` / `beneficial_owner_id` / `beneficiary_id`), plus nulls. |
| **D-04** | **One shared relationship taxonomy exists**, but `llm-native` runs **fully unconstrained** to exploit the model. Novel-but-valid output is credited by human review, not penalised. |
| **D-05** | **Both approaches start from the same already-onboarded, already-modeled entity layer.** Schema is correct and human-reviewed (as if the client onboarded structured SQL/CSV); the *data* is dirty. Schema/topic-template design is **not** part of the contest. |

### 2.2 Data content and shape

| # | Decision |
|---|---|
| **D-06** | **Scale:** bank ≈ 5,000–20,000 entities across the source systems; cement expanded to ≈ 1,000–2,000 entities (from today's 103). Plus high-volume raw rows that are *not* entities. |
| **D-07** | **Relationships are entity-level only.** Raw rows (transactions, telemetry, FX ticks) are **evidence**, never endpoints. No row-level edges. |
| **D-08** | **Connection count is not fixed.** Upper bound is all-pairs; sparse is fine where a connection makes no business sense. |
| **D-09** | **Unstructured share:** bank **10%**, cement **40%** of evidence lives only in free text. |
| **D-10** | **Language: full English** for both datasets. |
| **D-11** | **Noise model adopted as specified** — see §3. Record-level defects capped at a **10% union of rows**; entity-identity defects on a separate per-entity denominator (duplicates 8% bank / 5% cement; ID-scheme mismatch 5%). Three tiers, deterministic seed, defect ledger emitted. |
| **D-12** | **Bank systems:** customer information, accounts, debits/credits, loans, CDS, market & stocks, OTC trading, derivatives, secured funding, MLO outflow, liquidity metrics, credit metrics, intercompany loans, deposits, HR, real estate, FX rates, private wealth management. Overlaps: multiple beneficial IDs per customer; PWM entities partially masked (**security deferred — both methods get identical full access**); FX rates vary daily; the same instrument listed on multiple exchanges under different identifiers; small gaps from global time-zone differences. |
| **D-13** | **Cement expansion:** truck scale, thermometers, more trucks/workers/furnaces, client records, raw-material providers, accounting/profitability, truck maintenance schedules, construction-site and delivery schedules, driver schedules and absence records. Mess: GPS latency producing inconsistent coordinates, simulated hardware breakdowns, inaccurate or missing weighing values flagged as human input. |

### 2.3 Infrastructure and logistics

| # | Decision |
|---|---|
| **D-14** | **Output review happens in the MVP UI** — two tabs, sphere format, one per approach. The UI must let a human judge which is better **and record a reason**. Verdicts stored in a simple SQL table in the backend. |
| **D-15** | **Both approaches must emit confidence, evidence, and rationale** per proposed relationship. A deterministic algorithm must still emit deterministic calculation logs. Output format and storage are each team's choice. |
| **D-16** | **Bulk load directly into PostgreSQL in batches** — no HTTP API round-trip for seeding. |
| **D-17** | **Existing demo data is disposable.** Anything not reused by the new datasets may be deleted. |
| **D-18** | **Cost accounting:** each team fills in a YAML of token unit costs for their model before starting. **Human time is not counted** — only API spend. Quality of the resulting ontology is weighed alongside cost. |
| **D-19** | **No owners, no deadlines.** Work happens as people have time. Refer to approaches by short name only. |

### 2.4 Reconciliation note

A2 said "around 5% broken"; §3's table is more specific and **supersedes** it — the record-defect
union lands at ~8–9% of rows, with entity-identity defects budgeted separately. Same intent,
sharper numbers.

---

## 3. The noise model (settled)

**Two separate denominators.** Record defects and identity defects do not compete for the same rows.

- **Record budget:** at most **10% of rows** in any source table carry at least one defect.
  Per-type rates sum to ~12% of *defect instances*, but defects are allowed to **cluster** (one bad
  migration batch damages the same rows repeatedly, as in real life), so the union lands at ~8–9%.
  The generator enforces the 10% cap.
- **Identity budget:** measured **per entity**, so duplicates can run hotter without consuming the
  record budget.

**Table 1 — record-level defects** (`medium` tier)

| # | Noise type | Applied per | Rate | Notes |
|---|---|---|---|---|
| 1 | Conflicting value for the same fact across systems | entity in 2+ systems | 2.0% | address / DOB / legal name disagree |
| 2 | Missing value where one is expected | field occurrence | 2.0% | `null`, empty, `"N/A"`, `"UNKNOWN"`, `"-"` |
| 3 | Dangling or typo'd foreign key | FK occurrence | 1.5% | 1.0% point at nothing, 0.5% at a wrong-but-existing row |
| 4 | Stale record (true ~2 years ago) | entity | 2.0% | closed account still `active`, departed employee still rostered |
| 5 | Plausible-but-wrong value | field | 1.0% | right shape, wrong content — hardest class |
| 6 | Orphan / test / migration junk rows | table rows | 1.0% | `TEST CUSTOMER 01`, `zzz_delete_me`, `1900-01-01` |
| 7 | Fact only in free text, never in a column | entity with a text field | 2.0% | on top of D-09's by-design text share |
| 8 | Within-system format anomaly | formattable field | 0.5% | hand-entered oddity inside a consistent system |
| | **Sum of instances** | | **12.0%** | **union after clustering ≈ 8–9% of rows** |

**Table 2 — entity-identity defects** (per entity)

| # | Noise type | Applied per | Rate | Notes |
|---|---|---|---|---|
| 9 | Duplicate entity with name variant | entity | **8.0%** bank / 5.0% cement | `Acme Corp` / `ACME Corporation` / `Acme Crop`; 1–3 variants |
| 10 | Same party under a different ID scheme | entity in 2+ systems | **5.0%** | `customer_id` / `beneficial_owner_id` / `beneficiary_id` disagree |

**Systemic by design — generated, but NOT counted as defects:** cross-system format divergence
(dates `DD/MM/YYYY` vs ISO, cents vs yuan, `SURNAME, Given` vs `Given Surname` — 100% consistent
*within* each system); no shared customer key across systems; the D-09 free-text share.

**Tiers:** `clean x0.25` · `medium x1.0` (default) · `nasty x2.5`. Same seed and same underlying
data across tiers, so degradation curves are comparable.

**Determinism:** `seed = hash(dataset, tier, spec_version)`, one RNG stream per noise type so
retuning one type does not reshuffle the others. The generator emits `defects.jsonl` — record id,
field, defect type, corrupted value, **true value** — which makes datasets exactly reproducible and
lets us ask afterwards which specific errors each approach tripped on.

---

## 4. Round 2 — open questions

Everything below blocks either the generator or the review harness. Group D must be answered before
data generation starts; Group E before the experiment can be judged; Group F is platform work we
must scope.

---

## Group D — Data architecture

### D-Q1. Where do high-volume non-entity rows physically live? **(blocker)**

D-07 says transactions, FX ticks and telemetry are *evidence*, not entities. But Manju has nowhere
to put them: a Topic stores one row per **Entity** in a `topic_data.*` table, and `StorageKind`
accepts **`sql` only** (`manju_backend/ports/definition_model.py:22-24`). Millions of transaction
rows cannot become entities without destroying the D-06 scale target — and if they live nowhere,
neither approach can use them as evidence at all.

> **Recommendation.** Create a separate, read-only **`source_*` PostgreSQL schema** in the same
> database, mirroring what the client's actual source systems look like — `source_corebank.txn`,
> `source_fx.rate_daily`, `source_iot.sensor_reading`, etc. Both approaches get full read access.
> Manju's `manju` / `topic_data` schemas hold only the entity layer. This matches D-05's story
> ("the client has onboarded their data"), keeps entity counts honest, and needs **zero backend
> change**.

**Answer:**

```

```

---

### D-Q2. Is there a time dimension, and what is the "as-of" policy?

Daily FX rates, telemetry drift, maintenance schedules, delivery schedules, driver absences and the
"stale record" defect all imply a time axis. But a Manju Entity holds **current state only** — no
validity interval, no history, no temporal edge.

> **Recommendation.** Fix a single **as-of date** for the whole dataset (e.g. `2026-06-30`). The
> entity layer is a snapshot at that instant; all time-series lives in the `source_*` tables as
> evidence with real timestamps. Relationships are therefore "true as of the snapshot date", and
> D-11's stale-record defect means "this row disagrees with the snapshot". Temporal relationships
> ("was a customer in 2023") are out of scope for round one.

**Answer:**

```

```

---

### D-Q3. Where does the unstructured text live? *(answering your B7 question directly)*

**MongoDB and MinIO are already running** in `manju_database/compose.yaml` (lines 92 and 121), and
both adapters are implemented and tested (`manju_database/mongodb/document_store.py`,
`manju_database/s3/object_store.py`). MinIO **is** already a locally-hosted S3-compatible object
store, with a bucket-init job. So the infrastructure exists — but neither adapter is wired into the
API (`manju_backend/composition.py` imports neither), and using Mongo as *Topic storage* is blocked
by the `StorageKind` enum, which would need a backend change plus a new adapter path.

Three options, increasing cost:

1. **Text properties only** — long text on entities. Works today, zero backend change.
2. **Text properties + MinIO for original documents** — scanned contracts, PDF-ish blobs and raw
   log files land in MinIO; entities carry a text excerpt plus the object key. Uses existing infra,
   no `StorageKind` change, because the object store is read directly rather than through Topic
   storage.
3. **Full document-storage wiring** — extend `StorageKind`, compose the Mongo adapter, add the
   document Topic path. Real backend work, and it changes product code for an experiment.

> **Recommendation. Option 2.** Cement at 40% unstructured (D-09) genuinely benefits from real
> documents, and MinIO is free to use since it is already up. Skip option 3 — wiring document Topic
> storage is product work the experiment does not need, and it would put schema changes on the
> critical path.

**Answer:**

```

```

---

### D-Q4. Bank scope: final entity count, and which systems are phase 1?

D-12 lists **18 source systems**, several of which are deep domains on their own (CDS, OTC
derivatives, secured funding, MLO outflow, liquidity/credit metrics). Modelling all 18 at realistic
fidelity is a very large generator, and thin fake versions of the exotic ones would add volume
without adding relationship signal.

> **Recommendation.** Pick **12,000 entities** (mid-range of D-06). Phase 1 = the 10 systems that
> carry the most cross-system identity and relationship signal: customer information, accounts,
> debits/credits, deposits, loans, market & stocks, FX rates, HR, real estate, private wealth
> management. Phase 2 (only if phase 1 lands well): CDS, OTC trading, derivatives, secured funding,
> MLO outflow, liquidity metrics, credit metrics, intercompany loans.
> Rationale: entity resolution and relationship richness live in the customer / account / loan /
> PWM cluster; the trading-desk systems mostly add instrument-level volume, which D-07 already
> classifies as evidence rather than entities.

**Answer:**

```
(final bank entity count:)

(phase 1 systems:)

```

---

### D-Q5. Does the expanded cement dataset keep the existing 44 entity IDs?

The digital-twin view hard-binds **44 specific `ent-*` IDs**
(`mvp/frontend/src/views/twin/sceneConfig.ts:49-145`). D-17 says existing data is disposable, but
D-13 says the cement expansion builds *on* the existing sources — so those IDs could survive for
free.

> **Recommendation.** Keep the 44 IDs and their names in the expanded cement dataset. It costs
> nothing at generation time and keeps the twin view working; otherwise `sceneConfig.ts` needs
> rewriting before anyone can look at the cement result in 3D.

**Answer:**

```

```

---

### D-Q6. What connection density are we planting evidence for?

D-08 sets no target, which is right for the *output*. But the generator still needs a density to
aim at when planting evidence, otherwise the bank dataset could imply 200 relationships or 200,000
— a 1000x swing in how much work each approach faces and how much a human can review.

> **Recommendation.** Target an average of **4–8 discoverable relationships per entity**
> (≈50k–95k for a 12k-entity bank, ≈8k for cement). Skewed, not uniform: a few hub entities with
> hundreds of edges, a long tail with one or two, and a deliberate slice with none.

**Answer:**

```

```

---

## Group E — Evaluation

### E-Q1. How do humans review tens of thousands of relationships? **(blocker)**

D-01 makes human review *the* quality metric, and D-14 gives it a UI. But at D-Q6 density nobody
can eyeball ~50k edges, and "which sphere looks better" is not reproducible between reviewers.
Without a protocol the experiment produces two demos and an opinion.

> **Recommendation.** Three layers, all recorded in the verdict table:
> 1. **Holistic score** — reviewer explores both spheres freely and scores each 1–5 on a short
>    rubric (are the relationship types meaningful; is the graph navigable; does it look like this
>    business), with a written reason. This is D-01 / D-14 as you described it.
> 2. **Stratified sample** — the harness draws a fixed random sample (e.g. 200 edges per approach,
>    stratified by relationship type) and reviewers mark each correct / wrong / unclear. Same
>    sample size for both, drawn with the dataset seed so it is reproducible. Yields a real
>    precision number without reviewing everything.
> 3. **Probe questions** — 20–30 business questions written *before* the run ("which customers are
>    exposed to counterparty X", "which trucks served site Y last month", "who approved loan Z").
>    Each approach's graph either answers them or does not. This measures recall on the things that
>    actually matter, and is the closest thing to an objective score available without a gold
>    standard.

**Answer:**

```
(holistic rubric: yes / no)

(stratified sample size:)

(probe questions: yes / no — who writes them:)

```

---

### E-Q2. Do we keep the generator's latent truth graph as a sealed reference?

D-01 rules out a pre-authored gold standard as the *judging* mechanism — accepted. But the
generator cannot produce coherent data without knowing what is true: to write a loan row linking a
customer to collateral, it must already "know" that relationship. That latent truth exists whether
or not we save it.

> **Recommendation.** Save it, seal it, and **do not** show it to reviewers or either team until
> human scoring is complete. It costs nothing (the generator holds it in memory anyway), it cannot
> bias human judgement while sealed, and afterwards it answers questions the human review cannot —
> what did *both* approaches miss, which noise type caused which miss, and was the probe-question
> set fair. If it turns out to be misleading, we simply never publish it.

**Answer:**

```

```

---

### E-Q3. Who authors the taxonomy `algo-catalog` uses, and what context do both teams get? **(fairness)**

D-04 gives `algo-catalog` a pre-determined catalog while `llm-native` runs unconstrained. If we hand
`algo-catalog` a taxonomy derived from the generator's truth, it wins by construction. If we hand it
nothing, it cannot start.

> **Recommendation.** Building the catalog **is** `algo-catalog`'s method (that is the FDE story),
> so its team authors it — but from the same starting material `llm-native` gets: a written
> **business context brief** per dataset (what the company does, what each source system is for,
> what the schema means) plus full data access. The brief is authored by whoever writes the
> generator spec, published to both teams simultaneously, and contains **no relationship list**.

**Answer:**

```

```

---

### E-Q4. When is each approach "done"?

D-02 measures token cost and wall-clock time to build "all" relationships — but an LLM pass can
always run again and find more, while an algorithm terminates immediately. Without a stopping rule
the two numbers are not comparable.

> **Recommendation.** Each team declares done and stamps a timestamp; additionally cap the run at a
> fixed API budget (see D-18's YAML) so an unbounded `llm-native` loop cannot buy its way to a
> better score. Record both "budget spent" and "budget cap", so we can see whether a run was
> budget-limited or genuinely converged.

**Answer:**

```
(stopping rule:)

(API budget cap per approach:)

```

---

## Group F — Platform prerequisites

### F-Q1. What is the review harness architecture? **(blocker — biggest build item)**

D-14 and D-15 together require: two sphere views side by side, per-relationship confidence, evidence
and rationale, and a SQL-stored human verdict. None of that exists — `manju.connections` has no
confidence, rationale or usable provenance field (`manju_database/postgresql/schema.py:460`), and
the API has no proposal concept.

> **Recommendation.**
> - **Two databases, one per approach**, sharing a byte-identical base entity layer. Each approach
>   loads its own connections into its own database, so both render in the existing sphere view
>   with zero product change and no risk of one polluting the other.
> - **Side table `experiment.connection_proposal`**, keyed by the connection triple, holding
>   confidence, rationale, evidence pointers and the approach's own free-form log payload. Keeps
>   confidence/rationale out of the product schema while making them renderable.
> - **Verdict table `experiment.review_verdict`** — reviewer, dataset, mode (holistic / sampled
>   edge / probe question), target, score, reason, timestamp.
> - **UI:** a dataset/approach switcher plus a verdict panel on the existing sphere view rather
>   than a new view — the sphere already exists (`mvp/frontend/src/views/sphere/`).

**Answer:**

```
(two databases or one:)

(proposal + verdict tables as described:)

(UI: extend sphere view / build separate compare page:)

```

---

### F-Q2. Confirm the starting state has zero relationships

D-05 says both approaches start from "already connected but not cleaned data". Reading that as: the
*source data* keeps its natural foreign keys and shared columns, but **Manju itself contains no
Connections** beyond the two system hierarchy types — building them is the whole contest.

> **Recommendation.** Confirm this reading. Seeded state = projects + topics + templates + entities
> + properties, plus `project_contains_project` / `topic_contains_topic` hierarchy only. Zero
> business connections.

**Answer:**

```

```

---

### F-Q3. Semantic cards and embeddings — pre-generate, or leave to each approach?

Every resource loaded through the normal path triggers an LLM summary and an embedding. For 12k
bank entities that is ~12k Qwen calls per reset, before either approach has done anything. But
`llm-native` may well *want* embeddings, and `algo-catalog` may not.

> **Recommendation.** Bulk load with card/embedding generation **off** (D-16 already bypasses the
> API, so this is the default). Each approach may then run the semantic pipeline itself if its
> method needs it — and **those tokens count against that approach's budget**. Cheaper and fairer:
> whoever needs embeddings pays for them, which is exactly the cost question the experiment asks.

**Answer:**

```

```

---

### F-Q4. Frontend is hard-coded to one org — needs to become dataset-aware

`mvp/frontend/src/config.ts:6-9` hard-codes `ORG = { name: 'Mock Cement Factory' }`, plus 10 colour
and 3 icon overrides keyed to the demo's `proj-*` / `top-*` IDs, and `TwinView.tsx:296` carries a
literal "Mock Cement Factory" header. With two datasets and two approaches this must become
configuration.

> **Recommendation.** Move org name, colours and icons into a per-dataset config selected at
> runtime. Small and mechanical, but on the critical path for D-14's two-tab review UI.

**Answer:**

```

```

---

## 5. Prerequisite build list (derived from settled decisions)

Regardless of the Round 2 answers, reaching "data-onboarded status" needs:

1. **Dataset specs** — `bank_dataset_concepts.md`, `cement_dataset_concepts.md`: entity types,
   topic/template design, per-system schemas, evidence design, noise application points.
2. **Business context briefs** — one per dataset, published to both teams (E-Q3).
3. **Deterministic generator** — emits raw `source_*` tables, the Manju entity layer, the free-text
   corpus, `defects.jsonl`, and (if E-Q2 is yes) the sealed reference graph.
4. **Bulk loader** — direct-to-PostgreSQL batch load, cards/embeddings off (D-16, F-Q3).
5. **Review harness** — proposal + verdict tables, dataset/approach switcher, verdict panel (F-Q1).
6. **Frontend config extraction** — dataset-aware org/colour/icon config (F-Q4).
7. **Cost YAML template** — token unit costs per model, per approach (D-18).
8. **Experiment protocol doc** — the Group E answers written up as the scoring procedure.

Items 1–4 are generation-side and can start as soon as Group D is answered. Items 5–6 are the
review-side build and can proceed in parallel once F-Q1 is decided.

---

## Appendix — open items outside this experiment

From the documentation audit that produced this file. Not blockers:

- `mvp/frontend/src/api/v1/capabilities.ts:18,45` hard-codes `askEngine: 'simulated'` although Ask
  now performs real generation.
- `mvp/README.md`'s manual setup path never starts `embedding-model-init` (it sits behind a compose
  profile), then instructs the reader to check its logs.
- `backend_design_cn.md` describes a different architecture from `backend_design_en.md` under the
  same version stamp; no banner says which is current.
- The 6 unused AI candidate suggestions in `cement_factory_fixture.mjs:1593-1654` carry confidence
  and rationale — a ready-made shape reference for what proposals should look like (D-15).
