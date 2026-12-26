# Manju MVP

## Overview

Manju is a data and decision-intelligence platform that represents an organization's projects, people, assets, and operations as a digital twin.

The MVP enables decision makers to onboard organizational data, explore it through interactive visualizations, obtain AI-generated insights, and initiate actions based on operational requirements. Employees receive role-based access to an authorized subset of the same data and capabilities.

## Core Information Hierarchy

Manju organizes information into the following hierarchy:

| Level | Definition | Example |
| --- | --- | --- |
| **Project** | A top-level initiative within an organization. | Build an Artificial Sun |
| **Subproject**\* | A workstream, team, or subgroup that contributes to a Project. | Team 1 — Subtask 1; Team 2; Team 3 |
| **Topic** | A broad group of Entities that share similar characteristics. | Employees, machinery, storage |
| **Subtopic** | A more specific category within a Topic. | Employees → mechanics, HR staff, sales staff |
| **Entity** | An individual person, asset, or item that belongs to a Topic or Subtopic. | A specific employee, machine, or storage unit |

The resulting hierarchy is:

`Project → Subproject* → Topic → Subtopic → Entity`

## Users and Product Goals

### Decision Makers

Decision makers use Manju to:

1. Onboard and connect organizational datasets.
2. Explore the digital twin through sphere, card, and other modular visualizations.
3. Obtain AI-generated insights from connected data and organizational context.
4. Initiate actions based on business and operational requirements.

### Employees

Employees have limited, role-based access to the data, features, visualizations, insights, and actions available to decision makers. Access is governed by organizational roles and resource-level permissions.

## MVP Components

### 1. Frontend Applications

The frontend supports both web and desktop applications.

- Digital-twin visualization based on the Manju information hierarchy.
- An agentic chat interface that generates modular views and visualizations in response to user requests.
- A marketplace for reusable modules or integrations.\*\*
- A dataset onboarding interface, including the provisioning of required cloud resources.
- A startup animation and loading experience.
- Identity and resource access management controls (IAM/RAM).\*\*

### 2. Database Compatibility Layer

The data layer supports:

- PostgreSQL.
- MongoDB.
- S3/OSS-style object storage, including MinIO.

### 3. Support for AI-Unfriendly Data Formats

Manju provides ingestion or preprocessing support for data that cannot be consumed directly by AI workflows:

- Optical character recognition (OCR) for images.\*\*
- Microsoft Excel workbooks.\*\*
- CSV and Parquet files through Model Context Protocol (MCP) integrations.

### 4. Backend Services

The backend provides:

- A generalized data-retrieval API for any connected dataset, including datasets with varying schemas and large numbers of columns or rows.
- Knowledge graph, ontology, and retrieval-augmented generation (RAG) infrastructure for fast, context-rich AI retrieval.
- A scalable Model Context Protocol (MCP) server.
- Identity and resource access management (IAM/RAM), together with Infrastructure as Code (IaC).\*\*
- A Calculation Engine.\*\*
- An Action Engine for IoT operations and organizational workflows.\*\*

### 5. Cross-Cutting Requirement

- Trusted operational audit logging across the platform.\*\*

## Scope Markers

The `*` and `**` markers are preserved from the source requirements. Their exact meaning, priority, and delivery phase remain to be defined.

## Local Storage and CPU Embedding API

The `manju-mvp` Compose project includes PostgreSQL, Neo4j, MongoDB, MinIO, and
an Ollama service that exposes an OpenAI-compatible API on
`127.0.0.1:11434`. The default is the explicitly small
`qwen3-embedding:0.6b` model with 1024 output dimensions. Docker Desktop for
macOS runs this container on CPU; downloaded model and database data persist in
named volumes.

Run the commands below from this `mvp` directory. On a new installation, copy
the example once and replace every example password. Keep the standalone
PostgreSQL and MongoDB passwords synchronized with their DSNs and URL-encode
reserved characters. MinIO uses the `MANJU_S3_*` credentials because the
application-facing Adapter remains S3-compatible. If `manju_database/.env`
already exists, merge missing settings from `.env.example` without overwriting
existing secrets.

```sh
uv sync
test -e manju_database/.env || cp manju_database/.env.example manju_database/.env

docker compose \
  --env-file manju_database/.env \
  -f manju_database/compose.yaml \
  up -d

docker compose \
  --env-file manju_database/.env \
  -f manju_database/compose.yaml \
  run --rm minio-bucket-init
```

`embedding-model-init` downloads and warms the model on first start, then exits.
`minio-bucket-init` is an explicit idempotent tool that creates only the
configured bucket; ordinary Adapter health checks never create infrastructure.
Use the commands below to confirm `embeddings`, PostgreSQL, MongoDB, MinIO, and
Neo4j are healthy and the embedding initializer has exited with code 0:

```sh
docker compose \
  --env-file manju_database/.env \
  -f manju_database/compose.yaml \
  logs -f embedding-model-init

docker compose \
  --env-file manju_database/.env \
  -f manju_database/compose.yaml \
  ps -a
```

Verify the authenticated MongoDB database and MinIO bucket through the same
runtime configuration used by the Adapters:

```sh
uv run --env-file manju_database/.env \
  python -m manju_database check \
  --database mongodb \
  --config manju_database/config.local.toml

uv run --env-file manju_database/.env \
  python -m manju_database check \
  --database s3 \
  --config manju_database/config.local.toml
```

MongoDB currently exposes only a model-neutral, bounded JSON `DocumentStore`;
MinIO exposes streaming raw-object put/stat/download/remove operations. Neither
is injected into the current HTTP API yet. Resource Summaries are now stored
inside PostgreSQL-authoritative Semantic Cards and are not MongoDB records.
Document parsing, chunking, processing metadata, and Qdrant projection remain
deliberately undefined until that pipeline is designed.

Validate the API contract, the 1024-dimensional response, and local latency
without printing the vector itself:

```sh
uv run --env-file manju_database/.env \
  python scripts/check_embedding_api.py
```

For a fresh database, install both schemas before starting Manju:

```sh
uv run --env-file manju_database/.env \
  python -m manju_database migrate \
  --database postgresql \
  --config manju_database/config.local.toml

uv run --env-file manju_database/.env \
  python -m manju_database migrate \
  --database neo4j \
  --config manju_database/config.local.toml \
  --role resource_search \
  --vector-dimensions 1024
```

For an existing Neo4j database created with a different embedding dimension or
model, rebuild only the vector index instead. This removes incompatible derived
vectors so the semantic projector can recreate them from projected Semantic Cards:

```sh
uv run --env-file manju_database/.env \
  python -m manju_database rebuild-vector-index \
  --database neo4j \
  --config manju_database/config.local.toml \
  --role resource_search \
  --vector-dimensions 1024
```

Project authoritative Resource identities and Connections, generate/project
Semantic Cards, and only then add embeddings:

```sh
uv run --env-file manju_database/.env \
  python -m manju_backend.resource_projection_cli drain
uv run --env-file manju_database/.env \
  python -m manju_backend.connection_projection_cli drain
uv run --env-file manju_database/.env \
  python -m manju_backend.semantic_card_cli drain
uv run --env-file manju_database/.env \
  python -m manju_backend.semantic_projection_cli drain
```

`semantic_card_cli` requires `MANJU_SUMMARY_ENDPOINT` and
`MANJU_SUMMARY_MODEL`. It calls an OpenAI Chat Completions-compatible endpoint,
publishes the complete Card to PostgreSQL first, and then projects the current
head to Neo4j. With the default `auto` policy, CJK input targets roughly 100
characters and other input targets 100 words. Provider failures and rejections
remain in PostgreSQL with bounded exponential backoff, so correcting credentials
or provider configuration does not permanently strand a Resource without a Card.

PostgreSQL also owns one active generator-profile fence. The first generator
profile is registered automatically. After changing the Summary model, prompt,
or length policy, inspect the current fence and explicitly compare-and-swap it
before starting the new worker:

```sh
uv run --env-file manju_database/.env \
  python -m manju_backend.semantic_card_cli profile

uv run --env-file manju_database/.env \
  python -m manju_backend.semantic_card_cli activate-profile \
  --expected-revision <current-revision> \
  --expected-profile-hash <current-profile-hash>
```

Use `none` as the expected hash with revision `0` only for an uninitialized
database. Activation cancels leases from the previous profile; an old worker is
then fenced from publishing even if its external Summary request completes late.

The current v1 generator deliberately summarizes only authoritative Resource
metadata (`resource_type`, `name`, and `description`). SQL Property serialization
and non-SQL document-content assembly are separate source adapters; they are not
silently inferred here, and the document parsing/chunking contract remains deferred.

For ongoing development, run the API and four workers as five separate
processes, each with the same environment file.

Terminal 1 — API:

```sh
uv run --env-file manju_database/.env \
  uvicorn manju_backend.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

Terminal 2 — Resource identity/hierarchy projector:

```sh
uv run --env-file manju_database/.env \
  python -m manju_backend.resource_projection_cli run
```

Terminal 3 — Connection projector:

```sh
uv run --env-file manju_database/.env \
  python -m manju_backend.connection_projection_cli run
```

Terminal 4 — Semantic Card generator/projector:

```sh
uv run --env-file manju_database/.env \
  python -m manju_backend.semantic_card_cli run
```

Terminal 5 — embedding projector:

```sh
uv run --env-file manju_database/.env \
  python -m manju_backend.semantic_projection_cli run
```

The example endpoint is correct when Manju runs on the host. A backend later
added to the same Compose network should use
`http://embeddings:11434/v1/embeddings`. If `MANJU_EMBEDDING_PORT` changes, also
change the host endpoint port. Exact Resource matches and current lexical hits
do not call the embedding API; query embeddings are generated only after both
stages miss. To force lexical-only search, remove the endpoint, model, and
dimension variables from the backend process environment.

`node start.mjs` loads the ignored `mvp/.env` (secrets, e.g. `DASHSCOPE_API_KEY`
for Semantic Card summaries) and `manju_database/.env` (stack config), starts the
storage services, initializes the MinIO bucket and the local embedding model,
runs both storage checks and the PostgreSQL/Neo4j migrations, then starts the
API, the projection workers, and the frontend on `:5173` (vite proxies `/api/v1`
and `/health` to the API — same origin, no CORS). `--seed` additionally replays
the "Mock Cement Factory" demo dataset through the public modeling API
(idempotent; see `scripts/seed_demo.mjs`). `--real` remains accepted as a no-op:
the mock backend and the reference `manju_frontend` were retired on 2026-07-24
once `frontend/` moved onto `/api/v1` (see `integration_analysis.md`).

## Optional connections for the cement and bank demos

The experiment loader deliberately leaves project memberships and business
relationships empty. The Sphere derives each project's topics from its member
entities. To populate the views, use the generated files in `experiment/out`
and a local demo database with the matching experiment datasets already loaded.
From `mvp`, set `MANJU_POSTGRES_DSN` to the same database used by the loader and run

```powershell
uv run python -m experiment.loader.demo_connections both
```

Use `cement` or `bank` in place of `both` to populate a single dataset. The
command also accepts `--dsn` and `--out`. It adds simulated project memberships,
joins references from the generated records and reuses the factory layout for
the production lines. It skips existing keys, including removed connections.
The changes persist across restarts. Run `node start.mjs` and refresh the app
to see both Sphere views and the cement Digital Twin. The separate `--seed`
option loads a different cement fixture and should be used in its own database.

Use a separate, clean database for experiments that require a zero-connection
baseline. The demo includes illustrative routes and a sample of supplier,
weighbridge and investment records. It represents a snapshot of simulated data.

## AI usage metering

Every external model call can be recorded through the `UsageMeter` Port
(`manju_backend/ports/usage_meter.py`). Set `MANJU_USAGE_LEDGER_PATH` to an
absolute path and the composition roots attach `JsonlUsageMeter`, which appends
one JSON line per provider attempt — use case, provider, model, token counts,
wall-clock latency, and outcome. Prompts, source text, completions, embeddings,
endpoints, and credentials are deliberately absent, so the ledger is safe to
read without Resource authorization. `node start.mjs` defaults the variable to
`mvp/.manju/ai-usage.jsonl` (gitignored); leaving it unset disables metering.

Metering is a side observation and never a contract: a Summary or Embedding call
succeeds or fails identically with or without a meter installed, and a meter that
raises is swallowed. Every attempt is metered separately, including retries and
rejected responses, because a provider that answered was billed for answering.

Three call sites exist and all are metered — Semantic Card summaries, search
embeddings, and the frontend dev server's Ask endpoint (`frontend/askServer.ts`,
which writes the same record shape to the same file). `tests/test_usage_meter.py`
fails if an OpenAI-compatible adapter ships without accepting a `UsageMeter`, or
if a composition root stops attaching one, so the coverage claim is enforced
rather than remembered.

The frontend reads the ledger at `/ai-usage` (topbar **⚙ Tools**), which prices
it against the Alibaba Cloud rate card in CNY, INR, or GBP. That endpoint is a
Vite dev-server plugin (`frontend/usageServer.ts`), not an `/api/v1` route.
