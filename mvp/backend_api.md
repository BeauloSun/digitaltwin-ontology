# Manju MVP Backend API Contract

Status: frontend handoff baseline for the currently implemented backend slice.

The running FastAPI application is the authoritative HTTP contract. This document explains
cross-endpoint semantics that are difficult to express in JSON Schema alone; request and response
fields, enum values, required fields, and error schemas remain defined by OpenAPI.

## 1. Discovery

| Item | Local URL |
| --- | --- |
| API base | `http://127.0.0.1:8000` |
| Health | `GET /health` |
| OpenAPI JSON | `GET /openapi.json` |
| Swagger UI | `GET /docs` |
| ReDoc | `GET /redoc` |
| Versioned application API | `/api/v1` |

Every OpenAPI operation has a stable `operationId`, a typed request where applicable, a typed
response, and the shared `ErrorResponse` envelope. Frontend clients should be generated from
`/openapi.json` rather than
duplicating request types by hand.

## 2. Current Capability Boundary

The following capabilities are implemented and covered by backend tests:

- Resource registry listing, exact reads, type filtering, and cursor pagination.
- Staged exact, lexical, and optionally semantic Resource finding, including one-hop scope
  filtering.
- TopicTemplate, ConnectionType, and View creation and Definition reads.
- Project, Topic, and SQL Entity creation.
- Sparse SQL Entity Property reads and optimistic updates.
- Structural Connection create, replace, remove, and one-hop graph reads.
- View Binding create/replace and lookup.
- PostgreSQL-authoritative, versioned Semantic Cards with Summary generation through
  an optional OpenAI-compatible external API and rebuildable Neo4j projection.
- Optional OpenAI-compatible Embedding projection and on-demand semantic query fallback.

The following conceptual MVP capabilities are intentionally **not** exposed by this API yet:

- Principal, ACL, tenant, or permission enforcement.
- Ask Manju/chat, evidence-pack generation, or answer streaming.
- Qdrant Document Chunk Search, MongoDB Document Topics, or S3 Object Topics.
- HTTP management endpoints for Semantic Cards, automatic Connection candidates, or user
  confirmation workflows. Semantic Card generation currently runs only as a background worker.
- Action and Calculation.
- AI usage/cost reporting. External model calls are recorded through the `UsageMeter` Port to an
  append-only ledger (`MANJU_USAGE_LEDGER_PATH`), but no `/api/v1` route reads it. The frontend's
  AI usage page is served by a Vite dev-server plugin at `/api/usage`, which is **not** part of
  this API and must not be relied on outside local development.

Frontend code may build the implemented Semantic Workspace now. It should keep Ask Manju and the
other deferred capabilities behind explicit unavailable/mock states until their backend contracts
are designed; it must not infer undocumented endpoints.

## 3. Shared Conventions

### Resource identity

`resource_id` is the only public identity across PostgreSQL, Neo4j, HTTP, and future stores. It is
opaque and does not encode Resource type or storage location. The accepted transport grammar is a
URL-segment-safe ASCII value of 1–128 characters beginning with a letter or digit.

`resource_type` distinguishes `entity`, `project`, `topic`, `topic_template`, `connection_type`,
`view`, and the reserved post-MVP types `action` and `calculation`.

### Authority and projection lag

PostgreSQL is authoritative for Resources, Domain metadata, Definitions, structured Properties,
View Bindings, current business Connections, Semantic Card versions/current heads, and the active
Semantic Card generator profile. Neo4j holds rebuildable Resource Search and native Connection
Graph projections.

A successful authoritative Resource or Connection write may be visible in PostgreSQL before its
Neo4j projection catches up. Connection commands report the committed PostgreSQL outcome; a graph
read immediately afterward may briefly omit the new Relationship or retain a deleted one.
An internal projection fence rejects any worker result older than the highest applied
`authority_revision`, including after Relationship deletion.
`DomainGraphResponse.pending_projection` currently reports stale or missing Resource projection
for its root, not per-Connection outbox status. The frontend should render authoritative content,
optimistically reflect a successful Connection command when appropriate, and may show a
non-blocking “view still refreshing” state.

### Optimistic versions

`source_version` changes when an authoritative Resource changes. Entity Property updates require
`expected_source_version`. View Binding updates optionally accept `expected_binding_version`.
A stale version returns HTTP `409` with error code `version_conflict` and the current version in
`error.details` when known.

### Pagination

Resource and Topic Entity listings use opaque cursor pagination. Send `next_cursor` unchanged as
the next request's `cursor`. Do not parse or synthesize cursor contents.

### Errors

All expected and unexpected failures use:

```json
{
  "error": {
    "code": "stable_machine_code",
    "message": "Safe user-facing summary.",
    "details": {}
  }
}
```

Common statuses are `404 resource_not_found`, `409 resource_already_exists` or
`version_conflict`, `422 validation_error`/`invalid_request`/`invalid_reference`/
`invalid_properties`, and `500 internal_error`. Unknown JSON fields are rejected.

## 4. Resource and Retrieval Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/resources` | List Resources; repeat `resource_type` to filter multiple types. |
| `GET /api/v1/resources/{resource_id}` | Read current authoritative shared metadata. |
| `GET /api/v1/search/resources` | Find Resource addresses by `q`, optional types and optional Domain scope. |
| `GET /api/v1/domains/{root_id}/graph` | Read a bounded one-hop native Connection graph projection with authoritative Resource hydration. |
| `GET /api/v1/definitions/{resource_id}` | Read current or explicit immutable Definition version. |
| `GET /api/v1/topics/{resource_id}` | Read Topic metadata and its TopicTemplate reference. |
| `GET /api/v1/topics/{topic_id}/entities` | List the Topic's Entities and sparse Properties. |
| `GET /api/v1/entities/{resource_id}` | Read Entity schema and sparse Property values. |
| `GET /api/v1/view-bindings` | Resolve bindings for repeated `target_resource_id` values. |

### Resource Finder behavior

The Finder always normalizes and validates the query, then:

1. Checks authoritative Resource ID/name exact matches inside the requested scope.
2. Returns exact hits immediately without calling the Embedding provider.
3. Runs a text-only Neo4j lexical search and re-reads every candidate from PostgreSQL.
4. Returns the current lexical hits immediately without calling the Embedding provider.
5. Only after an authoritative lexical miss, requests one query embedding and runs an
   embedding-only Neo4j search.
6. For every lexical or semantic candidate, re-reads both the Resource and its current PostgreSQL
   Semantic Card head; a mismatched `source_version` or `card_version` is rejected before return.

Domain Graph Summary content uses the same current-head check. Connection and Resource identity
projection may lag without blocking the authoritative object, but an older projected Summary or
search Card is never treated as current API content.

`mode` describes the stage that produced the response: `exact`, `lexical`, or `semantic`.
The response schema retains `hybrid` as a compatibility value, but the staged Finder does not emit
it. `semantic_available` means semantic lookup is configured or, when attempted, succeeded.
`degraded_reason` is populated only when the chain reaches semantic fallback but the provider is
either not configured or unavailable.

The lexical stage is full-text/token retrieval rather than typo correction, and the semantic stage
currently returns ranked vector candidates without a minimum cosine threshold. These relevance
thresholds require measured model- and corpus-specific calibration; they are not silently guessed
by the API.

Scope is relevance filtering, not authorization:

- Project: the Project and its direct Domain Connection neighbors.
- Topic: the Topic, directly owned Entities, and direct Domain Connection neighbors.
- Entity: the Entity and its direct Domain Connection neighbors.
- No `scope_resource_id`: global Resource search.

The first version does not recursively expand multiple Connection hops.

## 5. Modeling Endpoints

| Method and path | Purpose |
| --- | --- |
| `POST /api/v1/topic-templates` | Create a version-one SQL TopicTemplate. |
| `GET /api/v1/connection-type-structures` | List the platform-controlled endpoint signatures available to new ConnectionTypes. |
| `GET /api/v1/connection-types` | List active ConnectionTypes and whether each is customer-selectable. |
| `POST /api/v1/connection-types` | Create a uniquely named version-one ConnectionType from one controlled `structure_key`. |
| `POST /api/v1/views` | Create a version-one View Definition. |
| `POST /api/v1/projects` | Create a Project, optionally under another Project. |
| `POST /api/v1/topics` | Create a Topic governed by one TopicTemplate version. |
| `POST /api/v1/entities` | Create an Entity in one Topic with validated sparse Properties. |
| `PATCH /api/v1/entities/{resource_id}/properties` | Set/unset Properties with optimistic concurrency. |
| `GET /api/v1/connections` | List active source, ConnectionType and target IDs from PostgreSQL. Pass `next_cursor` back as `cursor` until null. The page limit defaults to 2,000 and cannot exceed it. |
| `POST /api/v1/connections` | Idempotently create a structural Connection. |
| `PUT /api/v1/connections` | Atomically replace one exact Connection with another. |
| `DELETE /api/v1/connections` | Idempotently remove one exact Connection. |
| `PUT /api/v1/view-bindings/{target_resource_id}/{surface}` | Select a View for a surface. |

### TopicTemplate and Entity rules

The current storage contract is SQL only. A Topic selects exactly one TopicTemplate version. An
Entity belongs to exactly one Topic, may omit optional template Properties, and may not supply a
Property absent from the template. Required template Properties must be present. Properties are
JSON scalar values at the HTTP boundary; other Resources must be represented through Connections,
not Property values.

### Connection identity

Customers create a Connection in two explicit steps: select an existing active, customer-selectable
ConnectionType, or create a new ConnectionType and then select it. Creating a ConnectionType does
not accept arbitrary direction and endpoint sets; the request references one `structure_key` from
`GET /connection-type-structures`. ConnectionType names are unique within the ConnectionType
namespace after trimming, folding repeated whitespace, and ignoring case. The two system hierarchy
types remain visible for inspection but are marked `system_managed=true` and `selectable=false`.

A Connection has no separate ID. Its structural identity is:

```text
(source_resource_id, connection_type_resource_id, target_resource_id)
```

ConnectionType existence, active status, directionality, and allowed endpoint Resource types are
validated on every write. A Connection request contains only its two endpoint IDs and an existing
`connection_type_resource_id`; it cannot supply or override the Type structure inline.
For removal and replacement, send the exact key returned by the graph. Connections contain no
business Property values. The response status communicates idempotent outcomes such as
`already_exists`, `not_found`, or `unchanged`. These statuses describe the committed PostgreSQL
authority; Neo4j Relationship visibility is asynchronous.

### View resolution

A View is an addressable, versioned Definition but is not directly presented as user data. The
frontend reads its spec through the Definition endpoint after resolving a View Binding. `surface`
currently selects `detail` or `list`; the View spec determines its supported layout and
Property fields. A View affects presentation only and grants no permissions.

## 6. Minimal Frontend Workflows

### Bootstrap a SQL Topic

1. `POST /api/v1/topic-templates`.
2. `POST /api/v1/topics` with the returned exact `template_ref`.
3. Optionally create a View and set a View Binding.
4. `POST /api/v1/entities` with that Topic and template-conforming Properties.

### Open a Resource

1. Address it through Finder, Resource listing, Canvas, or an existing Connection.
2. Read shared metadata from `/api/v1/resources/{resource_id}`.
3. For Topic or Entity, use its typed detail endpoint; for Project use the shared Resource read.
4. Resolve View Bindings and fetch the selected View Definition.
5. For a Domain, read `/api/v1/domains/{resource_id}/graph` to display Connections.

### Add a Resource to a Project

1. Find both Domain endpoints and an applicable ConnectionType.
2. `POST /api/v1/connections` with the three-part structural key.
3. Refresh the Project or Domain graph after the successful outcome.

## 7. Local Runtime

The API process, PostgreSQL-to-Neo4j mechanical projector, PostgreSQL, and Neo4j are required for
the implemented frontend workflows. The semantic projector is required only when all Embedding
settings are configured. Without it, Resource Finder remains operational in exact/lexical mode and
returns an explicit semantic degradation reason.

The backend currently binds to loopback and must not be exposed to another host until authorization
is implemented.
