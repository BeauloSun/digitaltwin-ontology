# Ontology Connection/Relationship Experiment
## (!!! Content is hand-written, only AI formatted !!!) - So pls reaaad ~~
Two support decision making in designs for Manju's core connection/relationship building layer, run head-to-head on the same data:

| Short name | Approach (Determined by you guys) |
|---|---|
| **`algo-catalog`** | TBD.... |
| **`llm-native`** | TBD.... |

---

## 1. First-time setup

The data is **not tracked in git** — `experiment/out/` is ~1.2 GB and the PostgreSQL / Neo4j
contents live in local Docker volumes. After pulling, everyone should reproduces it locally, the generation is deterministic, scripts produce byte-identical data on every machine.

About 15 minutes end to end, most of it unattended. **Every command below is run from the project
root** (the folder containing `mvp/`).

### 1A. Start the stack so PostgreSQL is running

Docker must be running first. Then create the two env files:

```bash
cp mvp/manju_database/.env.example mvp/manju_database/.env
```

```bash
echo "DASHSCOPE_API_KEY=sk-your-key-here" > mvp/.env
# This API Key is for final agentic testing through the UI, where the business user can ask any questions and the agent should traverse the onotlogy or data relationship graph being built, and give answers. How good that answer is shows how good the relationship graph is built.
```

`mvp/.env` is only needed for the Ask box in the UI — data generation and loading work without it.

**!!!! VERY FKING IMPORTANT !!!! Before loading, comment out `MANJU_SUMMARY_ENDPOINT` and `MANJU_SUMMARY_MODEL` in
`mvp/manju_database/.env`.** Otherwise the Semantic Card worker generates a Qwen summary for every
resource as it loads and the API cost explodes when ingesting millions of rows of data.

```bash
# Handy one line script that starts everything in docker container and the frontend UI
node mvp/start.mjs
```

For port information, check logs. Verify everything runs fine and then Ctrl+C shut down the server for safe data loading.

### 1B. Clear existing data

Only needed if this database already holds a previous dataset. Skip it on a fresh machine — the
generator writes files and never touches PostgreSQL, and the loader does not remove anything from the DB that are already there.

```bash
uv run --directory mvp python -m experiment.loader.reset --dsn "postgresql://manju:manju-dev-password@127.0.0.1:5433/manju"
```

This clears PostgreSQL **and** Neo4j. Both matter: Neo4j holds the graph projection, so leaving it
behind means the UI keeps serving connections from a dataset that no longer exists.

### 1C. Generate both datasets

Roughly 4 minutes each company, generated data will be around 500–700 MB

```bash
uv run --directory mvp --group generator python -m experiment.generator cement --tier medium
```

```bash
uv run --directory mvp --group generator python -m experiment.generator bank --tier medium
```

`--directory mvp` matters. So that uv will use the correct lock.

### 1D. Load both datasets into PostgreSQL

Cement first.

```bash
uv run --directory mvp python -m experiment.loader cement --dsn "postgresql://manju:manju-dev-password@127.0.0.1:5433/manju"
```

```bash
uv run --directory mvp python -m experiment.loader bank --dsn "postgresql://manju:manju-dev-password@127.0.0.1:5433/manju"
```

Each load creates the `source_<dataset>_*` schemas, writes the entity layer into `manju` /
`topic_data`, creates the `experiment` schema, and prints the hand-off state. Both must end with
**`connections: 0`**

### 1E. Confirm you got the expected data

`out/<dataset>/manifest.json` records a SHA-256 per source table based on my generation. Check if they are byte identical.

```bash
uv run --directory mvp python -c "import json,hashlib;m=json.load(open('experiment/out/cement/manifest.json'));print(m['spec_version'],m['seed'],hashlib.sha256(json.dumps(m['tables'],sort_keys=True).encode()).hexdigest()[:16])"
```

```bash
uv run --directory mvp python -c "import json,hashlib;m=json.load(open('experiment/out/bank/manifest.json'));print(m['spec_version'],m['seed'],hashlib.sha256(json.dumps(m['tables'],sort_keys=True).encode()).hexdigest()[:16])"
```

You should see: 
```
cement-v1 8225500481146470396 b25b98cf80c4fd76
bank-v1 10701741966692549017 a07917ad7ab8a47e
```

### 1F. Query and verify the data

Start the stack again:

```bash
node mvp/start.mjs
```

Then open **http://localhost:8081**

---

## 2. The two simulated companies

| | Cement | Bank |
|---|---:|---:|
| Entities | 1,532 | 10,281 |
| Topics | 15 | 16 |
| Source schemas / tables | 11 / 31 | 19 / 49 |
| Source rows | 2.71M | 4.77M |
| Documents | 1,400 | 1,200 |
| Evidence only in free text | ~40% | ~10% |
| Duplicate-entity rate | 5% | 8% |
| Views available | Twin, Sphere, Explorer | Sphere, Explorer |

Full table-by-table detail:
- [`cement_data_description.md`](cement_data_description.md)
- [`bank_data_description.md`](bank_data_description.md)

---

## 3. What to produce on both experiments

One row per proposed relationship in `experiment.connection_proposal` (This part we can chat about and decide what will be the outcome of both implementation and how to compare which one is better):

| Column | Notes |
|---|---|
| `approach` | `algo-catalog` or `llm-native` |
| `dataset` | `cement` or `bank` |
| `run_label` | your label for this run; must match your cost YAML |
| `source_resource_id`, `target_resource_id` | entity resource ids from the entity layer |
| `relation` | your relationship name — free-form |
| `confidence` | required |
| `rationale` | required — why you believe this relationship holds |
| `evidence` | JSON array of pointers: table + row id, document key, whatever you used |
| `payload` | free-form JSON: your own logs, scores, intermediate state |


Also fill in `experiment.run_cost` from your `cost_<approach>.yaml` (copy
[`cost_template.yaml`](cost_template.yaml)): tokens, cost, wall-clock time, and your stopping
condition. Personally I think reproducing a million low-quality relationships is not a win: an AI agent that has to
traverse them to answer a business question will do so slowly and badly.
