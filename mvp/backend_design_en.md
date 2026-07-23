# Manju Backend Conceptual Baseline

> Status: MVP conceptual and technical baseline draft (v0.7)
> Last updated: 2026-07-14
> Product design source: [`mvp/README.md`](./README.md)
> Detailed design material: [`mvp/backend_design.md`](./backend_design.md)

## 1. Document Scope

This document primarily answers three questions: what exists in Manju, how those things relate to one another, and who may produce each category of information. It also records the minimum technical baseline required to complete the MVP end-to-end loop.

Except for the primary language, database responsibilities, and minimal application form explicitly defined in Chapter 7, this document does not define specific table structures, APIs, state machines, cross-database transaction protocols, or deployment models. `mvp/README.md` remains the sole authoritative source for product goals. During the current MVP stage, this document is the baseline for backend discussions, while `backend_design.md` serves only as material for future elaboration.

This document follows the Minimal Specification principle: it defines only constraints whose absence would leave identity, storage, permissions, or fact semantics ambiguous, or would prevent the core MVP AI loop from working. All other information is optional, derivable, or deferrable by default. New concepts or implementation designs should be introduced only after experiments expose a real constraint.

## 2. Core Model

The Manju backend can be summarized as follows:

> Domain represents objects in an enterprise Semantic Twin; Definition describes how the system understands and uses those objects; retrieval, computation, and AI then help users query information, make judgments, and take action.

First-class semantic objects that must be independently addressable and retrievable, and subject to independent authorization, are collectively called `Resource`:

```text
Resource
├── Domain
│   ├── Entity
│   ├── Project
│   └── Topic
└── Definition
    ├── TopicTemplate
    ├── ConnectionType
    ├── Action
    ├── Calculation
    └── View
```

Action and Calculation are Definitions reserved for post-MVP development and are outside the current implementation scope.

- `Domain` answers “what is the system describing?”
- `Definition` answers “how should the system validate, connect, operate on, calculate, or present it?”
- `Resource` is only the shared root for addressing and governance; it does not mean that every object may be connected arbitrarily.

Domain and Definition are conceptual categories, not creatable Resources and not `resource_type` values. Persistence uses only concrete types:

```text
Domain     = Entity | Project | Topic
Definition = TopicTemplate | ConnectionType | View | Action | Calculation
```

Therefore, `resource_type` may be `entity`, `project`, `topic`, `topic_template`, `connection_type`, or `view`, as well as the future types `action` and `calculation`. The system derives whether a Resource belongs to Domain or Definition from its concrete type; it does not additionally persist a `domain` or `definition` type.

Property, Connection, Binding, Version, Run, Evidence, Document Chunk, and index records do not automatically become Resources merely because they have IDs.

The MVP uses a single-organization deployment boundary and introduces neither Tenant nor `tenant_id`. Infrastructure-level tenancy should be added only if one deployment must later serve multiple mutually untrusted organizations. A Tenant does not become a Resource and does not replace `resource_id`.

## 3. Domain

| Domain | Meaning |
| --- | --- |
| `Entity` | A concrete business identity such as a person, device, location, event, or Dataset |
| `Project` | A business context that horizontally composes multiple Domains through Connections |
| `Topic` | A vertical organization of similar Entities that also determines their logical storage boundary and structural rules |

A Subproject is still a Project, and a Subtopic is still a Topic. Project and Topic each recursively form their own tree. A Topic may exist independently and may be reused by multiple Projects. The `Project → Topic → Entity` hierarchy in the README is the default product navigation; it does not require the backend to persist one mixed-type tree. In the MVP, Project and Topic recursion is projected as two distinct system-managed ConnectionTypes, always directed from parent to child. PostgreSQL retains the corresponding `parent_*` fields as the reliable write input and compatibility read model; ordinary Connection commands cannot modify these system Connections.

### Entity Identity

- One business identity corresponds to one stable Entity within the current organizational deployment.
- An Entity can only be created in one Topic. It therefore has exactly one owning Topic and conforms to exactly one TopicTemplate selected by that Topic.
- The same Entity may bind to multiple Sources and enter multiple Projects through Connections; it does not need to be duplicated for either purpose.
- A `Source Binding` maps an external record to an Entity. The external primary key is not the Entity's `resource_id`.
- Input for which no Topic has been selected may exist only in the ingestion staging area and is not yet an Entity.
- If identity cannot be confirmed immediately, a searchable and usable `Provisional Entity` may be created within a selected Topic.

Topic is a logical storage boundary: Entities in the same Topic share one logical Storage Binding or Namespace. The MVP may map that boundary directly to the same server, table, document store, or object prefix. Future sharding, replication, or migration must not change the conceptual identity of the Topic or its Entities.

Duplicate detection should asynchronously, inexpensively, and non-blockingly produce a small number of candidates. It must not perform an exhaustive pairwise comparison or invoke AI by default. Similarity must not trigger an automatic merge. A user may reuse an existing Entity, confirm that candidates represent different business identities, defer the decision, or merge them through an Action.

`KEEP_SEPARATE` means only that the candidates represent different business identities. It does not permit duplicate Entities for the same identity to remain indefinitely.

## 4. Definitions and Association Mechanisms

A Definition is an independent, addressable, retrievable, versioned, and reusable Resource, not an attached field of an Entity.

| Definition | Responsibility |
| --- | --- |
| `TopicTemplate` | Defines a Topic's primary storage method, Entity content requirements, Property structure, and validation rules |
| `ConnectionType` | Defines the semantics, directionality, and allowed endpoints of a Connection |
| `Action` | Performs a controlled action. Any change to a Base Fact or the external world must pass through an Action, although an Action may also perform read-only collection or return a result |
| `Calculation` | Declares an input format, calculation method, and output contract, and produces recomputable Derived Facts |
| `View` | Declares how a Domain is presented and which interaction entry points it provides |

Ontology emerges incrementally from Topic hierarchies, TopicTemplates, ConnectionTypes, and their Bindings and Connections. It does not require a complete classification system to be manually defined in advance. AI may make suggestions but must not directly modify the authoritative structure.

An unbound Definition may be discovered and reused as part of a Library. A `Binding` configures the applicability of a Definition to a Domain or the current Platform Context. `Activation` indicates that the Binding is currently active. Binding and Activation do not grant data-read or execution permissions.

Definitions may have explicit Dependencies or References to other Definitions. Hard dependencies required for execution must not form a cycle. Versioning and compatibility protocols should be designed only after their concepts have been confirmed.

### Minimal Topic and TopicTemplate Contract

A Topic selects one TopicTemplate and is bound to an actual logical storage location. A TopicTemplate only needs to declare one primary storage method and its minimum constraints:

| Primary storage | Minimum constraints |
| --- | --- |
| `SQL` | Only Properties declared by the template are allowed; required Properties must be provided; an individual Entity cannot add or remove fields; Document or Object content is not stored directly |
| `Document` | Corresponding document content or a storage reference is required; structured Properties are optional metadata and may be associated with SQL |
| `Object/S3` | A corresponding object or storage reference is required; structured Properties are optional metadata and may be associated with SQL |

A Document or Object may still be connected to a SQL Entity as an independent Entity, Source, or item of evidence. “Not stored directly” means only that it is not an SQL Property. The MVP does not introduce additional storage types or cross-template inheritance rules in advance.

Calculation is outside the MVP. When introduced later, it must still follow the confirmed minimum boundary: its Definition declares input and output contracts; every Run explicitly selects its data sources instead of discovering inputs automatically. More detailed execution design remains in `backend_design.md`.

### Minimal View Contract for the MVP

View is a Definition that the MVP must validate because it connects the backend semantic model to frontend presentation. A minimal View only needs to declare:

- the Domain or TopicTemplate to which it applies;
- the authorized data it reads;
- the basic structure the frontend uses to present that data.

If no custom View exists, the system may mechanically generate a default table, form, or detail View for an Entity from its TopicTemplate, and may generate default Views for a Topic or Project from Resource metadata and Connections, without waiting for AI. A default View is still a platform-provided, parseable View Definition, not a hard-coded frontend bypass. A View may only control presentation and cannot grant data permissions. The MVP does not require a View to trigger Actions, execute arbitrary code, or support a complex interaction protocol.

The system has only the following association categories:

| Endpoints | Association | Meaning |
| --- | --- | --- |
| Domain → Domain | `Connection` | A relationship in the business world |
| Domain/Platform ↔ Definition | `Binding / Activation` | The applicability scope of a Definition |
| Definition → Definition | `Dependency / Reference` | A dependency or reference between capabilities |

## 5. Property, Connection, and Facts

| Concept | What it represents | Examples |
| --- | --- | --- |
| `Property` | Scalar or structured data belonging to the Entity itself | Name, role, device model, status |
| `Connection` | A relationship between Domains | An employee maintains a device; an Entity is connected to a Project |

- A Property must not represent another Domain. Once a value has been resolved to a Domain, a Connection should be used.
- A Connection expresses only a relationship; it does not store or update business Properties.
- A Connection has no independent ID and exists only through two endpoints and one ConnectionType. A directed Connection is uniquely identified by `(source, connection_type, target)`, where all three values reference the corresponding Resources by `resource_id`. A symmetric Connection uses the same structural identity after normalizing the order of its endpoints.
- A Topic governs Properties through its TopicTemplate.
- A Property may be a Base Fact or a Derived Fact. A Connection may have base or derived provenance, but the Connection itself stores no value. Both should be traceable to their sources.

A Project retains only Resource-level metadata, such as its name and description, and Connections. It does not require arbitrary business Properties. The minimal operation for introducing an Entity into a Project is simply to establish a structural Connection containing the two endpoints and a ConnectionType. It does not require a role, reason, confidence score, or other context to be supplied at the same time.

AI may later enrich the context using explicitly selected Entities, Projects, Connections, and data sources. Natural-language explanations are Supporting Artifacts; reusable structured conclusions are written as Derived Facts through Calculation. They do not modify the original Connection, and the MVP does not introduce a general-purpose Connection Attribute. The concrete representation should be confirmed only when a real use case requires it.

Information is divided into at least three categories:

| Category | Producer | Meaning |
| --- | --- | --- |
| `Base Fact` | Action; in the MVP, a fixed write command may stand in for the Action | Original or authoritative information that Calculation cannot overwrite |
| `Derived Fact` | Calculation | Derived from inputs; may be invalidated, deleted, and recomputed |
| `Supporting Artifact` | System or AI | Summary, Embedding, index, draft, and similar material; not a business fact by default |

In the complete model, system-structural Connections such as Project and Topic hierarchies, Entity-to-Project Connections, and Topic Conformance may only be established by an Action. The MVP may temporarily establish them through fixed write commands without implementing an Action Resource. An ordinary business-semantic Connection may be confirmed by an Action or derived by a Calculation. A Calculation may internally use AI while retaining its derivation provenance.

The Evidence Graph represents only Domains, Connections, and their provenance evidence. Definition Bindings and Dependencies are not business evidence relationships.

Large record sets and high-frequency samples do not all need to become Entities or Connections. A Table or Dataset may itself be registered as an Entity, while raw records and real-time data remain in an appropriate Source and are read on demand through structured or time-series queries.

## 6. Knowledge, Retrieval, and AI

Manju uses one Retrieval Gateway to compose multiple retrieval capabilities instead of attempting to solve every problem with one vector index:

1. `Resource Search`: first uses authoritative exact identity/name lookup, then Neo4j full-text retrieval, and only after a current lexical miss uses the Neo4j vector index to find Entities, Projects, Topics, or Definitions. Matched Domains then pass directly to graph expansion.
2. `Document Chunk Search`: uses Qdrant to find specific document passages and evidence independently of the graph workload.
3. `Structured Query`: reads Properties, Datasets, metrics, and aggregate results.
4. `Connection Graph`: uses Neo4j to expand business context from an already discovered and authorized Domain.

The minimal query flow is:

```text
Question
→ Find relevant Domains or Definitions
→ Read authoritative Properties / Connections / Datasets / Documents
→ Compose context
→ Return an answer or View
```

The system may later return a Calculation request or an Action recommendation, but neither is part of the MVP query loop.

After a Resource is created or revised, an independent worker generates a compact Semantic Card. The card contains its Summary and the canonical lexical and embedding texts as one versioned object. PostgreSQL retains the append-only audited versions, current head, and singleton active generator-profile fence before a separate outbox projects the current card into Neo4j Resource Search. Search only discovers candidates. The authoritative Resource and Semantic Card head, together with current permissions, must still be checked before reading facts, executing an Action, running a Calculation, or resolving a View.

The MVP adopts the boundary “minimal management capability, complete AI loop.” AI must complete:

1. **Understanding and addressing**: infer intent, Project scope, and relevant Domain or Definition candidates from natural language.
2. **Hybrid retrieval**: combine Neo4j Resource Search, Qdrant Document Chunk Search, Structured Query, and the Neo4j Connection Graph instead of relying on a single index or database.
3. **GraphRAG**: starting from discovered and authorized Domains or Projects, construct relevant local and multi-hop subgraphs and include Connections, provenance evidence, and necessary graph summaries in the context.
4. **Evidence-grounded generation**: answer from retrieval results, explain the Properties, Documents, and Connections used, and select an appropriate authorized View for delivery.
5. **Background knowledge enrichment**: asynchronously generate Summaries, Aliases, Topic/Schema/identity candidates, Project-context explanations, Connection Candidates, and View drafts to continually improve retrieval and graph context.

A Resource identity and its Connections are projected independently, so they remain readable and usable while Semantic Card generation is pending. Exact authoritative lookup remains available; lexical and semantic discovery require a current projected card. Summary failure therefore cannot compromise the underlying data or block graph identity projection. Every Candidate or draft that would change identity, Topic, Schema, Connection, or a View Definition must be confirmed by a user before a fixed write command makes it effective.

Every persisted AI or GraphRAG Supporting Artifact must record its input Resources, Documents, and Connections. It is visible only to a requester who is authorized to read every input, and source permissions must be checked again at retrieval time. If a source is deleted or its permissions change, the Artifact must be invalidated or rebuilt.

GraphRAG is a required MVP query capability, but it is not the primary data model, a permission source, or the only index. It must use a permission-filtered Connection Graph and combine it with Resource, document, and structured retrieval. Ordinary graph traversal that does not provide graph context to the generation process does not complete the GraphRAG loop.

In the MVP, AI may generate answers and Supporting Artifacts but must not persist its conclusions directly as business facts. Persisting an AI conclusion as a formal Derived Fact is the responsibility of a future Calculation; modifying a Base Fact is the responsibility of a future Action.

## 7. MVP Technical and Storage Baseline

### Application Language and Form

- The backend's primary language is fixed as `Python`. APIs, MCP Gateways, Application Services, AI/Retrieval Orchestrators, and background Workers should all prefer Python. No other backend language may be introduced unless a hard requirement has been demonstrated.
- The frontend and View Renderer use `TypeScript`. The frontend and backend share versioned contracts through OpenAPI/JSON Schema; they do not need to share runtime code.
- The MVP is a modular monolith. The API and Worker may run as separate processes, but they share the same Resource, permission, retrieval, and storage-access logic. REST/SSE enter through the versioned HTTP API, which is the sole authoritative external boundary for validation, authorization, auditing, versioning, and errors. The MCP process is a protocol-to-HTTP gateway that consumes that API; it must not call Application Services or storage Adapters directly.
- All database clients, queries, migrations, configuration parsing, and Adapter implementations reside in the top-level Python package `mvp/manju_database`. All other backend code resides in the top-level Python package `mvp/manju_backend`. Backend depends only on Ports defined by business capability; it does not depend on database SDKs, Cypher, SQL, or deployment addresses. Only the Composition Root may assemble concrete Adapters from configuration. The package names themselves provide the boundary and namespace, so no outer `backend/` or `database/` directory is added.
- SQL, Cypher, and database Query APIs are storage-query capabilities, not additional primary application languages. Existing non-Python services do not automatically become dependencies of the new architecture. They should be retained as independent Adapters only when they provide a clear capability or performance benefit.

### Resource Identity and Storage Routing

Every Resource uses exactly one globally unique and immutable `resource_id` as its public addressing identity, and an immutable `resource_type` to express its concrete type. Every database, API, Connection endpoint, and index record references the same `resource_id`. There is no `domain_id`, `definition_id`, or type-specific ID space. The Domain/Definition category is derived entirely from `resource_type`.

For the MVP HTTP boundary, `resource_id` is an opaque, URL-segment-safe ASCII value of 1–128 characters. It starts with a letter or digit and may otherwise contain letters, digits, `.`, `_`, `~`, or `-`. This is only a transport grammar; the ID still encodes no Resource type, hierarchy, or storage location.

Not every persisted record needs a public ID. A Connection uses the structural identity of its endpoints and ConnectionType. A Version, Summary, or Embedding may use `resource_id + version/model`. A Document Chunk may use an internal, rebuildable deterministic key. A dedicated ID should be introduced only when an object truly needs to be addressed independently of a Resource.

An ID does not encode a database, table name, Collection, or object path. Physical addressing of an Entity follows:

```text
resource_id → owning Topic resource_id → Topic Storage Binding → data source and Namespace → Row / Document / Object
```

A Topic Storage Binding may refer to a table, partition, Collection, Bucket, or Prefix. Topic is a logical storage boundary; it does not require one Topic to correspond permanently to one physical table.

### Database Responsibilities and Authority Boundaries

| Store | MVP responsibility | Authority |
| --- | --- | --- |
| `PostgreSQL` | Resource Registry, shared Domain/Definition metadata, Topic Storage Bindings, Definition versions, Bindings/Dependencies, ACLs, audit records, structured Properties, current business Connections, append-only Semantic Card versions/current heads, and transactional projection outboxes | Authoritative source for Resource identity, Definitions, control data, SQL Properties, business Connection state, and audited Semantic Cards |
| `Neo4j` | Stable lightweight Resource/Domain graph identities, projected Semantic Cards (including Summary), full-text/vector search projections, projected native Connection Relationships, and bounded graph traversal from matched Domains | Rebuildable Resource Search and Connection Graph projection; it is not the source of Connection or Semantic Card facts |
| `Qdrant` | Dense/sparse and hybrid retrieval over the high-volume Document Chunk Index | Non-authoritative evidence-retrieval projection rebuilt from retained raw content and derived document representations |
| `MongoDB` | Model-neutral JSON storage for rebuildable parsed-document and chunk representations | Not the authority for raw bytes and not a Summary store; the detailed parsing, chunk, and processing-metadata model remains intentionally deferred |
| `MinIO/S3` | Original bytes for all non-SQL content, including documents, media, large code, and binary artifacts | Authoritative source for non-SQL raw content; the MVP uses MinIO behind a storage-neutral S3-compatible Port |

Each fact must have exactly one authoritative source. PostgreSQL may manage structured Properties for an Entity, while MinIO/S3 retains the original non-SQL payload and any retained derived audit artifacts. MongoDB, Neo4j, and Qdrant hold rebuildable projections. A Resource Summary is part of its PostgreSQL-authoritative Semantic Card rather than MongoDB document processing state. The exact boundary between parsed documents, chunks, and processing metadata will be fixed only after the document pipeline is designed.

The PostgreSQL Resource Registry stores only fields shared by every Resource—`resource_id`, `resource_type`, name, status, version, and routing information—and does not copy complete business content. Shared Definition fields use relational columns, while variable structures use a versioned `JSONB spec`. Large code, models, or binary artifacts are stored in MinIO/S3, with their references and content hashes stored in the Definition.

Neo4j uses one physical node per projected Resource. `Resource` is the stable base label, `Domain` marks a valid Connection endpoint, and the optional `SearchableResource` label exists only while a current Semantic Card is available. A Domain can therefore participate in Connections immediately, without waiting for Summary or Embedding projection. Applying a Semantic Card atomically adds its Summary, fuzzy-search text, canonical embedding text, provenance, version/hash guards, and searchable label to the same node. Clearing it removes only rebuildable card, Embedding, lease, and retry material while retaining Resource/Domain identity and Connections. A Definition may be `Resource:SearchableResource` but never `Domain`; its authoritative spec, Binding, and Dependency remain in PostgreSQL.

A business Connection has no independent public ID. PostgreSQL stores its structural key `(source_resource_id, connection_type_resource_id, target_resource_id)`, current `active/deleted` state, monotonically increasing authority revision, and provenance references. A fixed Connection command commits the state transition and one projection-outbox invalidation in the same PostgreSQL transaction. Re-creating a deleted key advances its revision instead of deleting its history row.

The Connection projector hydrates the current PostgreSQL row and materializes it in Neo4j as a native `CONNECTION` Relationship. The Relationship stores `connection_type_resource_id`; the source, type, and target retain the same structural identity used by PostgreSQL. A separate internal `CONNECTION_PROJECTION_STATE` Relationship retains the highest applied authority revision even after the business Relationship is deleted. That revision fence makes projection idempotent and prevents an expired older worker lease from resurrecting stale state. Projection may still lag briefly after an authoritative write. Project and Topic hierarchy Relationships remain projections of their authoritative PostgreSQL `parent_*` fields rather than duplicate business Connection rows. A Connection expresses only a relationship and provenance evidence; it does not store business Properties. Definition Bindings and Dependencies are not business Connections in the Evidence Graph.

Qdrant stores one derived point per Document Chunk. The point uses an internal, rebuildable Chunk Key and references the source Document Resource by `resource_id`. Its payload may carry derived chunk text or a content reference, source version, Resource type, and backend-controlled permission-filter fields. Dense/sparse vectors, payloads, and ranking scores are retrieval data, not business facts.

### Why Neo4j and Qdrant Have Different Search Responsibilities

Neo4j is selected for Resource Search because a Resource match is an addressing result rather than final evidence. A matched Domain normally needs its projected Semantic Card, permission checks, and Connection expansion immediately afterward. Keeping Semantic Card projections, full-text/vector indexes, and the Connection Graph in Neo4j removes an otherwise mandatory Resource-ID handoff to a second search database and allows semantic addressing and graph-context construction to share one projection and one database round trip.

Qdrant is selected for Document Chunk Search because chunks have much higher cardinality and a different lifecycle from Resources and Connections. Chunking, re-embedding, deletion, and index rebuilding must be able to scale independently of authoritative Connection transitions and graph traversal. Qdrant's dense/sparse hybrid retrieval and payload filtering are used to retrieve exact evidence passages without forcing high-volume chunk nodes and indexes to compete with the Connection Graph for the same operational budget.

The physical consolidation of Resource Search and graph traversal in Neo4j does not merge their application contracts. Backend depends on a `ResourceSearch` Port and a `ConnectionGraph` Port, while Qdrant implements a separate `DocumentChunkSearch` Port. Search projections never grant permission. Global, Project, Topic, and Entity scope is applied inside the lexical/vector query before ranking, and every returned candidate is re-read from PostgreSQL before use. The MVP scope is deliberately one hop: the root, its direct Connection neighbors, and—for Topic scope—the Topic's directly owned Entities.

### Query and Projection Flow

The Python Retrieval Gateway composes database capabilities instead of allowing AI to generate and execute arbitrary database queries:

```text
Natural-language question
→ Retrieval Gateway derives intent and Project / Resource-type scope
→ PostgreSQL exact lookup, then Neo4j lexical Resource Search, retrieves Resource candidates
→ Only after a current lexical miss, generate a query vector and run Neo4j semantic Resource Search
→ Authorized Domain candidates read Summaries and expand Connections in Neo4j
→ Current authoritative specs and Bindings for Definition candidates are read from PostgreSQL
→ Qdrant retrieves authorized Document Chunk evidence, independently or scoped to matched Resources
→ Domains are grouped by owning Topic and Storage Binding
→ Authoritative SQL or raw content and any required derived representation are batch-read from PostgreSQL / MinIO / MongoDB
→ Permissions are rechecked and an Evidence Pack is assembled
→ AI generates an answer or selects a View
```

### Deferred post-MVP: progressive and speculative Resource Finder

The MVP keeps one request/response path with strict `exact → lexical → semantic` fallback. A later
latency-oriented mode may run exact and lexical concurrently and optionally start the complete
Embedding API plus vector-search branch speculatively. Completion order must never change result
precedence: exact remains authoritative, lexical is second, and semantic is used only when neither
higher-priority stage supplies an accepted result. The Embedding provider remains an API boundary;
whether it is backed by CPU, a local GPU, or a remote service is not an application concern.

Displaying exact hits before lexical work finishes requires a progressive protocol rather than the
current single JSON response—for example, an SSE search session that emits an exact snapshot and
then a lexical or semantic update. Such a mode also requires request IDs, cancellation and
backpressure, stale-update guards, and metrics for speculative work that completed but was not
used. No parallel-search configuration is active in the MVP; this is a reserved implementation
option.

Neo4j Resource Search and Qdrant Document Chunk Search may run in parallel when permission scope is already known. A Resource match may also trigger a second Qdrant query scoped to the matched Resource IDs. Cross-database reads must be batched by Storage Binding; they must not issue one independent query per candidate.

After a Resource changes, the Resource outbox updates only stable Neo4j identity and system Project/Topic hierarchy Relationships. A separate PostgreSQL generation queue leases Resource metadata for an external Summary call; the call occurs outside a transaction. PostgreSQL admits work only for its singleton active generator profile. A profile change is an explicit compare-and-swap activation that advances an activation revision and cancels older leases; publish locks and verifies that fence before accepting an external result. Publishing then performs a source hash/version CAS and atomically appends the complete Semantic Card, advances its head, completes the generation job, and inserts a dedicated projection event. The card projector hydrates the current PostgreSQL head and atomically writes Summary, lexical text, and embedding text into Neo4j. The embedding Worker then leases current cards and embeds `embedding_text`, never an independent Summary record.

Ordinary business Connection transitions use their own PostgreSQL outbox and Connection projector. For one key, later projection work cannot pass an earlier incomplete event. Every derived write is guarded by source version, card/authority version, content hash, and—when applicable—a lease token. A card revision whose `embedding_content_hash` is unchanged reuses its current Embedding or in-flight lease; a changed hash invalidates it. Lexical/vector candidates carry both Resource source version and Semantic Card version; the application batch-checks both the authoritative Resource and PostgreSQL head, and Domain Graph Summaries use the same head check. A future document-processing Worker will rebuild MongoDB representations and Qdrant chunks after authoritative raw content changes in MinIO; its parsing, chunking, and metadata contracts are not defined by the current storage Adapters.

## 8. Minimal MVP Data Flow and Validation

Action and Calculation remain part of the complete conceptual model, but the MVP does not implement configurable Action Definitions, an Action Runner, or a Calculation Engine. The small number of operations needed to create, modify, and connect data may temporarily be implemented as fixed backend write commands. These commands only maintain necessary data constraints; they are not addressable Action Resources and do not validate the general Action abstraction.

The MVP only needs to complete the following shortest paths using the technical baseline above:

```text
User / Source → Fixed ingestion command → Topic / Entity / Property / content reference
Entity        → Connection → Project → Connection Graph
User question → AI → Hybrid retrieval + GraphRAG → Evidence context → Answer / View
Resource / Project Context → Asynchronous AI enrichment → Supporting Artifact → Index / View
Connection Candidate → User confirmation → Fixed write command → Connection Graph
Domain → View Definition → Frontend
```

Minimal validation scenarios:

1. **Ingestion and modeling**: Every Entity is created in one Topic and conforms to its single TopicTemplate. An SQL Topic validates a closed Property schema; a Document/Object Topic validates the corresponding content or reference. Potential duplicates do not block use.
2. **AI query and GraphRAG**: The same employee Entity enters two Projects through minimal Connections. AI finds the correct Entity from natural language, combines Properties, documents, structured data, and multi-hop Connections, and explains the graph context on which the answer relies.
3. **Background enrichment and feedback**: AI generates a Summary, Alias, Project context, and Connection Candidate. After a user confirms the candidate, it is written to the Connection Graph, and GraphRAG can use the new relationship in a subsequent query.
4. **View and frontend**: AI or a user can select an appropriate View. The frontend resolves at least one explicit View Definition for an Entity, Topic, and Project, reads authorized data, and presents it. When no custom View exists, it resolves a platform-provided default View Definition.

If these scenarios work without implementing Action, Calculation, microservices, or complex versioning protocols, the core MVP concepts form a complete end-to-end loop.

## 9. Minimal MVP Specification

The MVP requires only the following core capabilities:

1. Create an Entity: select one Topic and provide the minimum content required by its TopicTemplate for the primary storage method.
2. Connect a Domain to a Project: specify two endpoints and a ConnectionType; no additional context is required.
3. Complete an AI query: resolve relevant Resources from natural language, combine Resource, document, structured-data, and GraphRAG context, and return an explainable answer.
4. Complete AI enrichment: asynchronously generate Supporting Artifacts and Candidates, then strengthen retrieval and the Connection Graph through user-confirmed feedback.
5. Present a Domain: complete the presentation loop through the frontend using a View selected by AI or a user; use a default View when no custom View exists.

The MVP must include a complete AI loop and GraphRAG, but it does not require Action or Calculation to be creatable, retrievable, and executable Definitions.

Every new required field, universal attribute, or business execution mechanism must be justified by a scenario that already appears in the MVP and cannot be expressed with the existing concepts.
