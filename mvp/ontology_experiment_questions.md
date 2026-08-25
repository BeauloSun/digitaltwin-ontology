# Ontology Connection Experiment — Decision Questions

> **Purpose.** Our team has two competing ideas for how Manju builds the connection/relationship
> layer of the ontology. We want to run a head-to-head experiment on two realistic, messy,
> large-ish mock datasets (a mega bank and an expanded cement factory). This file collects every
> question we need to answer *before* generating data, with space to fill in decisions.
>
> **How to use.** Fill in the `**Answer:**` block under each question. Where you agree with the
> recommendation, "agree" is a complete answer. Once Group A is filled in, we can write the
> dataset specs (`*_concepts.md`) and only then start generating.
>
> Status: `DRAFT — awaiting answers`
> Created: 2026-08-09 · Baseline: branch `poc/mvp` @ `27bba0c`

---

## 0. The two approaches under test

**Option A — Algorithmic + curated catalog.**
A pre-determined relationship catalog in the database, deterministic matching/join algorithms,
a bit of AI at the edges, and a forward-deployment engineer working with the client to configure
the relationships their business needs.

**Option B — LLM-native.**
An LLM establishes relationships from natural language, run across all datasets to build
connections among projects, topics, and entities.

Unknown: which produces better relationship quality, and which costs less (compute + human time).

---

## 1. What the codebase gives us today (constraints on the experiment)

Verified against `mvp/manju_database` and `mvp/manju_backend` at `27bba0c`. These facts shape
several questions below, so they are recorded here rather than re-derived later.

**Connections**
- Identity is the structural triple `(source_resource_id, connection_type_resource_id, target_resource_id)`
  — `manju_database/postgresql/schema.py:460`. There is **no connection ID**.
- There is **no confidence field, no candidate/proposal state, and no rationale field**.
  `provenance_refs` exists in the schema but is **never populated through the API**
  (`manju_backend/application/modeling.py:555`).
- Every connection today is **manually authored** (API/seed script) or **derived from hierarchy**
  (`parent_project_resource_id` / `parent_topic_resource_id` → the two reserved system
  ConnectionTypes). Nothing rule-based or LLM-inferred writes connections.
- ConnectionTypes are customer-created, but must map to one of **15 closed structural signatures**
  (`manju_backend/ports/definition_model.py:75-92`) — e.g. `directed_entity_to_entity`,
  `directed_entity_to_project`. The *structure* is governed; the *business meaning* is free.
- Connections are written to PostgreSQL, then projected to Neo4j as `CONNECTION` edges by a worker.
  Without the connection projection worker running, connections are invisible in the graph API.

**Existing mock data (the cement factory)**
- `mvp/scripts/cement_factory_fixture.mjs` — 3 projects, 7 topics, **103 entities**,
  809 property values, **123 connections**, 6 connection types + 1 membership type.
- The fixture *also* contains 16 declared data sources and 6 AI "candidate" suggestions with
  confidence and rationale — but `seed_demo.mjs` **deliberately skips both** (no product surface).
- Data is clean, internally consistent, and hand-authored. It is a demo, not a test corpus.

**Ingestion**
- The only paths in are one-resource-at-a-time HTTP writes, and the browser CSV wizard
  (parses client-side, capped at **300 rows**). No server-side ingestion, no file landing zone,
  no connectors. MongoDB and S3 adapters exist but are **not composed into the API**.
- Topic storage supports **SQL only**; property kinds are text / integer / decimal / boolean /
  date / datetime.

**Cost and blast radius**
- Every seeded resource triggers a semantic card (LLM summary) and an embedding. Seeding 20k
  entities = ~20k Qwen calls unless the pipeline is made optional per profile.
- The digital-twin frontend view is **hard-bound to 44 specific `ent-*` fixture IDs**
  (`mvp/frontend/src/views/twin/sceneConfig.ts`), so changing those IDs breaks the demo.
- There is no bulk load, no bulk delete, and no reset short of `docker compose down -v`.

---

## Group A — Experiment design
*These determine whether the experiment can be scored at all. Answer these first; everything
downstream depends on them.*

### A1. What exactly are we measuring, and against what truth?

"Better performance" needs an operational definition. Candidate metrics: precision / recall of
produced relationships, cost per confirmed relationship, wall-clock time to first usable
ontology, and human hours (FDE configuration time for A, review/correction time for B).

The deeper question is whether a **ground truth** exists. Without one, neither approach can be
scored — only demoed.

> **Recommendation.** Author the ground-truth ontology *first* — the complete correct set of
> entities and relationships — then **generate the messy data from it** by corrupting,
> fragmenting, and scattering that truth across source systems. This makes gold labels free and
> exact. If we generate messy data first and try to label it afterwards, we will not have a
> reliable gold standard and the experiment cannot produce a verdict.
> This is the single most important decision in this document.

**Answer:**

```
Due to relationships are complicated, and difficult for human reviews to happen before the data gets generated. Therefore I recommend both methods produce relationships and connect the result into the mvp UI for human review. There are two very obvious metrics can be gathered during the relationship producing stage

1. How much token costs are required to generate relationships for everything required during 'client onboarding' stage. 
2. How much time it took to generate the entire client dataset relationship
```

---

### A2. Is entity resolution in scope, or only relationships between already-distinct entities?

"These five records across core banking, CRM, and the card system are the same customer" is the
canonical hard problem for a bank — and it is exactly where the two approaches should diverge
most (deterministic matching rules vs. LLM judgment). But it is also a large chunk of work, and
the MVP has no `same_as` / merge concept today.

> **Recommendation.** In scope for the bank dataset, lightly in scope for cement (e.g. the same
> supplier appearing under two spellings). If we exclude it, we are mostly testing lookup-table
> quality and the experiment gets much less interesting.

**Answer:**

```
Go ahead with your recommendation, in scope for bank dataset, and cement. Make the data more random and around 5% broken (like contains null values, same entity has different names, same customer might have different 'ids' like beneficial_owner_id and customer_id, beneficiary_id etc.)
```

---

### A3. Do both approaches share one relationship taxonomy?

Option A presumes a pre-determined catalog. Option B produces free-form natural-language
relationships. If B can invent arbitrary relationship types, the two outputs are not comparable.

> **Recommendation.** Define a canonical **gold taxonomy** per dataset (bank: `owns_account`,
> `transacts_with`, `guarantees`, `employed_by`, `reports_to`, `same_customer`, `collateral_for`,
> …). Option A receives it upfront as its catalog. Option B runs **unconstrained**, and its output
> is mapped onto the taxonomy for scoring — with a separate, human-judged bucket for
> "novel but genuinely valid" relationships, so B gets credit for discovering things we did not
> anticipate rather than being penalised for them.

**Answer:**

```
(shared taxonomy: yes)

(does B run constrained or unconstrained: Definitely unconstrained to fully utilize the model's power)

(how novel-but-valid B output is credited: Human manual verification, huamn will give scores by reviewing the final produced ontology and see which one semantically and logically produced a better digital twin of the client's company. In our experiment case for both a bank and a cement factory.)

```

---

### A4. What layer do the two approaches consume — raw sources, or already-modeled entities?

"Non-cleaned data" implies raw source dumps. But if **schema modeling** (deciding what the topics
and templates are) is also part of the contest, the scope explodes and we end up measuring two
things at once.

> **Recommendation.** Mock at the **raw source level** (per-system tables/CSVs with all their
> mess), but ship a fixed, shared **base modeling** into Manju topics/entities that both
> approaches start from. The experiment then reads: *given the same messy sources and the same
> entity layer, who builds the better connection graph.* Keep topic-template design out of
> round one; it can be round two.

**Answer:**

```
Think about this scenario, when client has onboarded their company data (for now let's assume all sql / csv - i.e. structured data) to our platform. So the data must already be having the correct intended, human reviewed schema, data source. So the current experiment is for the ontology system to start from already connected but not cleaned data. Then starting to build the entire graph map system, digital twin, ontology or whatever you want to call it. Relationship graphs from the point where both mechanism will have full access to the data. So exactly to your point, the purpose of this is to see which method builds a better connection graph.

```

---

## Group B — Data content and shape

### B5. Scale targets

Volume drives generator design, runtime, and LLM cost. Note that entity count and raw-row count
are different levers: raw rows can be large without every row becoming an entity.

> **Recommendation.** Bank: ~5,000–20,000 entities across 8–12 source systems, plus high-volume
> raw rows (transactions in the millions) that are **not** entities. Cement: expand to
> ~1,000–2,000 entities (from today's 103). Agree the numbers before writing the generator —
> they drive question C12.

**Answer:**

```
I would agree with you on both numbers. 

Connection doesn't necessarily need to have a deteremined count, but maximum no more than all nodes has a connection between each individual entities or nodes (but it's totally fine if any two nodes doesn't have a connection because it doesn't make sense to have a connection)

```

---

### B6. Relationship granularity ceiling

The MVP connects entities, projects, and topics. There is **no row-level edge** in the schema.
So: are transactions/sensor readings/batch logs *endpoints* of relationships, or *evidence* for
relationships between entities?

> **Recommendation.** Relationships stay **entity-level**. Raw rows are evidence from which
> relationships are inferred, never endpoints. This matches the schema, keeps volumes sane, and
> keeps both approaches solving the same problem.

**Answer:**

```
Relationships stays entity level, agree.
```

---

### B7. Structured vs. unstructured mix

If Option B's advantage is reading messy natural language (KYC notes, contracts, maintenance
logs, email threads, meeting minutes), the data must actually contain that language. But Mongo
and S3 are not composed into the API, so there is no document store to put it in today.

> **Recommendation.** Include unstructured text as **long-text properties on entities** (works
> today with the `text` property kind) rather than blocking on S3/Mongo composition. Target
> roughly **20–30% of the bank's evidence living only in free text**, so the experiment actually
> discriminates between the two approaches instead of both reading the same tidy columns.

**Answer:**

```
(unstructured share, bank: 10%)          (cement: 40%)

(where it lives: text properties / documents / If possible and easy to setup locally hosted Mongo DB connection and store data, you can implement that as well. Also check for minio, is it possible to make it looks like a locally hosted s3 bucket for object store?)

```

---

### B8. The noise model — what "non-cleaned" concretely means

"Realistic and messy" needs to be written down as a spec, or the generator will produce whatever
mess we happen to think of that day and the two datasets will not be comparable in difficulty.

Noise types to consider, each with a rate:
- duplicate entities with name variants (`Acme Corp` / `ACME Corporation` / `Acme Crop`)
- conflicting values for the same fact across systems (two different addresses, two birthdates)
- missing / typo'd / dangling foreign keys
- format chaos — dates, currencies, phone numbers, ID formats, units
- stale records that were true two years ago
- plausible-but-wrong values (right shape, wrong content)
- orphan records, test rows, and junk left by a migration
- free-text fields carrying facts that should have been columns

> **Recommendation.** A written corruption spec with per-type rates, applied by a **deterministic
> seeded generator** — so the data is reproducible, both teams receive bit-identical datasets,
> and difficulty is tunable. Consider three tiers (clean / medium / nasty) per dataset so we can
> see how each approach degrades as mess increases.

**Answer:** 

**Rate budget — two separate denominators.** These defect families do not compete for the same
rows, so they are budgeted separately:

- **Record budget: at most 10% of rows in any source table carry at least one defect.** The
  per-type rates below sum to ~12% of *defect instances*, but defects are allowed to **cluster**
  (one bad migration batch produces several defects in the same rows, as in real life), so the
  union lands at ~8–9% of rows. The generator enforces the 10% union cap.
- **Entity-identity budget: separate, measured per entity, not per row.** Duplicate name variants
  and cross-system ID mismatch can therefore run hotter without eating the record budget.

**Table 1 — record-level defects** (rates are for the `medium` tier, our default)

| # | Noise type | Applied per | Rate | Notes |
|---|---|---|---|---|
| 1 | Conflicting value for the same fact across systems | entity present in ≥2 systems | 2.0% | address / DOB / legal name disagree between systems |
| 2 | Missing value where one is expected | field occurrence | 2.0% | mix of `null`, empty string, `"N/A"`, `"UNKNOWN"`, `"-"` |
| 3 | Dangling or typo'd foreign key | FK occurrence | 1.5% | 1.0% point at nothing, 0.5% point at a wrong-but-existing row |
| 4 | Stale record (was true ~2 years ago) | entity | 2.0% | closed account still `active`, departed employee still on roster |
| 5 | Plausible-but-wrong value | field | 1.0% | right shape, wrong content — the hardest class for both approaches |
| 6 | Orphan / test / migration junk rows | table rows | 1.0% | `TEST CUSTOMER 01`, `zzz_delete_me`, `1900-01-01` |
| 7 | Fact present only in free text, never in a column | entity with a text field | 2.0% | separate from, and on top of, the by-design text share in B7 |
| 8 | Within-system format anomaly | formattable field | 0.5% | hand-entered oddity inside an otherwise consistent system |
| | **Sum of defect instances** | | **12.0%** | **union after clustering ≈ 8–9% of rows — under the 10% cap** |

**Table 2 — entity-identity defects** (separate denominator: per entity)

| # | Noise type | Applied per | Rate | Notes |
|---|---|---|---|---|
| 9 | Duplicate entity with name variant | entity | **8.0%** bank / 5.0% cement | `Acme Corp` / `ACME Corporation` / `Acme Crop`; 1–3 variants each |
| 10 | Same real-world party under a different ID scheme | entity in ≥2 systems | **5.0%** | per A2 — `customer_id` / `beneficial_owner_id` / `beneficiary_id` disagree or are ambiguous |

**Deliberately NOT counted as noise — systemic by design, not defects:**

- **Cross-system format divergence.** System X writes dates `DD/MM/YYYY`, system Y ISO-8601,
  amounts in cents vs. yuan, names `SURNAME, Given` vs. `Given Surname`. 100% *consistent within*
  a system, inconsistent *between* systems. Realistic, and learnable once by either approach, so
  it does not belong in the defect budget — but it must be generated.
- **No shared customer key across systems** (per B10).
- **The 20–30% of evidence that lives only in free text** (per B7) — that is the experiment's
  design, not corruption.

**Tiers: yes.** One multiplier applied over both tables:
`clean ×0.25` · `medium ×1.0` (default) · `nasty ×2.5` (record union ≈20%, duplicates ≈20%).
Same seed and same gold graph across tiers — only the multiplier changes — so the degradation
curve of each approach is directly comparable.

**Deterministic seed: yes.** `seed = hash(dataset, tier, spec_version)`, with **one RNG stream per
noise type** so that adding or retuning type 9 does not reshuffle types 1–8. The generator emits a
**defect ledger** (`defects.jsonl`): for every injected defect — record id, field, defect type,
corrupted value, **true value**, and which gold relationships it affects. This is what lets us ask
"which specific errors did each approach actually trip on" during the A1 UI review, and it makes
the dataset exactly reproducible.

**Recall floor: cap at 1%** the relationships whose *entire* evidence set is destroyed by noise.
Some genuinely underivable relationships are realistic, but they must be a known, bounded floor
rather than an accident — both approaches are expected to miss those, and we should not read that
as a failure of either.

---

### B9. Language

The docs are bilingual and the LLM in the stack is Qwen. Mixed-language entity matching is
realistic and hard; it is also another variable.

> **Recommendation.** Mixed Chinese/English for the bank (realistic for the market, and it
> genuinely stresses both approaches). Mostly English for cement, to keep one variable stable
> across the two datasets.

**Answer:**

```
Use Full english for both experimental cases.

```

---

### B10. Bank domain coverage — which silos exist, and where do they overlap?

Where systems overlap *inconsistently* is where the whole experiment lives.

> **Recommendation.** 8–12 systems: core banking (accounts/balances), CRM, cards, loans +
> collateral, payments/SWIFT, KYC/compliance case notes, HR + branch ops, and a data-warehouse
> extract that is subtly out of date. Deliberately overlapping customers with **inconsistent
> customer IDs across systems** — no clean shared key.

**Answer:**

```
(systems: Customer information, accounts, debit and credits, loans, CDS, market and stocks, OTC trading, derivatives, secured funding, MLO outflow, liquidity metrics, credit metrics, intercompany loans, deposits, HR, real estates, fx rates, private wealth management, etc..)

(deliberate overlaps / shared-key policy: One customer might have multiple beneficial ids, some of the pwm entity might be masked due to data security - but we can worry about security later, just assume both methods has the same access across all data. FX rates should be different for each day, the same instrument might be listed on differnt stock exchanges so that they may have different identifiers and due to global time difference small amount of data might be empty - very small percentage), feel free to add more.
```

---

### B11. Cement factory expansion — what gets added?

Today: 3 projects, 7 topics, 103 entities, 123 clean connections, plus 16 *declared but unseeded*
data sources. The expansion should add the mess that a real plant has: maintenance logs, shift
handover notes, supplier contracts, quality-lab results, sensor telemetry with drift and gaps,
and multi-system asset registries that disagree about what equipment exists.

> **Recommendation.** Expand along the 16 already-declared sources rather than inventing new
> ones, and preserve the existing entity IDs used by the twin view (see C13).

**Answer:**

```
(new topics/sources to add: Cement truck scale, thermometer, more trucks, more workers, more furnaces, expand on the existing source. Client record, Raw material provider information, accounting record or profitability. Truck maintenance schedule, pending construction site or delivery schedules. Driver schedule and the driver's absense record etc...)

(what mess to introduce: Latencies in GPS locations, so coordinates are not consistent. Sometimes simulate hardware break down, the weighing process of the cement might be inaccurate or the number might be missing, with a flag of human input)

```

---

## Group C — Infrastructure and logistics

### C12. Where do experiment outputs go?

Neither approach has a place to write proposals: no confidence, no candidate state, no rationale,
no reachable evidence field. Writing directly into `manju.connections` loses everything that makes
the comparison interesting, and pollutes the authoritative store with unverified output.

> **Recommendation.** Do **not** block the experiment on product schema changes. Both approaches
> write proposed relationships (with confidence + evidence pointers + rationale) to a **neutral
> scoring store outside the `manju` schema** — a JSONL file or a side table is enough — scored
> offline against gold. Only confirmed winners get loaded as real connections. If the experiment
> justifies it, "proposal state + provenance via API" becomes a product feature request with
> evidence behind it.

**Answer:**

```
(output store:)

(do we want the product to gain a proposal/confidence surface: yes / no / later)

```

---

### C13. Do we build a bulk-load path first?

20k entities through the HTTP API one at a time is slow but survivable; the real problem is that
every resource triggers an LLM summary and an embedding. Every experiment reset would burn hours
and real budget.

> **Recommendation.** Yes — a direct-to-PostgreSQL bulk seeder (or a batch endpoint), plus a seed
> profile flag that **skips semantic card generation** for raw-volume data. Treat this as a
> prerequisite task, not part of the experiment.

**Answer:**

```
(bulk load: build / skip / other approach)

(skip semantic cards for bulk data: yes / no)

```

---

### C14. Dataset isolation and distribution

The existing cement demo is load-bearing for the frontend twin view (44 hard-bound entity IDs),
and reset is `docker compose down -v`.

> **Recommendation.** Leave the existing cement demo untouched as the demo path. Run experiments
> in separate compose projects / database names. Distribute datasets as the **deterministic
> generator** (small, versioned, reviewable), with optional `manju_docker` snapshots for
> teammates who would rather not generate.

**Answer:**

```
(isolation:)

(distribution: generator / snapshot / both)

(does the expanded cement dataset replace or sit beside the demo fixture:)

```

---

### C15. Budget, models, and fairness

Option B's cost depends entirely on which model and how many passes. Option A's cost is mostly
human time, which is invisible unless we deliberately measure it.

> **Recommendation.** Same model family and a **fixed token budget** for each approach, metered
> through the **existing usage ledger** (`manju_backend/adapters/jsonl_usage_meter.py` +
> `/ai-usage`) — reuse it as the experiment's cost meter rather than building one. Assign a named
> teammate to role-play the client/FDE for Option A, and count their hours as part of A's cost.

**Answer:**

```
(model(s) for B:)                  (token budget:)

(who plays FDE/client for A:)      (how their hours are counted:)

(how cost is metered:)

```

---

### C16. Who runs what, and by when?

> **Recommendation.** One owner per approach (so neither is a committee), one owner for the
> generator and gold standard (neutral party — should not be either approach's owner), and a
> fixed review date to compare results.

**Answer:**

```
(Option A owner:)          (Option B owner:)

(generator / gold-standard owner:)

(target dates: data ready ___ · experiment run ___ · review ___)

```

---

## Next step once this file is filled in

With Group A answered, we can write the dataset specs. The intended output of that next round:

1. **`bank_dataset_concepts.md`** — gold ontology (entity types, relationship taxonomy, the true
   graph), source-system list, per-system schemas, noise spec with rates, volume targets.
2. **`cement_dataset_concepts.md`** — same, as a delta on the existing fixture.
3. **`experiment_protocol.md`** — metrics, scoring procedure, cost accounting, what each approach
   is handed on day one, and how ties are broken.
4. A **deterministic generator** producing: raw source files (the messy input), the shared base
   modeling loaded into Manju, and the gold relationship set held back for scoring.

Only after 1–3 are agreed does generator code get written.

---

## Appendix — open items outside this experiment

Surfaced during the audit that produced this file; recorded so they are not lost, but they are
**not** blockers for the experiment:

- `mvp/frontend/src/api/v1/capabilities.ts:18,45` hard-codes `askEngine: 'simulated'` even though
  Ask now performs real generation.
- `mvp/README.md`'s manual setup path never starts `embedding-model-init` (it sits behind a
  compose profile), then instructs the reader to check its logs.
- `backend_design_cn.md` describes a different architecture from `backend_design_en.md` while
  carrying the same version stamp; no banner says which is current.
- The 6 AI candidate suggestions already sitting unused in `cement_factory_fixture.mjs:1593-1654`
  are a useful shape reference for what Option B's output should look like.
