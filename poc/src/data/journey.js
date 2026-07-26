/* ── Graph 3 · User journey — every function a person can trigger ──────────
   The whole of Graph 1 collapses into one block here: nobody edits an ontology.
   People connect sources, frame projects, look, ask, and act; the model is what
   makes those five things add up. Status is the same claim as Graph 2. */

export const CORE = {
  name: 'The Semantic Twin',
  tag: 'all of Graph 1, as one block',
  domain: { name: 'Domain — what exists', items: ['Project', 'Topic', 'Entity'] },
  definition: { name: 'Definition — the rules', items: ['TopicTemplate', 'ConnectionType', 'View', 'Action*', 'Calculation*'] },
  glue: 'Connection  ·  Binding  ·  Property',
  base: 'one resource_id everywhere  ·  PostgreSQL authoritative  ·  Neo4j + vector projections',
  note: '* post-MVP',
  inLabel: 'fixed write commands — the only way in',
  outLabel: 'retrieval · GraphRAG · Views — the only way out'
};

/* the first-run story, left to right */
export const RAIL = [
  { k: 'First hour', v: 'Frame one Project and one Topic. Commit a handful of Entities by hand. The twin is already navigable.' },
  { k: 'First day', v: 'Connect the real sources for that Topic. Draw the connections that matter. Ask the first question and see what is missing.' },
  { k: 'First week', v: 'Add the neighbouring Topics until a question crosses three of them. Confirm the AI’s connection suggestions instead of drawing them.' },
  { k: 'Steady state', v: 'People ask; the graph answers with citations. New sources land as Connections, not as new spreadsheets.' }
];

const LX = 24, RX = 1046, BW = 250, BH = 76;
const LY = [148, 254, 360, 466, 572, 678];
const RY = [126, 224, 322, 420, 518, 616, 714];

/* ── what the user puts in ────────────────────────────────────────────── */
export const IN = [
  {
    id: 'connect', n: 1, x: LX, y: LY[0], icon: '🔌', st: 'planned',
    name: 'Connect a source',
    does: 'Point Manju at a database, a spreadsheet, an object bucket or a stack of scanned ledgers, with scoped read credentials.',
    gives: 'Raw records land in a staging area. Nothing is a fact yet — no Topic has been chosen, so nothing is an Entity.',
    touches: ['Source Binding', 'Entity'],
    where: 'Add data → Connect a source',
    gap: 'Not built. The wizard can create structure but cannot read a source; OCR, Excel and connectors are the missing ingestion track.'
  },
  {
    id: 'topic', n: 2, x: LX, y: LY[1], icon: '🗂', st: 'live',
    name: 'Shape a Topic',
    does: 'Name a group of similar things — Machinery, Employees, Batches — and accept or edit the property schema proposed for it.',
    gives: 'A Topic plus its TopicTemplate: the storage boundary for those Entities and the rules every one of them must satisfy.',
    touches: ['Topic', 'TopicTemplate'],
    where: 'Add data → Choose or create a Topic',
    gap: 'SQL topics only. Document and object topics are designed but not creatable.'
  },
  {
    id: 'commit', n: 3, x: LX, y: LY[2], icon: '✓', st: 'partial',
    name: 'Review & commit Entities',
    does: 'Check the rows, fix what the parse got wrong, commit.',
    gives: 'Addressable Entities with validated properties — each one created in exactly one Topic, each one findable from that moment on.',
    touches: ['Entity', 'Property'],
    where: 'Add data → Review',
    gap: 'Live against the real API, but the values are typed in rather than parsed, and properties carry no provenance chips yet.'
  },
  {
    id: 'project', n: 4, x: LX, y: LY[3], icon: '◈', st: 'live',
    name: 'Frame a Project',
    does: 'Create the business context you actually care about — a plant, a rebuild, an efficiency push — and give it a name.',
    gives: 'A horizontal context that can compose anything, across every Topic, without moving or copying a single Entity.',
    touches: ['Project', 'Connection'],
    where: 'Explorer → New project'
  },
  {
    id: 'connectrel', n: 5, x: LX, y: LY[4], icon: '⇄', st: 'live',
    name: 'Connect things',
    does: 'Say that this person maintains that machine; pull an Entity into a Project. Pick an existing ConnectionType or define a new one from a governed signature.',
    gives: 'Typed Connections — the edges every later answer walks. Membership of a Project is exactly one of these.',
    touches: ['Connection', 'ConnectionType'],
    where: 'Resource panel → Connect'
  },
  {
    id: 'confirm', n: 6, x: LX, y: LY[5], icon: '⌾', st: 'planned',
    name: 'Confirm a suggestion',
    does: 'Accept, reject or defer an AI-proposed connection, alias, duplicate or topic candidate.',
    gives: 'The only route from an AI guess to a fact. Confirmation triggers a normal write; nothing else does.',
    touches: ['Connection', 'Entity'],
    where: 'Inbox (UI exists, engine does not)',
    gap: 'Candidate generation and the confirm/reject endpoints are both unbuilt — this is what makes the model self-improving, so it matters more than it looks.'
  }
];

/* ── what the user gets back ──────────────────────────────────────────── */
export const OUT = [
  {
    id: 'twin', n: 7, x: RX, y: RY[0], icon: '🏭', st: 'live',
    name: 'Walk the digital twin',
    does: 'Fly the site in 3D and click any object.',
    gives: 'Where things physically are and what is live right now — the view a plant manager reads without training.',
    touches: ['Entity', 'Project'],
    where: '🏭 Digital Twin'
  },
  {
    id: 'sphere', n: 8, x: RX, y: RY[1], icon: '🌐', st: 'live',
    name: 'Read the sphere',
    does: 'Zoom from the whole company, into one Project, into one Topic, down to the most connected Entities.',
    gives: 'Structure and density: which Topics are shared, which are isolated, where the graph is thin.',
    touches: ['Project', 'Topic', 'Connection'],
    where: '🌐 Sphere'
  },
  {
    id: 'explorer', n: 9, x: RX, y: RY[2], icon: '☰', st: 'live',
    name: 'Browse the explorer',
    does: 'Lists, filters and drill-down for the people who would rather have a table than a planet.',
    gives: 'The same resources, same ids, no 3D — and the fastest route to a specific record.',
    touches: ['Project', 'Topic', 'Entity'],
    where: '☰ Explorer'
  },
  {
    id: 'search', n: 10, x: RX, y: RY[3], icon: '⌕', st: 'live',
    name: 'Search anything',
    does: 'One box. Exact identity first, then full text, then meaning.',
    gives: 'Finds a resource by its name — or by what it is about when nobody remembers the name.',
    touches: ['Resource', 'Semantic Card'],
    where: 'Topbar search',
    gap: 'Semantic fallback needs an embedding provider; without one the app says so instead of pretending.'
  },
  {
    id: 'open', n: 11, x: RX, y: RY[4], icon: '▤', st: 'partial',
    name: 'Open a resource',
    does: 'Select anything, anywhere, and get a panel: properties, connections, neighbours, and a way deeper.',
    gives: 'The presented form of a Domain — chosen by a View, not hard-coded per screen.',
    touches: ['View', 'Binding', 'Property'],
    where: 'Resource panel',
    gap: 'The default View is composed in the browser; the server-side resolve-or-generate read is still pending.'
  },
  {
    id: 'ask', n: 12, x: RX, y: RY[5], icon: '💬', st: 'partial',
    name: 'Ask a question',
    does: 'Type a business question in plain language, optionally scoped to one Project.',
    gives: 'The point of the whole platform: an answer grounded in your own graph, with citation chips back to the exact resources it used.',
    touches: ['Resource', 'Connection', 'Semantic Card'],
    where: 'Ask dock',
    gap: 'Retrieval runs in the browser and generation in a dev server. No evidence pack, no permission recheck, no multi-hop GraphRAG yet.'
  },
  {
    id: 'act', n: 13, x: RX, y: RY[6], icon: '⚡', st: 'planned',
    name: 'Act on the answer',
    does: 'Trigger a controlled Action, run a Calculation, export or raise an alert from what you just learned.',
    gives: 'The loop closes: an insight becomes a change in the world, and that change comes back in as a Base Fact.',
    touches: ['Action', 'Calculation'],
    where: '—',
    gap: 'Post-MVP by design. Until it exists the journey stops at the recommendation.'
  }
];

export const LOOP = {
  text: 'What comes out goes back in: a confirmed suggestion, a corrected property or a completed Action re-enters as an ordinary write, and the next answer is better than the last.'
};

export const LAYOUT = { LX, RX, BW, BH, core: { x: 420, y: 118, w: 480, h: 682 }, w: 1320, h: 900 };

/* the honest one-liner for the share-out */
export const VERDICT = 'Everything on the right of the block is live except the two that matter most — the grounded answer and the action. Everything on the left is live except the two that feed it — the source connector and the confirmation loop.';

/* ── the operational-intelligence cycle ────────────────────────────────────
   Onboarding builds the twin. This is the loop the twin runs forever after:
   the business changes, rules notice, history explains, the twin updates, and
   people act on what it shows — which changes the business again.
   Stage order IS the cycle; edge i runs from stage i to stage i+1 (mod 5). */

export const OI_RING = { cx: 590, cy: 392, r: 282, bw: 224, bh: 86, w: 1180, h: 700, top: 40 };

export const OI_LEAD = 'Onboarding is finite — it ends when the twin exists. This is the part that never ends. The twin is a **link in the loop, not the destination**: it is updated by what the business does, and read for what the business should do next.';

export const OI_VERDICT = 'One of the five links is built. Two are half-built. Two have not been started — and they are the two that make it a loop rather than a dashboard.';

export const OI_CENTRE = {
  k: 'OI cycle',
  v: 'runs continuously,',
  v2: 'once onboarding ends'
};

export const OI_STAGES = [
  {
    id: 'bau', n: 1, icon: '⚙', name: 'BAU Triggers', sub: 'what the business does all day', st: 'planned',
    does: 'The ordinary events of running the company: a shift ends, a batch closes, a delivery lands, a sensor crosses a threshold, an invoice is raised. Nobody performs these for Manju’s benefit — they are simply what happens.',
    gives: 'A stream of real-world change for the platform to notice. The loop has no other entry point: if nothing is observed, nothing downstream can fire.',
    touches: ['Entity', 'Property', 'Source Binding'],
    where: '—',
    gap: 'Nothing observes them yet. Source connectors and the IoT/stream tier are both unbuilt, so today a human types the change in through the Add-data wizard.'
  },
  {
    id: 'rules', n: 2, icon: '⚖', name: 'Rules', sub: 'business conditions, set by the user', st: 'planned',
    does: 'The user writes down the conditions worth reacting to, in business language: “kiln downtime over 30 minutes in one shift”, “clinker yield below 92%”, “a supplier misses two deliveries running”.',
    gives: 'A named, reusable, versioned condition to check each trigger against. Rules are the operator’s judgement made explicit — not the AI’s guess.',
    touches: ['Definition', 'Property', 'ConnectionType'],
    where: '—',
    gap: 'There is no Rule Definition type. In the model it belongs beside Calculation and Action: declared once, bound where it applies, evaluated by an engine that does not exist yet. AI may propose rules; only a user may make one authoritative.'
  },
  {
    id: 'pattern', n: 3, icon: '📈', name: 'Pattern', sub: 'past data + the twin’s change history', st: 'partial',
    does: 'The rule is matched not against a single reading but against what the twin has looked like over time — previous values, previous connections, and every revision in between.',
    gives: 'Context, which is the whole difference between an alarm and an insight. “Downtime is up” only means something against last month; “this supplier is slipping” exists only as a shape in history.',
    touches: ['Semantic Card versions', 'authority revisions', 'Derived Fact'],
    where: '—',
    gap: 'Half-built, and it is the useful half: PostgreSQL already keeps append-only Semantic Card versions, monotonic connection authority revisions and per-resource source_version, so the change history is genuinely there. What is missing is anything that reads it as a series — no baselines, no comparison window, no matcher.'
  },
  {
    id: 'twin', n: 4, icon: '🌐', name: 'Semantic Twin', sub: 'the company as one model', st: 'live',
    does: 'A matched pattern is written back as fact: a property moves, a connection appears or retires, a derived value lands. The twin stops being a snapshot of onboarding day and becomes current.',
    gives: 'One addressable, current picture of the company that every later question is answered from. All of Graph 1, in one block.',
    touches: ['Entity', 'Connection', 'Property', 'Base / Derived Fact'],
    where: 'Sphere · Digital Twin · Explorer',
    gap: 'Built — but only fixed write commands can change it. A rule cannot write anything of its own until Calculation exists for derived facts and Action for base facts.'
  },
  {
    id: 'oi', n: 5, icon: '💡', name: 'Operational Intelligence', sub: 'what the twin gives back', st: 'partial',
    does: 'The twin is read for decisions: a cited answer to a plain-language question, a metric against its own history, an alert when a rule fires, a view scoped to a role.',
    gives: 'The business insight the entire platform exists for — grounded in the company’s own data, with the evidence attached rather than asserted.',
    touches: ['View', 'Semantic Card', 'Connection graph'],
    where: 'Ask dock · resource panel',
    gap: 'Ask returns cited answers today, but retrieval runs in the browser and generation in a dev server. No alerting, no metric-over-time, no scheduled evaluation — so intelligence has to be pulled by a person asking, never pushed.'
  }
];

/* labels ride the arcs between consecutive stages; the last one closes the loop */
export const OI_EDGES = [
  { label: ['check'] },
  { label: ['match with'] },
  { label: ['updates'] },
  { label: ['provide'] },
  { label: ['make business decisions', 'to change'] }
];

export const OI_NOTE = 'The loop is closed by a person today, and that is the honest design: a human reads the intelligence and changes how the business runs. Post-MVP an Action can close it directly — and the moment it can, every write still has to be traceable to the rule and the evidence that caused it.';
