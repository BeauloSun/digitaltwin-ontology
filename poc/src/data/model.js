/* ── Graph 1 · The Semantic Twin — Manju's core model ──────────────────────
   Every block below is a real backend concept, not a diagram-only box.
   Source of truth: mvp/backend_design_en.md §2–§5 (conceptual baseline v0.7)
   and mvp/backend_api.md §2 for what is actually exposed today. */

export const MODEL = {
  title: 'The Semantic Twin',
  lead: 'One model maps the whole company. **Domain** is what exists in the business; **Definition** is how the system is allowed to understand, connect, present and act on it; **Resource** is the shared addressing and governance root that both sit under.',
  legend: [
    { st: 'live', label: 'built in the MVP' },
    { st: 'partial', label: 'partly built' },
    { st: 'post', label: 'post-MVP — modelled, not implemented' }
  ],

  /* the two conceptual categories (never persisted — derived from resource_type) */
  groups: [
    {
      id: 'domain', name: 'Domain', q: 'What is the system describing?', color: '#3fe3d6',
      members: ['project', 'topic', 'entity'],
      lead: 'The company as a business person would name it. Only a Domain may be an endpoint of a Connection.',
      bullets: [
        'Three concrete types — Project, Topic, Entity — each recursing into itself (a Subproject is still a Project; a Subtopic is still a Topic).',
        'The Project → Topic → Entity ladder is the default product navigation, not one mixed-type tree in the database.',
        '“Domain” is a category, not a resource_type: the system derives it from the concrete type and never stores it.'
      ],
      status: 'live'
    },
    {
      id: 'definition', name: 'Definition', q: 'How may the system understand and use it?', color: '#a78bfa',
      members: ['topictemplate', 'connectiontype', 'view', 'action', 'calculation'],
      lead: 'The rules of the world. A Definition is an independent, addressable, versioned, reusable Resource — never a field hanging off an Entity.',
      bullets: [
        'An unbound Definition can be discovered and reused from a Library; a Binding says where it applies.',
        'Ontology emerges incrementally from Topics, TopicTemplates and ConnectionTypes — no complete taxonomy has to be designed up front.',
        'AI may propose a Definition; only a user-confirmed write makes it authoritative.'
      ],
      status: 'partial'
    }
  ],

  /* the addressing root that wraps both groups */
  root: {
    id: 'resource', name: 'Resource', tag: 'addressing + governance root', color: '#e7b24d', status: 'live',
    lead: 'Every first-class semantic object that must be independently addressable, retrievable and separately authorized.',
    bullets: [
      'One opaque, immutable `resource_id` is the only public identity across PostgreSQL, Neo4j, the HTTP API, every index and every deep link. It encodes no type, no hierarchy and no storage location.',
      '`resource_type` carries the concrete type: entity · project · topic · topic_template · connection_type · view (+ the reserved action and calculation).',
      'Being a Resource means addressable and governable — it does not mean everything may be connected to everything.',
      'Not everything with an id is a Resource: Property, Connection, Binding, Version, Run, Evidence and Document Chunk are not.'
    ],
    example: 'ent-kiln-2 · top-machinery · proj-ops — the same string the sphere, the panel, the API and the URL all use.'
  },

  /* leaf concepts */
  blocks: {
    project: {
      name: 'Project', group: 'domain', color: '#3fe3d6', status: 'live', axis: 'horizontal',
      lead: 'A business context that horizontally composes many Domains through Connections.',
      bullets: [
        'Holds only Resource metadata — name, description — plus Connections. It carries no business properties of its own.',
        'Bringing an Entity into a Project is exactly one structural Connection: two endpoints and a ConnectionType. No role, reason or confidence is required.',
        'Projects recurse: a Subproject is still a Project, projected as a system-managed `project_contains_project` Connection.'
      ],
      example: 'Plant Operations · Kiln #2 Rebuild 2026 · Energy Efficiency'
    },
    topic: {
      name: 'Topic', group: 'domain', color: '#3fe3d6', status: 'live', axis: 'vertical',
      lead: 'A vertical grouping of similar Entities that also fixes their logical storage boundary and structural rules.',
      bullets: [
        'A Topic selects exactly one TopicTemplate version — that template governs every Entity inside it.',
        'Topic is the logical storage boundary: its Entities share one Storage Binding — the same table, collection or object prefix.',
        'A Topic exists independently and may be reused by many Projects at once.',
        'Future sharding or migration may move the physical rows; it must never change the Topic’s or its Entities’ identity.'
      ],
      example: 'Machinery · Employees · Batches · Buildings · Sensors'
    },
    entity: {
      name: 'Entity', group: 'domain', color: '#3fe3d6', status: 'live', axis: 'cell',
      lead: 'A concrete business identity: a person, device, location, event — or an entire dataset registered as one thing.',
      bullets: [
        'Created in exactly one Topic, conforming to exactly one TopicTemplate.',
        'May bind to many external Sources and enter many Projects through Connections without ever being duplicated.',
        'Input for which no Topic has been chosen is not an Entity yet — it stays in the ingestion staging area.',
        'When identity is uncertain a searchable Provisional Entity may be created. Similarity produces candidates; it never auto-merges.'
      ],
      example: 'Kiln #2 · R. Okonkwo · batch CLK-2606-118'
    },
    topictemplate: {
      name: 'TopicTemplate', group: 'definition', color: '#a78bfa', status: 'partial',
      lead: 'Declares a Topic’s primary storage method and the property structure and validation its Entities must satisfy.',
      bullets: [
        'SQL — a closed schema: only declared Properties are allowed, required ones must be present, an individual Entity cannot add or drop fields.',
        'Document / Object — content or a storage reference is required; structured Properties stay optional metadata.',
        'MVP status: the SQL template is implemented end to end; Document and Object templates are designed but not exposed.'
      ],
      example: 'machinery_v1 — asset_tag (required) · model · commissioned_on · line'
    },
    connectiontype: {
      name: 'ConnectionType', group: 'definition', color: '#a78bfa', status: 'live',
      lead: 'Declares the semantics, direction and allowed endpoints of a Connection.',
      bullets: [
        'A new type must select one platform-governed endpoint signature (`structure_key`) — direction and endpoint types cannot be invented inline.',
        'Names are unique after trimming, folding whitespace and ignoring case.',
        'The two system hierarchy types (project_contains_project, topic_contains_topic) stay visible for inspection but are not customer-selectable.'
      ],
      example: 'maintains · operates · located_in · topic_member_of_project'
    },
    view: {
      name: 'View', group: 'definition', color: '#a78bfa', status: 'partial',
      lead: 'Declares how a Domain is presented and which interaction entry points it offers.',
      bullets: [
        'Bound per target and surface (detail | list); the spec chooses layout and property fields.',
        'When nothing is bound the platform generates a default View mechanically from the TopicTemplate and Resource metadata — a real parseable Definition, not a hard-coded frontend fallback.',
        'A View controls presentation only. It grants no data permission and cannot trigger an Action.',
        'MVP status: View Definitions and Bindings exist in the API; the server-side resolve-or-generate read is still pending, so the frontend composes the default today.'
      ],
      example: 'entity detail · topic list · project overview'
    },
    action: {
      name: 'Action', group: 'definition', color: '#a78bfa', status: 'post',
      lead: 'The only sanctioned way to change a Base Fact or the outside world.',
      bullets: [
        'An Action may also read or collect and return a result — the point is that every authoritative change passes through one.',
        'The MVP substitutes a small set of fixed backend write commands. They keep the data constraints but are not addressable Action Resources.',
        'Post-MVP: IoT operations and organizational workflows are the first targets.'
      ],
      example: 'schedule maintenance · raise a work order · close a batch'
    },
    calculation: {
      name: 'Calculation', group: 'definition', color: '#a78bfa', status: 'post',
      lead: 'Declares an input format, a calculation method and an output contract, and produces recomputable Derived Facts.',
      bullets: [
        'Every Run explicitly selects its data sources instead of discovering inputs automatically.',
        'May use AI internally as long as its derivation provenance is retained.',
        'Post-MVP: until it exists, an AI conclusion stays a Supporting Artifact and is never written as a business fact.'
      ],
      example: 'clinker yield per kiln-hour · downtime attribution'
    }
  },

  /* the three association mechanisms — the arrows in the diagram */
  links: [
    {
      id: 'connection', name: 'Connection', ends: 'Domain → Domain', color: '#3fe3d6', status: 'live',
      lead: 'A relationship in the business world — the only association between Domains.',
      bullets: [
        'No independent id. Its identity is exactly (source, connection_type, target); a symmetric type normalizes endpoint order.',
        'Expresses a relationship only. It stores and updates no business values — a Connection that needs a value is a missing Property or Entity.',
        'PostgreSQL is authoritative; Neo4j holds a rebuildable native projection that may briefly lag a successful write.',
        'Provenance may be base or derived, and must always be traceable to its source.'
      ],
      example: 'R. Okonkwo —maintains→ Kiln #2 · Kiln #2 —member_of→ Plant Operations'
    },
    {
      id: 'binding', name: 'Binding / Activation', ends: 'Domain or platform ↔ Definition', color: '#e7b24d', status: 'partial',
      lead: 'Configures where a Definition applies; Activation says the Binding is currently in force.',
      bullets: [
        'A Topic binds a TopicTemplate; a target + surface binds a View; the platform context binds shared Definitions.',
        'Binding and Activation grant no data-read or execution permission — they only scope applicability.',
        'MVP status: View Bindings and the Topic→Template binding are implemented; a general Definition Library and activation lifecycle are not.'
      ],
      example: 'Topic “Machinery” ← machinery_v1 · Entity detail surface ← view-machine-detail'
    },
    {
      id: 'dependency', name: 'Dependency / Reference', ends: 'Definition → Definition', color: '#a78bfa', status: 'post',
      lead: 'A dependency or reference between capabilities.',
      bullets: [
        'Hard dependencies required for execution must not form a cycle.',
        'Versioning and compatibility protocols are deliberately deferred until the concepts are confirmed.',
        'Not part of the Evidence Graph — a Definition dependency is not business evidence.'
      ],
      example: 'a Calculation referencing the TopicTemplate whose Properties it consumes'
    }
  ],

  /* Property is the fourth thing people always ask about; it is not a Resource */
  property: {
    name: 'Property', color: '#5aa6ff', status: 'live',
    lead: 'Scalar or structured data belonging to the Entity itself — not a Resource.',
    bullets: [
      'A Property must never stand in for another Domain. The moment a value resolves to a Domain it becomes a Connection.',
      'A Topic governs its Entities’ Properties through its TopicTemplate.',
      'A Property may be a Base Fact or a Derived Fact, and must be traceable to its source either way.'
    ],
    example: 'model = "FLSmidth 4.2m" ✓ · operator = "R. Okonkwo" ✗ — that is a Connection'
  },

  /* who is allowed to produce which class of information */
  facts: [
    { k: 'Base Fact', by: 'Action  ·  MVP: fixed write commands', color: '#3fd99b', v: 'Original or authoritative information. A Calculation may never overwrite it.' },
    { k: 'Derived Fact', by: 'Calculation', color: '#e7b24d', v: 'Derived from declared inputs — may be invalidated, deleted and recomputed.' },
    { k: 'Supporting Artifact', by: 'System or AI', color: '#a78bfa', v: 'Summaries, embeddings, indexes, drafts, candidates. Not a business fact, and invalidated when a source changes.' }
  ],

  /* the image's table, restated in the real model */
  matrix: {
    caption: 'Topics are the columns — vertical, same kind, one storage boundary. Projects are the rows — horizontal business context across kinds. An Entity sits where the two meet, and is reached from either side by Connection. It is never copied into the second one.',
    cols: [
      { id: 'top-machinery', name: 'Machinery' },
      { id: 'top-employees', name: 'Employees' },
      { id: 'top-batches', name: 'Batches' }
    ],
    rows: [
      {
        id: 'proj-ops', name: 'Plant Operations',
        cells: [
          { name: 'Kiln #2', shared: true },
          { name: 'R. Okonkwo', shared: true },
          { name: 'CLK-2606-118', shared: false }
        ]
      },
      {
        id: 'proj-rebuild', name: 'Kiln #2 Rebuild 2026',
        cells: [
          { name: 'Kiln #2', shared: true },
          { name: 'R. Okonkwo', shared: true },
          { name: '—', shared: false, empty: true }
        ]
      }
    ],
    note: 'Kiln #2 and R. Okonkwo appear in both rows — one Entity, two Connections, zero duplicates.'
  },

  /* the rules that keep the model honest — the part worth arguing about in review */
  rules: [
    { k: 'One identity', v: 'One business identity → one stable Entity. Sources bind to it; they do not fork it.' },
    { k: 'One owning Topic', v: 'An Entity is created in exactly one Topic and conforms to exactly one TopicTemplate.' },
    { k: 'Values vs relationships', v: 'A Property never represents another Domain; once a value resolves to a Domain it is a Connection.' },
    { k: 'No free-floating IDs', v: 'Having an id does not make something a Resource. Connections, Bindings, Versions and Chunks are not addressable Resources.' },
    { k: 'AI proposes, never commits', v: 'AI may generate Candidates and Supporting Artifacts. Identity, Topic, Schema, Connection and View changes need a user-confirmed write.' },
    { k: 'One authority per fact', v: 'PostgreSQL owns identity, definitions, properties and connection state; MinIO/S3 owns raw bytes; Neo4j, Qdrant and MongoDB hold rebuildable projections.' }
  ]
};
