/* ── Graph 2 · System design — what is actually running, and what is not ───
   Status is claimed against the repo, not against the roadmap:
     live    — implemented in mvp/ and exercised by the demo
     partial — the piece exists but is fenced, dev-only, or SQL-only
     planned — designed and written down, no implementation yet
   Sources: mvp/backend_api.md §2 (capability boundary), mvp/backend_design_en.md
   §7 (storage baseline), mvp/integration_analysis.md §6 (backend backlog). */

export const STATUS = {
  live: { label: 'Built', color: '#3fd99b' },
  partial: { label: 'Partial', color: '#e7b24d' },
  planned: { label: 'Pending', color: '#7e8c98' }
};

export const LAYERS = [
  { id: 'ui', name: 'Frontend · what the user touches', color: '#5aa6ff' },
  { id: 'api', name: 'API & application · the one authoritative boundary', color: '#3fe3d6' },
  { id: 'work', name: 'Async workers · projection & enrichment', color: '#a78bfa' },
  { id: 'store', name: 'Stores', color: '#3fd99b' },
  { id: 'ext', name: 'External services & model providers', color: '#e7b24d' }
];

/* grid: 6 columns × 6 rows, scaled by the canvas layout */
const C = [40, 350, 660, 970, 1280, 1590];
const R = [60, 200, 340, 480, 620, 760];

export const NODES = [
  /* ── frontend ─────────────────────────────────────────────────────────── */
  {
    id: 'fe-app', layer: 'ui', g: 'frontend', x: C[0], y: R[0], st: 'live',
    name: 'Manju Web App', sub: 'React · Vite · three.js',
    what: 'Digital Twin, Ontology Sphere and Explorer over one selection model. Every view addresses resources by the same resource_id, so a deep link opens the same thing in all three.',
    code: 'mvp/frontend/src'
  },
  {
    id: 'fe-wizard', layer: 'ui', g: 'frontend', x: C[0], y: R[1], st: 'partial',
    name: 'Add-data Wizard', sub: 'onboarding flow',
    what: 'Creates Topics, TopicTemplates and Entities by calling the real modeling API — no mock path left.',
    pending: 'It writes typed rows a human supplies. It does not read a source: file, spreadsheet, database and scan ingestion are all still missing.',
    code: 'mvp/frontend/src/onboarding/Wizard.tsx'
  },
  {
    id: 'fe-ask', layer: 'ui', g: 'frontend', x: C[0], y: R[2], st: 'partial',
    name: 'Ask dock', sub: 'question → cited answer',
    what: 'Retrieves against the real API from the browser, then asks a model to answer over exactly that context, with citation chips back to the cited resources.',
    pending: 'Generation runs in a Vite dev-server plugin so the key stays server-side — it is not a backend route. No evidence pack, no permission recheck, no streaming.',
    code: 'mvp/frontend/askServer.ts'
  },
  {
    id: 'fe-usage', layer: 'ui', g: 'frontend', x: C[0], y: R[3], st: 'partial',
    name: 'AI usage & cost', sub: 'reads the JSONL ledger',
    what: 'Prices every metered provider call (summaries, embeddings, ask) against the rate card in CNY, INR or GBP.',
    pending: 'Served by a dev-server plugin at /api/usage. No /api/v1 route reads the ledger, so this does not exist outside local development.',
    code: 'mvp/frontend/src/tools/AiUsagePage.tsx'
  },
  {
    id: 'fe-desktop', layer: 'ui', g: 'frontend', x: C[0], y: R[4], st: 'planned',
    name: 'Desktop application', sub: 'Electron / Tauri',
    what: 'Native client for on-site onboarding and local document capture.',
    pending: 'Not started. Listed in the MVP component plan; nothing depends on it yet.'
  },

  /* ── API & application ────────────────────────────────────────────────── */
  {
    id: 'api-http', layer: 'api', g: 'control', x: C[1], y: R[0], st: 'live',
    name: 'FastAPI · /api/v1', sub: 'the only external boundary',
    what: 'Validation, stable error codes, versioning, cursor pagination and a generated OpenAPI contract. A modular monolith: API and workers are separate processes sharing one codebase and one set of ports.',
    code: 'mvp/manju_backend/api/app.py'
  },
  {
    id: 'api-model', layer: 'api', g: 'control', x: C[1], y: R[1], st: 'live',
    name: 'Modeling commands', sub: 'fixed writes — the Action stand-in',
    what: 'Create TopicTemplate, ConnectionType, View, Project, Topic and SQL Entity; patch Properties with optimistic concurrency; create, replace and remove Connections idempotently.',
    pending: 'These are fixed commands, not addressable Action Resources — that is the deliberate MVP substitution.',
    code: 'mvp/manju_backend/application/modeling.py'
  },
  {
    id: 'api-finder', layer: 'api', g: 'control', x: C[1], y: R[2], st: 'live',
    name: 'Resource Finder', sub: 'exact → lexical → semantic',
    what: 'Strict staged search: authoritative exact match first, then Neo4j full-text, and only after a real miss one query embedding plus vector search. Every candidate is re-read from PostgreSQL and version-checked before it is returned.',
    code: 'mvp/manju_backend/application/services.py'
  },
  {
    id: 'api-graph', layer: 'api', g: 'control', x: C[1], y: R[3], st: 'live',
    name: 'Domain graph read', sub: 'bounded, one hop',
    what: 'The projected Connection graph around one root, hydrated from PostgreSQL and honestly reporting pending_projection when the projection lags.',
    code: 'mvp/manju_backend/ports/connection_graph.py'
  },
  {
    id: 'api-acl', layer: 'api', g: 'security', x: C[1], y: R[4], st: 'planned',
    name: 'Principal · ACL · audit', sub: 'no authorization yet',
    what: 'Per-resource permissions, role-based employee access and the trusted operational audit log.',
    pending: 'Not started — the single biggest gap. The API binds to loopback and must not be exposed to another host until this exists. Search scope today is relevance filtering, not authorization.'
  },
  {
    id: 'api-mcp', layer: 'api', g: 'control', x: C[2], y: R[0], st: 'partial',
    name: 'MCP gateway', sub: 'protocol → HTTP',
    what: 'Stateless Streamable HTTP gateway that calls the same /api/v1 with httpx and never touches services or a database directly.',
    pending: 'Read-only tool surface, loopback-bound, no write tools and no auth.',
    code: 'mvp/manju_backend/mcp/server.py'
  },
  {
    id: 'api-workspace', layer: 'api', g: 'control', x: C[2], y: R[1], st: 'planned',
    name: 'Workspace graph read', sub: 'scoped · level-aggregated',
    what: 'One bounded subgraph for a Project scope at topic or entity level, with membership marking and connection-degree ranking.',
    pending: 'The 3D views fan out and merge this client-side today. Correct at demo scale, wrong the moment the graph outgrows one browser.',
    code: 'mvp/frontend/src/api/v1/graphStore.ts (client-side stand-in)'
  },
  {
    id: 'api-views', layer: 'api', g: 'control', x: C[2], y: R[2], st: 'planned',
    name: 'View resolve', sub: 'bound-or-generated',
    what: 'Return the bound View for a target and surface, or mechanically generate a default one from the TopicTemplate and Resource metadata.',
    pending: 'View Definitions and Bindings exist in the API; the resolve read does not, so the frontend composes the default itself.',
    code: 'mvp/frontend/src/api/v1/viewResolver.ts (client-side stand-in)'
  },
  {
    id: 'api-ask', layer: 'api', g: 'process', x: C[2], y: R[3], st: 'planned',
    name: 'Retrieval Gateway', sub: 'hybrid retrieval + GraphRAG',
    what: 'Derives intent and scope, composes Resource Search, Document Chunk Search, structured reads and Connection Graph expansion into one permission-checked evidence pack, then generates a grounded answer or selects a View.',
    pending: 'Not started. The Ask dock stands in for it with browser-side retrieval and a dev-server generation call.'
  },
  {
    id: 'api-action', layer: 'api', g: 'process', x: C[2], y: R[4], st: 'planned',
    name: 'Action engine', sub: 'post-MVP',
    what: 'Runs controlled actions — IoT operations and organizational workflows — as the only sanctioned way to change a Base Fact or the outside world.',
    pending: 'Post-MVP by design. Fixed write commands stand in for it.'
  },
  {
    id: 'api-calc', layer: 'api', g: 'process', x: C[2], y: R[5], st: 'planned',
    name: 'Calculation engine', sub: 'post-MVP',
    what: 'Executes declared input/output contracts and writes recomputable Derived Facts.',
    pending: 'Post-MVP by design. Until it exists, an AI conclusion stays a Supporting Artifact and is never a business fact.'
  },

  /* ── workers ──────────────────────────────────────────────────────────── */
  {
    id: 'wk-resource', layer: 'work', g: 'process', x: C[3], y: R[0], st: 'live',
    name: 'Resource projector', sub: 'identity + hierarchy',
    what: 'Drains the resource outbox into stable Neo4j node identities and the system Project/Topic hierarchy relationships, so a Domain is connectable before any summary exists.',
    code: 'mvp/manju_backend/resource_projection_worker.py'
  },
  {
    id: 'wk-conn', layer: 'work', g: 'process', x: C[3], y: R[1], st: 'live',
    name: 'Connection projector', sub: 'revision-fenced',
    what: 'Materializes current PostgreSQL connection rows as native Neo4j relationships. A retained authority-revision fence makes projection idempotent and stops an expired lease from resurrecting deleted state.',
    code: 'mvp/manju_backend/connection_projection_worker.py'
  },
  {
    id: 'wk-card', layer: 'work', g: 'process', x: C[3], y: R[2], st: 'live',
    name: 'Semantic Card generator', sub: 'summary → PostgreSQL head',
    what: 'Leases a Resource, calls the summary provider outside the transaction, then compare-and-swaps the complete versioned Card in. A singleton active generator profile fences workers running an older model or prompt.',
    pending: 'Summarizes authoritative metadata only (type, name, description). Property and document-content sources are separate adapters that do not exist yet.',
    code: 'mvp/manju_backend/semantic_card_worker.py'
  },
  {
    id: 'wk-embed', layer: 'work', g: 'process', x: C[3], y: R[3], st: 'live',
    name: 'Embedding projector', sub: 'card → vector index',
    what: 'Embeds the current card’s embedding_text and writes the vector onto the same Neo4j node. An unchanged content hash reuses the existing vector.',
    code: 'mvp/manju_backend/semantic_projection_worker.py'
  },
  {
    id: 'wk-doc', layer: 'work', g: 'process', x: C[3], y: R[4], st: 'planned',
    name: 'Document pipeline', sub: 'parse · chunk · embed',
    what: 'Rebuilds parsed representations in MongoDB and chunk vectors in Qdrant after raw content changes in object storage.',
    pending: 'Parsing, chunking and processing-metadata contracts are deliberately undefined until the pipeline is designed. This blocks document evidence in every answer.'
  },

  /* ── stores ───────────────────────────────────────────────────────────── */
  {
    id: 'db-pg', layer: 'store', g: 'storage', x: C[4], y: R[0], st: 'live', tech: 'postgres',
    name: 'PostgreSQL', sub: 'authoritative',
    what: 'Resource registry, Definitions and versions, Topic storage bindings, structured Properties, current Connection state, append-only Semantic Card versions and heads, and the transactional projection outboxes.',
    code: 'mvp/manju_database/postgresql'
  },
  {
    id: 'db-neo', layer: 'store', g: 'graph', x: C[4], y: R[1], st: 'live', tech: 'neo4j',
    name: 'Neo4j', sub: 'search + connection graph',
    what: 'Rebuildable projection: Resource/Domain nodes, projected Semantic Cards, full-text and vector indexes, and native CONNECTION relationships for bounded traversal.',
    pending: 'Not a source of truth for anything — a rebuild must always be safe.',
    code: 'mvp/manju_database/neo4j'
  },
  {
    id: 'db-mongo', layer: 'store', g: 'storage', x: C[4], y: R[2], st: 'partial', tech: 'mongo',
    name: 'MongoDB', sub: 'parsed documents',
    what: 'Model-neutral JSON storage for rebuildable parsed-document and chunk representations.',
    pending: 'Adapter, container and health check exist; nothing is injected into the API yet because the document pipeline is undefined.',
    code: 'mvp/manju_database/mongodb'
  },
  {
    id: 'db-s3', layer: 'store', g: 'storage', x: C[4], y: R[3], st: 'partial', tech: 's3',
    name: 'MinIO / S3', sub: 'raw bytes',
    what: 'Authoritative store for all non-SQL content — documents, media, binaries — behind a storage-neutral S3-compatible port.',
    pending: 'Streaming put/stat/download/remove works and the bucket is initialized, but no ingestion path writes to it yet.',
    code: 'mvp/manju_database/s3'
  },
  {
    id: 'db-qdrant', layer: 'store', g: 'storage', x: C[4], y: R[4], st: 'planned', tech: 'qdrant',
    name: 'Qdrant', sub: 'document chunk index',
    what: 'Dense/sparse hybrid retrieval over high-cardinality document chunks, scaling independently of the connection graph.',
    pending: 'Not deployed. Chosen and justified in the baseline; blocked behind the document pipeline.'
  },

  /* ── external ─────────────────────────────────────────────────────────── */
  {
    id: 'ai-sum', layer: 'ext', g: 'external', x: C[5], y: R[0], st: 'live',
    name: 'Summary provider', sub: 'OpenAI-compatible · qwen-plus',
    what: 'Generates the Semantic Card summary. Must be a non-thinking model — reasoning models leak into the summary and blow the output budget.',
    code: 'mvp/manju_backend/adapters/openai_summaries.py'
  },
  {
    id: 'ai-emb', layer: 'ext', g: 'external', x: C[5], y: R[1], st: 'live',
    name: 'Embedding provider', sub: 'local Ollama · 1024d',
    what: 'qwen3-embedding:0.6b on CPU behind an OpenAI-compatible API. Without it the Finder still runs exact + lexical and says so through degraded_reason.',
    code: 'mvp/manju_backend/adapters/openai_embeddings.py'
  },
  {
    id: 'ai-answer', layer: 'ext', g: 'external', x: C[5], y: R[2], st: 'partial',
    name: 'Answer model', sub: 'DashScope · dev only',
    what: 'Answers the Ask dock over browser-retrieved context, metered to the same usage ledger.',
    pending: 'Reached from the dev server, not the backend. It moves behind the Retrieval Gateway when that lands.'
  },
  {
    id: 'ai-ingest', layer: 'ext', g: 'external', x: C[5], y: R[3], st: 'planned',
    name: 'Ingestion connectors', sub: 'DB · CSV/Parquet · Excel · OCR',
    what: 'Reads customer sources into staged records that become Entities, including OCR for scanned ledgers.',
    pending: 'Not started. Source Bindings and per-property provenance depend on this track, and so does everything the wizard cannot do today.'
  }
];

/* k: '' plain read/write · 'out' outbox lease · 'proj' projection write */
export const EDGES = [
  { f: 'fe-app', t: 'api-http' },
  { f: 'fe-wizard', t: 'api-http' },
  { f: 'fe-ask', t: 'api-http' },
  { f: 'fe-desktop', t: 'api-http' },
  { f: 'fe-ask', t: 'ai-answer', k: 'out' },
  { f: 'fe-usage', t: 'ai-sum', k: 'out' },
  { f: 'api-mcp', t: 'api-http' },
  { f: 'api-http', t: 'api-model' },
  { f: 'api-http', t: 'api-finder' },
  { f: 'api-http', t: 'api-graph' },
  { f: 'api-http', t: 'api-acl' },
  { f: 'api-http', t: 'api-workspace' },
  { f: 'api-http', t: 'api-views' },
  { f: 'api-http', t: 'api-ask' },
  { f: 'api-ask', t: 'api-action' },
  { f: 'api-ask', t: 'api-calc' },
  { f: 'api-model', t: 'db-pg' },
  { f: 'api-finder', t: 'db-pg' },
  { f: 'api-finder', t: 'db-neo' },
  { f: 'api-finder', t: 'ai-emb' },
  { f: 'api-graph', t: 'db-neo' },
  { f: 'api-workspace', t: 'db-neo' },
  { f: 'api-views', t: 'db-pg' },
  { f: 'api-ask', t: 'db-qdrant' },
  { f: 'db-pg', t: 'wk-resource', k: 'out' },
  { f: 'db-pg', t: 'wk-conn', k: 'out' },
  { f: 'db-pg', t: 'wk-card', k: 'out' },
  { f: 'db-pg', t: 'wk-embed', k: 'out' },
  { f: 'wk-resource', t: 'db-neo', k: 'proj' },
  { f: 'wk-conn', t: 'db-neo', k: 'proj' },
  { f: 'wk-card', t: 'db-neo', k: 'proj' },
  { f: 'wk-embed', t: 'db-neo', k: 'proj' },
  { f: 'wk-card', t: 'ai-sum' },
  { f: 'wk-embed', t: 'ai-emb' },
  { f: 'wk-doc', t: 'db-s3' },
  { f: 'wk-doc', t: 'db-mongo', k: 'proj' },
  { f: 'wk-doc', t: 'db-qdrant', k: 'proj' },
  { f: 'ai-ingest', t: 'db-s3' },
  { f: 'ai-ingest', t: 'api-model' }
];

/* The share-out list: what is missing, why it matters, what unblocks it.
   Ordered by how much it blocks — not by how hard it is. */
export const PENDING = [
  {
    area: 'Authorization', sev: 'blocker', what: 'Principal, ACL, roles and the audit log',
    why: 'Nothing in the platform can be exposed beyond loopback without it, and “employees get a role-scoped subset” is a product promise the MVP cannot yet keep.',
    next: 'Decide the permission model first (per-Resource ACL vs role→scope), then push the filter into the search and graph reads that already have one filter point reserved for it.'
  },
  {
    area: 'Ingestion', sev: 'blocker', what: 'Source connectors, Source Bindings, OCR, Excel/CSV/Parquet',
    why: 'Today a human types the data the wizard writes. Every claim about “onboard your organization’s data” lives here, and so does per-property provenance.',
    next: 'Define the Source Binding contract, then land one boring connector end to end (CSV → staged records → Entities) before anything clever.'
  },
  {
    area: 'AI loop', sev: 'blocker', what: 'The Retrieval Gateway and evidence packs',
    why: 'GraphRAG is a required MVP capability. The Ask dock proves the shape of the answer, but retrieval runs in the browser and generation runs in a dev server — neither is shippable.',
    next: 'Move retrieval composition server-side behind one port, return the evidence pack with the answer, and recheck permissions at retrieval time.'
  },
  {
    area: 'Documents', sev: 'high', what: 'Parse → chunk → embed pipeline, MongoDB and Qdrant wiring',
    why: 'The stores are running and the adapters exist, but no answer can cite a document passage until the pipeline defines its contracts.',
    next: 'Fix the parsing/chunk/metadata contract, then rebuild projections from raw bytes in object storage.'
  },
  {
    area: 'Graph reads', sev: 'high', what: 'Workspace graph + connection-degree ranking',
    why: 'Both 3D views currently fan out per project and merge in the browser. It works for the demo and will not survive a real customer graph.',
    next: 'One scoped read at topic or entity level with membership marking, bounded and staleness-reporting like the domain graph already is.'
  },
  {
    area: 'Views', sev: 'medium', what: 'Server-side resolve-or-generate',
    why: 'The concept promises a platform-provided default View Definition; the frontend is quietly composing it instead, which is exactly the hard-coded bypass the baseline forbids.',
    next: 'A resolution read that returns the bound View or an unpersisted generated spec.'
  },
  {
    area: 'Storage kinds', sev: 'medium', what: 'Document and Object TopicTemplates',
    why: 'Only SQL topics can be created, so anything that is not a table cannot become an Entity yet.',
    next: 'Extend template validation to content/reference requirements once ingestion can supply them.'
  },
  {
    area: 'Definitions', sev: 'medium', what: 'Action and Calculation as real Resources',
    why: 'Fixed write commands stand in today. Until Actions exist, “initiate actions from insights” stops at the recommendation.',
    next: 'Post-MVP by design — do not start before the AI loop and authorization land.'
  },
  {
    area: 'Operations', sev: 'low', what: 'Usage/cost API route, deployment metadata, desktop client',
    why: 'Cost reporting exists but only through the dev server; org branding is static config; the desktop client is unstarted.',
    next: 'Cheap once someone needs them outside a laptop.'
  }
];
