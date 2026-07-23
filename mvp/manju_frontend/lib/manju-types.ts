/** Public JSON contracts shared with the Manju MVP FastAPI boundary. */

export type DomainResourceType = "entity" | "project" | "topic";

export type ResourceType =
  | DomainResourceType
  | "topic_template"
  | "connection_type"
  | "view"
  | "action"
  | "calculation";

export type ActiveResourceStatus = "active";
export type PropertyKind =
  | "text"
  | "integer"
  | "decimal"
  | "boolean"
  | "date"
  | "datetime";
export type ViewSurface = "detail" | "list";
export type ViewLayout = "auto" | "form" | "table" | "cards";
export type ViewBindingTargetKind = "domain" | "topic_template";
export type JsonPropertyScalar = string | number | boolean | null;

export interface HealthResponse {
  status: "ok";
}

export interface ResourceResponse {
  resource_id: string;
  resource_type: ResourceType;
  name: string;
  description: string;
  status: string;
  source_version: number;
}

export interface ResourcePageResponse {
  items: ResourceResponse[];
  next_cursor: string | null;
}

export type ResourceSearchMode = "exact" | "lexical" | "semantic" | "hybrid";
export type ResourceSearchMatchKind =
  | "resource_id_exact"
  | "name_exact"
  | "lexical"
  | "semantic"
  | "hybrid";
export type ResourceSearchDegradedReason =
  | "embedding_provider_not_configured"
  | "embedding_provider_unavailable";

export interface ResourceSearchHitResponse {
  resource: ResourceResponse;
  match_kind: ResourceSearchMatchKind;
  rank: number;
  lexical_rank: number | null;
  semantic_rank: number | null;
}

export interface ResourceSearchResponse {
  query: string;
  mode: ResourceSearchMode;
  semantic_available: boolean;
  degraded_reason: ResourceSearchDegradedReason | null;
  items: ResourceSearchHitResponse[];
}

export interface TopicEntityListItemResponse {
  resource: ResourceResponse;
  property_values: PropertyValueResponse[];
}

export interface TopicEntityPageResponse {
  items: TopicEntityListItemResponse[];
  next_cursor: string | null;
}

export interface DomainGraphNodeResponse {
  resource: ResourceResponse;
  summary: string | null;
}

export interface DomainGraphConnectionResponse {
  source_resource_id: string;
  connection_type_resource_id: string;
  target_resource_id: string;
}

export type ConnectionWriteStatus = "created" | "already_exists";

export interface ConnectionWriteResponse extends DomainGraphConnectionResponse {
  status: ConnectionWriteStatus;
}

export interface DeleteConnectionResponse extends DomainGraphConnectionResponse {
  status: "removed" | "not_found";
}

export interface ReplaceConnectionInput {
  current: CreateConnectionInput;
  replacement: CreateConnectionInput;
}

export interface ReplaceConnectionResponse {
  current: DomainGraphConnectionResponse;
  replacement: DomainGraphConnectionResponse;
  status: "replaced" | "unchanged" | "not_found";
}

export interface DomainGraphResponse {
  root: ResourceResponse;
  nodes: DomainGraphNodeResponse[];
  connections: DomainGraphConnectionResponse[];
  pending_projection: boolean;
  truncated: boolean;
}

export interface DefinitionRef {
  resource_id: string;
  version: number;
}

export interface PropertyDefinition {
  key: string;
  label: string;
  kind: PropertyKind;
  required: boolean;
}

export interface ViewFieldResponse {
  property_key: string;
  label: string | null;
}

export interface DefinitionSpecResponse {
  kind: "topic_template" | "connection_type" | "view";
  storage_kind: "sql" | null;
  properties: PropertyDefinition[];
  structure_key: string | null;
  directionality: "directed" | "symmetric" | null;
  allowed_source_types: DomainResourceType[];
  allowed_target_types: DomainResourceType[];
  surface: ViewSurface | null;
  layout: ViewLayout | null;
  fields: ViewFieldResponse[];
}

export interface DefinitionResponse {
  resource: ResourceResponse;
  current_ref: DefinitionRef;
}

export interface DefinitionDetailResponse {
  definition: DefinitionResponse;
  version: DefinitionRef;
  spec: DefinitionSpecResponse;
}

export interface ConnectionTypeCatalogItemResponse extends DefinitionDetailResponse {
  system_managed: boolean;
  selectable: boolean;
}

export interface ConnectionTypePageResponse {
  items: ConnectionTypeCatalogItemResponse[];
  next_cursor: string | null;
}

export interface ConnectionTypeStructureResponse {
  structure_key: string;
  directionality: "directed" | "symmetric";
  allowed_source_types: DomainResourceType[];
  allowed_target_types: DomainResourceType[];
}

export interface ConnectionTypeStructureCatalogResponse {
  items: ConnectionTypeStructureResponse[];
}

export interface DomainResponse {
  resource: ResourceResponse;
  parent_project_resource_id: string | null;
  parent_topic_resource_id: string | null;
  template_ref: DefinitionRef | null;
  owning_topic_resource_id: string | null;
}

export interface TopicDetailResponse {
  resource: ResourceResponse;
  template_ref: DefinitionRef;
  parent_topic_resource_id: string | null;
}

export interface PropertyValueResponse {
  key: string;
  value: JsonPropertyScalar;
}

export interface EntityDetailResponse {
  resource: ResourceResponse;
  owning_topic_resource_id: string;
  topic_template_ref: DefinitionRef;
  property_definitions: PropertyDefinition[];
  property_values: PropertyValueResponse[];
}

export interface ViewBindingResponse {
  target_resource_id: string;
  surface: ViewSurface;
  target_kind: ViewBindingTargetKind;
  view_ref: DefinitionRef;
  binding_version: number;
}

export interface ViewBindingPageResponse {
  items: ViewBindingResponse[];
}

export interface ApiErrorDetail {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface ApiErrorResponse {
  error: ApiErrorDetail;
}

export interface PropertyDefinitionInput {
  key: string;
  label: string;
  kind: PropertyKind;
  required?: boolean;
}

export interface CreateTopicTemplateInput {
  resource_id: string;
  name: string;
  description?: string;
  status?: ActiveResourceStatus;
  storage_kind?: "sql";
  properties: PropertyDefinitionInput[];
}

export interface CreateConnectionTypeInput {
  resource_id: string;
  name: string;
  description?: string;
  status?: ActiveResourceStatus;
  structure_key: string;
}

export interface CreateConnectionInput {
  source_resource_id: string;
  connection_type_resource_id: string;
  target_resource_id: string;
}

export interface CreateProjectInput {
  resource_id: string;
  name: string;
  description?: string;
  status?: ActiveResourceStatus;
  parent_project_resource_id?: string | null;
}

export interface CreateTopicInput {
  resource_id: string;
  name: string;
  description?: string;
  status?: ActiveResourceStatus;
  template_ref: DefinitionRef;
  parent_topic_resource_id?: string | null;
}

export interface CreateEntityInput {
  resource_id: string;
  topic_resource_id: string;
  name: string;
  description?: string;
  status?: ActiveResourceStatus;
  property_values: Record<string, JsonPropertyScalar>;
}

export interface UpdateEntityPropertiesInput {
  expected_source_version: number;
  set_values?: Record<string, JsonPropertyScalar>;
  unset_property_keys?: string[];
}

export interface ResourceListOptions {
  resourceTypes?: ResourceType[];
  status?: ActiveResourceStatus[];
  cursor?: string;
  limit?: number;
}

export interface ConnectionTypeListOptions {
  cursor?: string;
  limit?: number;
}

export interface FindViewBindingsOptions {
  targetResourceIds: string[];
  surface?: ViewSurface;
}
