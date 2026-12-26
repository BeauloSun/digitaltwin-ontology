/* Thin typed client for the real backend (/api/v1). Single chokepoint like the
   original mock client, so auth headers land in one place when Principal/ACL
   arrives. Errors carry the backend's stable machine code (version_conflict…). */

import type {
  ConnectionKey, ConnectionTypeCatalogPageResponse, ConnectionTypeStructureCatalogResponse,
  CreateConnectionTypeRequest, CreateConnectionResponse, CreateEntityRequest,
  CreateProjectRequest, CreateTopicRequest, CreateTopicTemplateRequest,
  DefinitionDetailResponse, DomainGraphResponse, DomainResponse, EntityDetailResponse,
  RemoveConnectionResponse, ResourceFinderResponse, ResourcePageResponse,
  ResourceResponse, TopicDetailResponse, TopicEntityListPageResponse,
  UpdateEntityPropertiesRequest, V1ErrorBody, V1ResourceType, ViewBindingPageResponse,
  ViewSurface
} from './types';

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(`${status} ${message}`);
    this.status = status;
    this.code = code;
    this.details = details ?? {};
  }
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init
  });
  if (!res.ok) {
    let code = 'http_error';
    let message = res.statusText;
    let details: Record<string, unknown> | undefined;
    try {
      const body = (await res.json()) as V1ErrorBody;
      code = body?.error?.code || code;
      message = body?.error?.message || message;
      details = body?.error?.details;
    } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, code, message, details);
  }
  return res.json() as Promise<T>;
}

const qs = (params: Record<string, string | number | string[] | undefined>) => {
  const q = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined) continue;
    if (Array.isArray(value)) value.forEach((v) => q.append(key, v));
    else q.set(key, String(value));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
};

export const v1 = {
  health: () => http<{ status: string }>('/health'),

  /* ---- reads ---- */
  resources: (opts: { types?: V1ResourceType[]; cursor?: string; limit?: number } = {}) =>
    http<ResourcePageResponse>(`/api/v1/resources${qs({
      resource_type: opts.types, cursor: opts.cursor, limit: opts.limit ?? 200
    })}`),
  resource: (id: string) => http<ResourceResponse>(`/api/v1/resources/${id}`),
  searchResources: (q: string, opts: { types?: V1ResourceType[]; scope?: string; limit?: number } = {}) =>
    http<ResourceFinderResponse>(`/api/v1/search/resources${qs({
      q, resource_type: opts.types, scope_resource_id: opts.scope, limit: opts.limit ?? 20
    })}`),
  domainGraph: (rootId: string, limit = 200) =>
    http<DomainGraphResponse>(`/api/v1/domains/${rootId}/graph${qs({ limit })}`),
  connections: (cursor?: string) =>
    http<{ items: ConnectionKey[]; next_cursor: string | null }>(
      `/api/v1/connections${qs({ cursor, limit: 2000 })}`
    ),
  topic: (id: string) => http<TopicDetailResponse>(`/api/v1/topics/${id}`),
  topicEntities: (topicId: string, opts: { cursor?: string; limit?: number } = {}) =>
    http<TopicEntityListPageResponse>(`/api/v1/topics/${topicId}/entities${qs({
      cursor: opts.cursor, limit: opts.limit ?? 200
    })}`),
  entity: (id: string) => http<EntityDetailResponse>(`/api/v1/entities/${id}`),
  definition: (id: string, version?: number) =>
    http<DefinitionDetailResponse>(`/api/v1/definitions/${id}${qs({ version })}`),
  viewBindings: (targetIds: string[], surface?: ViewSurface) =>
    http<ViewBindingPageResponse>(`/api/v1/view-bindings${qs({
      target_resource_id: targetIds, surface
    })}`),
  connectionTypes: (opts: { cursor?: string; limit?: number } = {}) =>
    http<ConnectionTypeCatalogPageResponse>(`/api/v1/connection-types${qs({
      cursor: opts.cursor, limit: opts.limit ?? 200
    })}`),
  connectionTypeStructures: () =>
    http<ConnectionTypeStructureCatalogResponse>('/api/v1/connection-type-structures'),

  /* ---- modeling writes ---- */
  createTopicTemplate: (body: CreateTopicTemplateRequest) =>
    http<DefinitionDetailResponse>('/api/v1/topic-templates', { method: 'POST', body: JSON.stringify(body) }),
  createConnectionType: (body: CreateConnectionTypeRequest) =>
    http<DefinitionDetailResponse>('/api/v1/connection-types', { method: 'POST', body: JSON.stringify(body) }),
  createProject: (body: CreateProjectRequest) =>
    http<DomainResponse>('/api/v1/projects', { method: 'POST', body: JSON.stringify(body) }),
  createTopic: (body: CreateTopicRequest) =>
    http<TopicDetailResponse>('/api/v1/topics', { method: 'POST', body: JSON.stringify(body) }),
  createEntity: (body: CreateEntityRequest) =>
    http<DomainResponse>('/api/v1/entities', { method: 'POST', body: JSON.stringify(body) }),
  updateEntityProperties: (id: string, body: UpdateEntityPropertiesRequest) =>
    http<DomainResponse>(`/api/v1/entities/${id}/properties`, { method: 'PATCH', body: JSON.stringify(body) }),
  createConnection: (key: ConnectionKey) =>
    http<CreateConnectionResponse>('/api/v1/connections', { method: 'POST', body: JSON.stringify(key) }),
  removeConnection: (key: ConnectionKey) =>
    http<RemoveConnectionResponse>('/api/v1/connections', { method: 'DELETE', body: JSON.stringify(key) })
};
