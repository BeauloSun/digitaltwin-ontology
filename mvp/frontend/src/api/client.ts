/* Thin typed client for the Manju backend contract.
   Base URL: VITE_API_BASE_URL if set; otherwise same-origin (Vite dev proxy → mock). */

import type {
  AskResponse, Candidate, DatasetSubmission, EntityDetail, EntitySummary,
  ConnectionWithPeer, Graph, Org, ProjectDetail, ProjectSummary,
  SearchHit, Source, Topic, ViewDefinition
} from './types';

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      message = body?.error?.message || message;
    } catch { /* non-JSON error body */ }
    throw new Error(`${res.status} ${message}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  org: () => http<Org>('/api/org'),
  projects: () => http<{ items: ProjectSummary[] }>('/api/projects'),
  project: (id: string) => http<ProjectDetail>(`/api/projects/${id}`),
  topics: (projectId?: string) =>
    http<{ items: Topic[] }>(`/api/topics${projectId && projectId !== 'all' ? `?project=${projectId}` : ''}`),
  topic: (id: string) => http<Topic>(`/api/topics/${id}`),
  topicEntities: (id: string, opts: { search?: string; limit?: number; offset?: number; sort?: 'salience' | 'name' } = {}) => {
    const q = new URLSearchParams();
    if (opts.search) q.set('search', opts.search);
    if (opts.limit != null) q.set('limit', String(opts.limit));
    if (opts.offset != null) q.set('offset', String(opts.offset));
    if (opts.sort) q.set('sort', opts.sort);
    return http<{ total: number; items: EntitySummary[] }>(`/api/topics/${id}/entities?${q}`);
  },
  entity: (id: string) => http<EntityDetail>(`/api/entities/${id}`),
  entityConnections: (id: string) => http<{ items: ConnectionWithPeer[] }>(`/api/entities/${id}/connections`),
  graph: (opts: { project?: string; level?: 'topic' | 'entity'; expand?: boolean } = {}) => {
    const q = new URLSearchParams();
    if (opts.project) q.set('project', opts.project);
    q.set('level', opts.level || 'topic');
    if (opts.expand) q.set('expand', '1');
    return http<Graph>(`/api/graph?${q}`);
  },
  search: (q: string, types?: string[], limit = 12) => {
    const p = new URLSearchParams({ q, limit: String(limit) });
    if (types?.length) p.set('types', types.join(','));
    return http<{ items: SearchHit[] }>(`/api/resources/search?${p}`);
  },
  ask: (question: string, projectId?: string) =>
    http<AskResponse>('/api/ask', { method: 'POST', body: JSON.stringify({ question, scope: { project_id: projectId || 'all' } }) }),
  candidates: (status: 'pending' | 'all' = 'pending') => http<{ items: Candidate[] }>(`/api/candidates?status=${status}`),
  confirmCandidate: (id: string) => http<{ candidate: Candidate }>(`/api/candidates/${id}/confirm`, { method: 'POST' }),
  rejectCandidate: (id: string) => http<{ candidate: Candidate }>(`/api/candidates/${id}/reject`, { method: 'POST' }),
  submitDatasets: (items: DatasetSubmission[]) =>
    http<{ created: { topic_id: string; topic_name: string; source: Source }[] }>('/api/datasets', { method: 'POST', body: JSON.stringify({ items }) }),
  view: (resourceId: string) => http<ViewDefinition>(`/api/views/${resourceId}`)
};
