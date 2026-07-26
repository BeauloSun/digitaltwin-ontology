/* Typed mirror of the real backend contract (manju_backend, /api/v1).
   The running OpenAPI at http://127.0.0.1:8000/openapi.json is the source of
   truth (stable operationIds; see mvp/backend_api.md). Only the fields the
   frontend consumes are modeled here. */

export type V1ResourceType =
  | 'entity' | 'project' | 'topic' | 'topic_template'
  | 'connection_type' | 'view' | 'action' | 'calculation';

export type PropertyKind = 'text' | 'integer' | 'decimal' | 'boolean' | 'date' | 'datetime';
export type ViewSurface = 'detail' | 'list';
export type ViewLayout = 'table' | 'cards';
export type ConnectionDirectionality = 'directed' | 'symmetric';
export type PropertyScalar = string | boolean | number | null;

export interface ResourceResponse {
  resource_id: string;
  resource_type: V1ResourceType;
  name: string;
  description: string;
  status: string;
  source_version: number;
}

export interface ResourcePageResponse {
  items: ResourceResponse[];
  next_cursor: string | null;
}

/* ---- Resource Finder ---- */

export type FinderMode = 'exact' | 'lexical' | 'semantic' | 'hybrid';
export type MatchKind = 'resource_id_exact' | 'name_exact' | 'lexical' | 'semantic' | 'hybrid';
export type DegradedReason =
  | 'embedding_provider_not_configured'
  | 'embedding_provider_unavailable';

export interface ResourceFinderHitResponse {
  resource: ResourceResponse;
  match_kind: MatchKind;
  rank: number;
  lexical_rank?: number | null;
  semantic_rank?: number | null;
}

export interface ResourceFinderResponse {
  query: string;
  mode: FinderMode;
  semantic_available: boolean;
  degraded_reason: DegradedReason | null;
  items: ResourceFinderHitResponse[];
}

/* ---- Domain graph ---- */

export interface DomainGraphNodeResponse {
  resource: ResourceResponse;
  summary?: string | null;
}

export interface DomainGraphConnectionResponse {
  source_resource_id: string;
  connection_type_resource_id: string;
  target_resource_id: string;
}

export interface DomainGraphResponse {
  root: ResourceResponse;
  nodes: DomainGraphNodeResponse[];
  connections: DomainGraphConnectionResponse[];
  pending_projection: boolean;
  truncated: boolean;
}

/* ---- Definitions ---- */

export interface PropertyDefinitionResponse {
  key: string;
  label: string;
  kind: PropertyKind;
  required: boolean;
}

export interface ViewFieldResponse {
  property_key: string;
  label?: string | null;
}

export interface DefinitionRef {
  resource_id: string;
  version: number;
}

/* The spec is one merged shape discriminated by `kind`; fields irrelevant to
   the kind come back null/empty (verified against the running /openapi.json). */
export interface DefinitionSpecResponse {
  kind: 'topic_template' | 'connection_type' | 'view';
  storage_kind: 'sql' | null;
  properties: PropertyDefinitionResponse[];
  structure_key: string | null;
  directionality: ConnectionDirectionality | null;
  allowed_source_types: V1ResourceType[];
  allowed_target_types: V1ResourceType[];
  surface: ViewSurface | null;
  layout: ViewLayout | null;
  fields: ViewFieldResponse[];
}

export interface DefinitionEnvelope {
  resource: ResourceResponse;
  current_ref: DefinitionRef;
}

export interface DefinitionDetailResponse {
  definition: DefinitionEnvelope;
  version: DefinitionRef;
  spec: DefinitionSpecResponse;
}

/* ---- Topics / Entities ---- */

export interface TopicDetailResponse {
  resource: ResourceResponse;
  template_ref: DefinitionRef;
  parent_topic_resource_id: string | null;
}

export interface PropertyValueResponse {
  key: string;
  value: PropertyScalar;
}

export interface TopicEntityListItemResponse {
  resource: ResourceResponse;
  property_values: PropertyValueResponse[];
}

export interface TopicEntityListPageResponse {
  items: TopicEntityListItemResponse[];
  next_cursor: string | null;
}

export interface EntityDetailResponse {
  resource: ResourceResponse;
  owning_topic_resource_id: string;
  topic_template_ref: DefinitionRef;
  property_definitions: PropertyDefinitionResponse[];
  property_values: PropertyValueResponse[];
}

/* ---- View bindings ---- */

export interface ViewBindingResponse {
  target_resource_id: string;
  surface: ViewSurface;
  view_ref: DefinitionRef;
  binding_version: number;
}

export interface ViewBindingPageResponse {
  items: ViewBindingResponse[];
}

/* ---- Connection types catalog / structures ---- */

export interface ConnectionTypeCatalogItemResponse extends DefinitionDetailResponse {
  system_managed: boolean;
  selectable: boolean;
}

export interface ConnectionTypeCatalogPageResponse {
  items: ConnectionTypeCatalogItemResponse[];
  next_cursor: string | null;
}

export interface ConnectionTypeStructureResponse {
  structure_key: string;
  directionality: ConnectionDirectionality;
  allowed_source_types: V1ResourceType[];
  allowed_target_types: V1ResourceType[];
}

export interface ConnectionTypeStructureCatalogResponse {
  items: ConnectionTypeStructureResponse[];
}

/* ---- Modeling writes ---- */

export interface CreateTopicTemplateRequest {
  resource_id: string;
  name: string;
  description?: string;
  status?: 'active';
  storage_kind?: 'sql';
  properties: { key: string; label: string; kind: PropertyKind; required?: boolean }[];
}

export interface CreateConnectionTypeRequest {
  resource_id: string;
  name: string;
  description?: string;
  status?: 'active';
  structure_key: string;
}

export interface CreateProjectRequest {
  resource_id: string;
  name: string;
  description?: string;
  status?: 'active';
  parent_project_resource_id?: string;
}

export interface CreateTopicRequest {
  resource_id: string;
  name: string;
  description?: string;
  status?: 'active';
  template_ref: DefinitionRef;
  parent_topic_resource_id?: string;
}

export interface CreateEntityRequest {
  resource_id: string;
  name: string;
  description?: string;
  status?: 'active';
  topic_resource_id: string;
  property_values: Record<string, PropertyScalar>;
}

export interface UpdateEntityPropertiesRequest {
  expected_source_version: number;
  set_values?: Record<string, PropertyScalar>;
  unset_property_keys?: string[];
}

export interface ConnectionKey {
  source_resource_id: string;
  connection_type_resource_id: string;
  target_resource_id: string;
}

export interface CreateConnectionResponse {
  status: 'created' | 'already_exists';
  connection: ConnectionKey;
}

export interface RemoveConnectionResponse {
  status: 'removed' | 'not_found';
}

export interface DomainResponse {
  resource: ResourceResponse;
}

/* ---- Errors ---- */

export interface V1ErrorBody {
  error: { code: string; message: string; details?: Record<string, unknown> };
}
