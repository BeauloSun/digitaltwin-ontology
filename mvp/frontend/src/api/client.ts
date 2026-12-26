/* The data façade the views consume. Same surface as the original mock-backed
   client, now composed from the real backend:
     - reads: /api/v1 + the client graph store (src/api/v1/graphStore.ts)
     - writes: the real modeling API (wizard onboarding)
     - ask: honestly-simulated engine over real search + graph (engine badge)
   Candidates are gone — the backend has no enrichment pipeline yet and the
   surface was removed from the product for now. */

import { ORG } from '../config';
import {
  entityConnectionsOf, entityDetailOf, graphOf, projectDetailOf, projectSummaryOf,
  searchReal, topicEntitiesLocal, topicShapeOf, topicsOf
} from './adapters';
import { askSimulated } from './v1/ask';
import { ApiError, v1 } from './v1/client';
import { invalidateStore, loadStore, loadSummaries } from './v1/graphStore';
import { commitDatasets } from './v1/onboarding';
import { resolveView } from './v1/viewResolver';
import type {
  ConnectionWithPeer, EntityDetail, EntitySummary, Graph, Org, ProjectDetail,
  ProjectSummary, SearchResult, Topic, ViewDefinition
} from './types';
import type { AskResponse, DatasetSubmission } from './types';
import type { OnboardResult } from './v1/onboarding';

export { ApiError };

export const api = {
  org: async (): Promise<Org> => ORG,

  projects: async (): Promise<{ items: ProjectSummary[] }> => {
    const data = await loadStore();
    return { items: data.projects.map((p) => projectSummaryOf(data, p)) };
  },

  project: async (id: string): Promise<ProjectDetail> => {
    const data = await loadStore();
    const p = data.resources.get(id);
    if (!p || p.resource_type !== 'project') throw new Error('404 project not found');
    return projectDetailOf(data, p);
  },

  topics: async (projectId?: string): Promise<{ items: Topic[] }> => {
    const data = await loadStore();
    return { items: topicsOf(data, projectId) };
  },

  topic: async (id: string): Promise<Topic> => {
    const data = await loadStore();
    const t = data.resources.get(id);
    if (!t || t.resource_type !== 'topic') throw new Error('404 topic not found');
    return topicShapeOf(data, t);
  },

  topicEntities: async (
    id: string,
    opts: { search?: string; limit?: number; offset?: number; sort?: 'salience' | 'name' } = {}
  ): Promise<{ total: number; items: EntitySummary[] }> => {
    const data = await loadStore();
    return topicEntitiesLocal(data, id, opts);
  },

  entity: async (id: string): Promise<EntityDetail> => {
    const data = await loadStore();
    return entityDetailOf(data, id);
  },

  entityConnections: async (id: string): Promise<{ items: ConnectionWithPeer[] }> => {
    const data = await loadStore();
    return { items: entityConnectionsOf(data, id) };
  },

  graph: async (
    opts: { project?: string; level?: 'topic' | 'entity'; expand?: boolean } = {}
  ): Promise<Graph> => {
    const data = await loadStore();
    return graphOf(data, opts);
  },

  search: async (q: string, types?: string[], limit = 12): Promise<SearchResult> => {
    const data = await loadStore();
    return searchReal(data, q, types, limit);
  },

  ask: (question: string, projectId?: string): Promise<AskResponse> =>
    askSimulated(question, projectId),

  submitDatasets: async (items: DatasetSubmission[]): Promise<{ created: OnboardResult[] }> => {
    const created = await commitDatasets(items);
    invalidateStore();
    return { created };
  },

  /* Semantic Card summary for a resource, if the card pipeline has produced
     one (null while generation/projection is pending). */
  cardSummary: async (resourceId: string): Promise<string | null> => {
    const data = await loadStore();
    await loadSummaries(data, [resourceId]);
    return data.summaries.get(resourceId) ?? null;
  },

  view: async (resourceId: string): Promise<ViewDefinition> => {
    const data = await loadStore();
    let resource = data.resources.get(resourceId);
    if (!resource) {
      try {
        resource = await v1.resource(resourceId);
      } catch {
        throw new Error('404 resource not found');
      }
    }
    return resolveView(resource);
  }
};
