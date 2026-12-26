/* Adapters: real backend (v1 + client graph store) → the internal shapes the
   views have always consumed. View components keep their rendering; only the
   data underneath changed. */

import { colorFor, iconFor, activeProjectIds, activeTopicIds } from '../config';
import { v1 } from './v1/client';
import {
  entityEdges, loadSummaries, memberEntityIds, projectTopicIds, StoreData, topicEntityIds
} from './v1/graphStore';
import type { ResourceResponse } from './v1/types';
import type {
  ConnectionWithPeer, EntityDetail, EntitySummary, Graph, GraphEdge, GraphNode,
  ProjectDetail, ProjectSummary, ProjectTopicSlice, ResourceRef, SearchHit,
  SearchResult, Source, Topic
} from './types';

/* ------------------------------ refs ------------------------------ */

export function refOf(data: StoreData, id: string): ResourceRef {
  const r = data.resources.get(id);
  if (!r) return { resource_id: id, resource_type: 'unknown', name: id };
  return {
    resource_id: r.resource_id,
    resource_type: r.resource_type === 'project' || r.resource_type === 'topic' || r.resource_type === 'entity'
      ? r.resource_type
      : 'unknown',
    name: r.name,
    topic_id: data.topicOf.get(id) ?? null
  };
}

export function entitySummaryOf(data: StoreData, r: ResourceResponse): EntitySummary {
  return {
    resource_id: r.resource_id,
    resource_type: 'entity',
    name: r.name,
    description: r.description,
    topic_id: data.topicOf.get(r.resource_id) ?? '',
    salience: data.degree.get(r.resource_id) ?? 0
  };
}

/* ---------------------------- projects ---------------------------- */

export function projectSummaryOf(data: StoreData, p: ResourceResponse): ProjectSummary {
  return {
    resource_id: p.resource_id,
    resource_type: 'project',
    name: p.name,
    icon: iconFor(p.resource_id),
    color: colorFor(p.resource_id),
    description: p.description,
    member_count: memberEntityIds(data, p.resource_id).size,
    topic_ids: projectTopicIds(data, p.resource_id)
  };
}

export function projectDetailOf(data: StoreData, p: ResourceResponse): ProjectDetail {
  const members = memberEntityIds(data, p.resource_id);
  const memberEntities = data.entities.filter((e) => members.has(e.resource_id));
  const topics: ProjectTopicSlice[] = projectTopicIds(data, p.resource_id).map((tid) => {
    const t = data.resources.get(tid);
    return {
      resource_id: tid,
      name: t?.name ?? tid,
      color: colorFor(tid),
      member_entity_count: memberEntities.filter((e) => data.topicOf.get(e.resource_id) === tid).length,
      entity_count: topicEntityIds(data, tid).length
    };
  });
  return {
    ...projectSummaryOf(data, p),
    topics,
    members: memberEntities.map((e) => entitySummaryOf(data, e))
  };
}

/* ----------------------------- topics ----------------------------- */

/* The mock's per-topic "sources" were ingestion fixtures; ingestion is a
   deferred backend track. The one authoritative schema-shaped thing a Topic
   has today is its TopicTemplate — surface it through the same source-card UI. */
function templateSource(data: StoreData, topicId: string): Source[] {
  const meta = data.topicMeta.get(topicId);
  if (!meta) return [];
  return [{
    source_id: meta.templateRef.resource_id,
    name: meta.templateName || 'Topic template',
    kind: 'sql',
    system: 'manju',
    freshness: `v${meta.templateRef.version}`,
    record_count: topicEntityIds(data, topicId).length,
    description: meta.templateDescription || 'Governing TopicTemplate (version-one, SQL).',
    schema: meta.properties.map((p) => [p.key, p.kind] as [string, string])
  }];
}

export function topicShapeOf(data: StoreData, t: ResourceResponse): Topic {
  return {
    resource_id: t.resource_id,
    resource_type: 'topic',
    name: t.name,
    color: colorFor(t.resource_id),
    description: t.description,
    entity_count: topicEntityIds(data, t.resource_id).length,
    template: { kind: 'sql', identity_key: null },
    sources: templateSource(data, t.resource_id)
  };
}

export function topicsOf(data: StoreData, projectId?: string): Topic[] {
  let list = data.topics;
  if (projectId && projectId !== 'all') {
    const wanted = new Set(projectTopicIds(data, projectId));
    list = list.filter((t) => wanted.has(t.resource_id));
  }
  return list.map((t) => topicShapeOf(data, t));
}

export function topicEntitiesLocal(
  data: StoreData,
  topicId: string,
  opts: { search?: string; limit?: number; offset?: number; sort?: 'salience' | 'name' } = {}
): { total: number; items: EntitySummary[] } {
  const q = (opts.search ?? '').toLowerCase().trim();
  const limit = Math.min(500, opts.limit ?? 50);
  const offset = opts.offset ?? 0;
  let items = data.entities
    .filter((e) => data.topicOf.get(e.resource_id) === topicId)
    .map((e) => entitySummaryOf(data, e));
  if (q) {
    items = items.filter((e) => {
      if (e.name.toLowerCase().includes(q) || (e.description || '').toLowerCase().includes(q)) return true;
      const props = data.entityProps.get(e.resource_id) ?? [];
      return props.some((p) => p.value != null && String(p.value).toLowerCase().includes(q));
    });
  }
  items.sort(opts.sort === 'name'
    ? (a, b) => a.name.localeCompare(b.name)
    : (a, b) => b.salience - a.salience || a.name.localeCompare(b.name));
  return { total: items.length, items: items.slice(offset, offset + limit) };
}

/* ---------------------------- entities ---------------------------- */

export async function entityDetailOf(data: StoreData, id: string): Promise<EntityDetail> {
  const detail = await v1.entity(id);
  const topicId = detail.owning_topic_resource_id;
  const topic = data.resources.get(topicId);
  const values = new Map(detail.property_values.map((p) => [p.key, p.value]));
  const memberships = data.connections
    .filter((c) =>
      (c.source === id && data.resources.get(c.target)?.resource_type === 'project') ||
      (c.target === id && data.resources.get(c.source)?.resource_type === 'project'))
    .map((c) => refOf(data, c.source === id ? c.target : c.source));
  return {
    resource_id: detail.resource.resource_id,
    resource_type: 'entity',
    name: detail.resource.name,
    description: detail.resource.description,
    topic_id: topicId,
    topic: {
      resource_id: topicId,
      name: topic?.name ?? topicId,
      color: colorFor(topicId)
    },
    salience: data.degree.get(id) ?? 0,
    properties: detail.property_definitions
      .filter((def) => values.get(def.key) != null)
      .map((def) => ({
        key: def.key,
        label: def.label,
        value: values.get(def.key) as string | number | boolean
      })),
    source_bindings: [],
    projects: memberships,
    source_version: detail.resource.source_version,
    property_schema: detail.property_definitions.map((def) => ({
      key: def.key, label: def.label, kind: def.kind, required: def.required
    }))
  };
}

export function entityConnectionsOf(data: StoreData, id: string): ConnectionWithPeer[] {
  return data.connections
    .filter((c) => c.source === id || c.target === id)
    .map((c) => ({
      source: c.source,
      connection_type: c.typeName,
      connection_type_id: c.typeId,
      target: c.target,
      direction: c.source === id ? 'out' as const : 'in' as const,
      peer: refOf(data, c.source === id ? c.target : c.source)
    }));
}

/* ------------------------------ graph ----------------------------- */

export function graphOf(
  data: StoreData,
  opts: { project?: string; level?: 'topic' | 'entity'; expand?: boolean } = {}
): Graph {
  const level = opts.level === 'entity' ? 'entity' : 'topic';
  const scoped = opts.project && opts.project !== 'all' ? opts.project : null;
  let ents = data.entities;
  let memberSet: Set<string> | null = null;

  const allEntityEdges = entityEdges(data);
  if (scoped) {
    memberSet = memberEntityIds(data, scoped);
    if (opts.expand) {
      const hop = new Set(memberSet);
      for (const c of allEntityEdges) {
        if (memberSet.has(c.source)) hop.add(c.target);
        if (memberSet.has(c.target)) hop.add(c.source);
      }
      ents = ents.filter((e) => hop.has(e.resource_id));
    } else {
      ents = ents.filter((e) => memberSet!.has(e.resource_id));
    }
  }

  const entSet = new Set(ents.map((e) => e.resource_id));
  const biz = allEntityEdges.filter((c) => entSet.has(c.source) && entSet.has(c.target));

  if (level === 'entity') {
    return {
      level,
      nodes: ents.map((e): GraphNode => ({
        ...entitySummaryOf(data, e),
        member: memberSet ? memberSet.has(e.resource_id) : true
      })),
      edges: biz.map((c): GraphEdge => ({ a: c.source, b: c.target, connection_type: c.typeName }))
    };
  }

  const agg = new Map<string, number>();
  for (const c of biz) {
    const ta = data.topicOf.get(c.source);
    const tb = data.topicOf.get(c.target);
    if (!ta || !tb || ta === tb) continue;
    const key = `${ta}|${tb}|${c.typeName}`;
    agg.set(key, (agg.get(key) ?? 0) + 1);
  }
  const tids = [...new Set(ents.map((e) => data.topicOf.get(e.resource_id)).filter(Boolean))] as string[];
  return {
    level,
    nodes: tids.map((tid): GraphNode => {
      const t = data.resources.get(tid);
      return {
        resource_id: tid,
        resource_type: 'topic',
        name: t?.name ?? tid,
        color: colorFor(tid),
        /* the topic's full registry count, not the in-scope slice — labels must
           match what a topic drill-in actually lists */
        entity_count: topicEntityIds(data, tid).length
      };
    }),
    edges: [...agg.entries()].map(([key, count]): GraphEdge => {
      const [a, b, connection_type] = key.split('|');
      return { a, b, connection_type, count };
    })
  };
}

/* ------------------------------ search ---------------------------- */

/* Both experiment scenarios share one backend and the search endpoint has no dataset
   filter, so results must be narrowed here. A Resource belongs to the active scenario
   when it is one of its Projects or Topics, or an Entity owned by one of its Topics. */
function inActiveScope(data: StoreData, resourceId: string, resourceType: string): boolean {
  if (resourceType === 'project') return activeProjectIds().has(resourceId);
  if (resourceType === 'topic') return activeTopicIds().has(resourceId);
  return activeTopicIds().has(data.topicOf.get(resourceId) ?? '');
}

export async function searchReal(
  data: StoreData,
  q: string,
  types?: string[],
  limit = 12
): Promise<SearchResult> {
  const wanted = (types?.length ? types : ['project', 'topic', 'entity']) as
    ('project' | 'topic' | 'entity')[];
  /* Over-fetch so that discarding the other scenario's hits still leaves a full page.
     50 is the search endpoint's own ceiling. */
  const res = await v1.searchResources(q, { types: wanted, limit: Math.min(50, limit * 4) });
  const scoped = res.items.filter((hit) =>
    inActiveScope(data, hit.resource.resource_id, hit.resource.resource_type)
  ).slice(0, limit);
  await loadSummaries(data, scoped.map((hit) => hit.resource.resource_id));
  return {
    items: scoped.map((hit): SearchHit => ({
      resource_id: hit.resource.resource_id,
      resource_type: (hit.resource.resource_type === 'project' || hit.resource.resource_type === 'topic'
        ? hit.resource.resource_type
        : 'entity'),
      name: hit.resource.name,
      topic_id: data.topicOf.get(hit.resource.resource_id) ?? null,
      snippet: (data.summaries.get(hit.resource.resource_id) ?? hit.resource.description ?? '').slice(0, 140),
      score: Number((1 / hit.rank).toFixed(2)),
      match_kind: hit.match_kind
    })),
    mode: res.mode,
    semantic_available: res.semantic_available,
    degraded_reason: res.degraded_reason
  };
}
