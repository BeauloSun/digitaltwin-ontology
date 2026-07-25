/* Internal view-model shapes for the Manju frontend.
   Historically a mirror of the mock contract; now frontend-owned: adapters in
   src/api/adapters.ts compose these from the real /api/v1 contract
   (src/api/v1/types.ts) plus the client graph store. */

export type ResourceType = 'project' | 'topic' | 'entity';
export type StorageKind = 'sql' | 'document' | 'object';

export interface ResourceRef {
  resource_id: string;
  resource_type: ResourceType | 'unknown';
  name: string;
  topic_id?: string | null;
}

export interface Org {
  name: string;
  tagline: string;
}

export interface ProjectSummary {
  resource_id: string;
  resource_type: 'project';
  name: string;
  icon: string;
  color: string;
  description: string;
  member_count: number;
  topic_ids: string[];
}

export interface ProjectTopicSlice {
  resource_id: string;
  name: string;
  color?: string;
  member_entity_count: number;
  entity_count: number;
}

export interface ProjectDetail extends ProjectSummary {
  topics: ProjectTopicSlice[];
  members: EntitySummary[];
}

export interface Source {
  source_id: string;
  name: string;
  kind: StorageKind;
  system: string;
  freshness: string;
  record_count: number;
  description: string;
  schema: [string, string][];
  user_created?: boolean;
}

export interface Topic {
  resource_id: string;
  resource_type: 'topic';
  name: string;
  color: string;
  description: string;
  entity_count?: number;
  template: { kind: StorageKind; identity_key: string | null };
  sources: Source[];
  user_created?: boolean;
}

export interface EntitySummary {
  resource_id: string;
  resource_type: 'entity';
  name: string;
  description: string;
  topic_id: string;
  salience: number;
  member?: boolean;
}

/* Per-property provenance chips return when the ingestion/Source-Binding track
   lands on the backend; until then `source` stays absent and the panel renders
   values without chips. */
export interface PropertyWithProvenance {
  key: string;
  label: string;
  value: string | number | boolean;
  source?: { source_id: string; dataset: string; record: string };
}

export interface EntityDetail {
  resource_id: string;
  resource_type: 'entity';
  name: string;
  description: string;
  topic_id: string;
  topic: { resource_id: string; name: string; color: string };
  salience: number;
  properties: PropertyWithProvenance[];
  source_bindings: { source_id: string; external_key: string }[];
  projects: ResourceRef[];
  /* authoritative optimistic-concurrency version (real backend) */
  source_version: number;
  /* full template property schema, for the editor (values may be sparse) */
  property_schema: { key: string; label: string; kind: string; required: boolean }[];
}

export interface Connection {
  source: string;
  connection_type: string;
  target: string;
  provenance?: 'human' | 'ai' | 'ai_confirmed' | 'system';
  confidence?: number;
}

export interface ConnectionWithPeer extends Connection {
  direction: 'in' | 'out';
  peer: ResourceRef;
  /* ConnectionType resource id — the wire identity used by connection commands
     (connection_type above carries the display name) */
  connection_type_id: string;
}

/* graph nodes are topic summaries (level=topic) or entity summaries (level=entity) */
export interface GraphNode {
  resource_id: string;
  resource_type: 'topic' | 'entity';
  name: string;
  color?: string;
  entity_count?: number;
  description?: string;
  topic_id?: string;
  salience?: number;
  member?: boolean;
}

export interface GraphEdge {
  a: string;
  b: string;
  connection_type: string;
  count?: number;
  provenance?: string;
  confidence?: number;
}

export interface Graph {
  level: 'topic' | 'entity';
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface SearchHit {
  resource_id: string;
  resource_type: ResourceType;
  name: string;
  topic_id?: string | null;
  snippet: string;
  score: number;
  /* which Finder stage matched (real backend): resource_id_exact | name_exact | lexical | semantic */
  match_kind?: string;
}

/* Search envelope with the real Finder's staged-search telemetry. */
export interface SearchResult {
  items: SearchHit[];
  mode?: 'exact' | 'lexical' | 'semantic' | 'hybrid';
  semantic_available?: boolean;
  degraded_reason?: string | null;
}

export interface AskResponse {
  question: string;
  answer: string;
  citations: SearchHit[];
  view_hint: { resource_id: string; resource_type: ResourceType } | null;
  engine: string;
}

export interface DatasetSubmission {
  kind: StorageKind;
  name: string;
  description?: string;
  topic_id?: string;
  new_topic?: { name: string; description?: string; template_kind?: StorageKind; identity_key?: string };
  schema?: [string, string][];
  record_count?: number;
  freshness?: string;
  sample?: unknown[][];
  files?: { name: string; size: number; type: string }[];
}

export interface ViewSection {
  type: 'summary' | 'properties' | 'connections' | 'sources' | 'topics' | 'members' | 'entities';
  title?: string;
  provenance?: boolean;
  display?: string;
  /* property keys selected by a bound View Definition (real backend) */
  fields?: string[];
}

export interface ViewDefinition {
  view_id: string;
  kind: 'detail' | 'table' | 'form';
  generated: boolean;
  applies_to: string;
  resource_id: string;
  title: string;
  sections: ViewSection[];
}
