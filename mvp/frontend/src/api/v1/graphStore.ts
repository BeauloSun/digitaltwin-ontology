/* Compose the active scenario from topic pages and the paginated PostgreSQL
   connection inventory. One-hop reads remain useful for individual Semantic
   Cards, but sampling their roots misses memberships in large projects. */

import { activeProjectIds, activeTopicIds } from '../../config';
import { v1 } from './client';
import type {
  ConnectionDirectionality, PropertyDefinitionResponse, PropertyValueResponse,
  ResourceResponse, V1ResourceType
} from './types';

export interface ConnectionRecord {
  source: string;
  typeId: string;
  typeName: string;
  target: string;
}

export interface ConnectionTypeInfo {
  resource_id: string;
  name: string;
  structure_key: string;
  directionality: ConnectionDirectionality;
  allowed_source_types: V1ResourceType[];
  allowed_target_types: V1ResourceType[];
  system_managed: boolean;
  selectable: boolean;
}

export interface TopicMeta {
  templateRef: { resource_id: string; version: number };
  parentTopicId: string | null;
  templateName: string;
  templateDescription: string;
  properties: PropertyDefinitionResponse[];
}

export interface StoreData {
  resources: Map<string, ResourceResponse>;
  projects: ResourceResponse[];
  topics: ResourceResponse[];
  entities: ResourceResponse[];
  connectionTypes: Map<string, ConnectionTypeInfo>;
  topicMeta: Map<string, TopicMeta>;
  topicOf: Map<string, string>;
  entityProps: Map<string, PropertyValueResponse[]>;
  connections: ConnectionRecord[];
  /* Semantic Card summaries harvested from domain-graph nodes (may be sparse
     while card generation/projection is catching up — render as "pending"). */
  summaries: Map<string, string>;
  degree: Map<string, number>;
  pendingProjection: boolean;
  truncated: boolean;
}

export interface StoreProgress {
  phase: 'registry' | 'entities' | 'graphs' | 'done';
  done: number;
  total: number;
}

type ProgressListener = (p: StoreProgress) => void;
const progressListeners = new Set<ProgressListener>();
export function onStoreProgress(cb: ProgressListener): () => void {
  progressListeners.add(cb);
  return () => progressListeners.delete(cb);
}
const emit = (p: StoreProgress) => progressListeners.forEach((cb) => cb(p));

/* Last successfully loaded snapshot, for status HUDs (null before first load). */
export let storeSnapshot: StoreData | null = null;

let cache: Promise<StoreData> | null = null;

export function invalidateStore(): void {
  cache = null;
}

export function loadStore(): Promise<StoreData> {
  if (!cache) {
    cache = build().then(
      (data) => { storeSnapshot = data; return data; },
      (error) => { cache = null; throw error; }
    );
  }
  return cache;
}

async function pagedResources(types: V1ResourceType[]): Promise<ResourceResponse[]> {
  const items: ResourceResponse[] = [];
  let cursor: string | undefined;
  do {
    const page = await v1.resources({ types, cursor });
    items.push(...page.items);
    cursor = page.next_cursor ?? undefined;
  } while (cursor);
  return items;
}

async function mapLimit<T, R>(items: T[], limit: number, fn: (item: T) => Promise<R>): Promise<R[]> {
  const results: R[] = new Array(items.length);
  let next = 0;
  const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (next < items.length) {
      const index = next++;
      results[index] = await fn(items[index]);
    }
  });
  await Promise.all(workers);
  return results;
}

async function build(): Promise<StoreData> {
  emit({ phase: 'registry', done: 0, total: 1 });
  const [registry, ctPage] = await Promise.all([
    pagedResources(['project', 'topic']),
    (async () => {
      const items = [];
      let cursor: string | undefined;
      do {
        const page = await v1.connectionTypes({ cursor });
        items.push(...page.items);
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return items;
    })()
  ]);

  /* Both experiment scenarios live in one database, so scope everything to the
     active one: a bank user must never see cement topics, and paging the other
     scenario's entities would double an already large fan-out. */
  const scopeProjects = activeProjectIds();
  const scopeTopics = activeTopicIds();
  const projects = registry.filter(
    (r) => r.resource_type === 'project' && scopeProjects.has(r.resource_id)
  );
  const topics = registry.filter(
    (r) => r.resource_type === 'topic' && scopeTopics.has(r.resource_id)
  );
  const resources = new Map([...projects, ...topics].map((r) => [r.resource_id, r]));

  const connectionTypes = new Map<string, ConnectionTypeInfo>();
  for (const item of ctPage) {
    const spec = item.spec;
    if (spec.kind !== 'connection_type') continue;
    const resource = item.definition.resource;
    connectionTypes.set(resource.resource_id, {
      resource_id: resource.resource_id,
      name: resource.name,
      structure_key: spec.structure_key ?? '',
      directionality: spec.directionality ?? 'directed',
      allowed_source_types: spec.allowed_source_types,
      allowed_target_types: spec.allowed_target_types,
      system_managed: item.system_managed,
      selectable: item.selectable
    });
  }

  /* Per topic: template metadata + every entity (cursor-paged) with its
     owning topic and sparse property values. */
  emit({ phase: 'entities', done: 0, total: topics.length });
  const topicOf = new Map<string, string>();
  const entityProps = new Map<string, PropertyValueResponse[]>();
  const topicMeta = new Map<string, TopicMeta>();
  let topicsDone = 0;
  await mapLimit(topics, 4, async (topic) => {
    try {
      const detail = await v1.topic(topic.resource_id);
      const template = await v1.definition(
        detail.template_ref.resource_id, detail.template_ref.version
      );
      if (template.spec.kind === 'topic_template') {
        topicMeta.set(topic.resource_id, {
          templateRef: detail.template_ref,
          parentTopicId: detail.parent_topic_resource_id,
          templateName: template.definition.resource.name,
          templateDescription: template.definition.resource.description,
          properties: template.spec.properties
        });
      }
    } catch {
      /* template metadata is enrichment; the topic still lists and renders */
    }
    let cursor: string | undefined;
    do {
      const page = await v1.topicEntities(topic.resource_id, { cursor });
      for (const item of page.items) {
        topicOf.set(item.resource.resource_id, topic.resource_id);
        entityProps.set(item.resource.resource_id, item.property_values);
        if (!resources.has(item.resource.resource_id)) {
          resources.set(item.resource.resource_id, item.resource);
        }
      }
      cursor = page.next_cursor ?? undefined;
    } while (cursor);
    emit({ phase: 'entities', done: ++topicsDone, total: topics.length });
  });

  const entities = [...resources.values()]
    .filter((r) => r.resource_type === 'entity')
    .sort((a, b) => a.resource_id.localeCompare(b.resource_id));

  // The cursor is a unique structural key. Both endpoints must be present
  // in this scenario, even if someone linked two scenarios manually.
  emit({ phase: 'graphs', done: 0, total: 1 });
  const connections: ConnectionRecord[] = [];
  let cursor: string | undefined;
  do {
    const page = await v1.connections(cursor);
    for (const c of page.items) {
      if (!resources.has(c.source_resource_id) || !resources.has(c.target_resource_id)) continue;
      const typeId = c.connection_type_resource_id;
      connections.push({
        source: c.source_resource_id,
        typeId,
        typeName: connectionTypes.get(typeId)?.name ?? typeId,
        target: c.target_resource_id
      });
    }
    cursor = page.next_cursor ?? undefined;
  } while (cursor);

  const data: StoreData = {
    resources, projects, topics, entities, connectionTypes, topicMeta,
    topicOf, entityProps, connections, summaries: new Map(),
    degree: computeDegree(connections),
    pendingProjection: false, truncated: false
  };
  emit({ phase: 'done', done: 1, total: 1 });
  return data;
}

/* Preserve semantic summaries for resource panels and retrieval without
   issuing thousands of one-hop requests during each scene load. */
export async function loadSummaries(data: StoreData, ids: string[]): Promise<void> {
  const missing = ids.filter((id) => data.resources.has(id) && !data.summaries.has(id));
  await mapLimit(missing, 4, async (id) => {
    try {
      const graph = await v1.domainGraph(id, 1);
      data.pendingProjection ||= graph.pending_projection;
      for (const node of graph.nodes) {
        if (node.summary && data.resources.has(node.resource.resource_id)) {
          data.summaries.set(node.resource.resource_id, node.summary);
        }
      }
    } catch {
      // Cards are optional. A graph outage must not hide committed relationships.
    }
  });
}

function computeDegree(connections: ConnectionRecord[]): Map<string, number> {
  const degree = new Map<string, number>();
  for (const c of connections) {
    degree.set(c.source, (degree.get(c.source) ?? 0) + 1);
    degree.set(c.target, (degree.get(c.target) ?? 0) + 1);
  }
  return degree;
}

/* Update the visible snapshot immediately. The next build reads the
   committed state, including any subsequent edits from other clients. */
export function rememberConnectionWrite(
  record: { source: string; typeId: string; target: string },
  present: boolean
): void {
  if (storeSnapshot) applyConnectionLocally(storeSnapshot, record, present);
}

export function applyConnectionLocally(
  data: StoreData,
  record: { source: string; typeId: string; target: string },
  present: boolean
): void {
  if (!data.resources.has(record.source) || !data.resources.has(record.target)) return;
  const key = (c: ConnectionRecord) => `${c.source}|${c.typeId}|${c.target}`;
  const wanted = `${record.source}|${record.typeId}|${record.target}`;
  const index = data.connections.findIndex((c) => key(c) === wanted);
  if (present && index < 0) {
    data.connections.push({
      ...record,
      typeName: data.connectionTypes.get(record.typeId)?.name ?? record.typeId
    });
  } else if (!present && index >= 0) {
    data.connections.splice(index, 1);
  }
  const fresh = computeDegree(data.connections);
  data.degree.clear();
  fresh.forEach((value, id) => data.degree.set(id, value));
}

/* ------------------------- derived reads ------------------------- */

const isEntity = (data: StoreData, id: string) =>
  data.resources.get(id)?.resource_type === 'entity';

/* Membership = any current Connection between a Domain and the Project
   (integration_analysis.md §6.4 / concepts §5 minimalism). Business edges
   never touch a Project, so any entity↔project edge is membership. */
export function memberEntityIds(data: StoreData, projectId: string): Set<string> {
  const members = new Set<string>();
  for (const c of data.connections) {
    if (c.source === projectId && isEntity(data, c.target)) members.add(c.target);
    if (c.target === projectId && isEntity(data, c.source)) members.add(c.source);
  }
  return members;
}

export function entityEdges(data: StoreData): ConnectionRecord[] {
  return data.connections.filter((c) => isEntity(data, c.source) && isEntity(data, c.target));
}

export function projectTopicIds(data: StoreData, projectId: string): string[] {
  const members = memberEntityIds(data, projectId);
  const ids = new Set<string>();
  members.forEach((id) => {
    const topic = data.topicOf.get(id);
    if (topic) ids.add(topic);
  });
  return [...ids];
}

export function topicEntityIds(data: StoreData, topicId: string): string[] {
  return data.entities
    .filter((e) => data.topicOf.get(e.resource_id) === topicId)
    .map((e) => e.resource_id);
}
