/* Client-side workspace graph store.
   The real backend deliberately serves only bounded one-hop graph reads
   (GET /domains/{id}/graph). The 3D views need workspace-level graphs with
   membership marking, degree ("salience") ranking and topic aggregation —
   integration_analysis.md §6.1/§6.2 name these as future backend projection
   reads. Until those land, this store composes them client-side:

     1. page through the full Resource registry,
     2. page through every Topic's Entity list (owning topic + properties),
     3. fan out one-hop domain-graph reads over every entity/topic/project
        (bounded concurrency) and dedupe Connections by their 3-part key.

   O(resources) HTTP calls — fine at demo scale, the flagged trigger for the
   backend workspace-graph read at real scale. Everything derived here is
   projection-grade: rebuildable, never authoritative. */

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
    pagedResources(['project', 'topic', 'entity']),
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
  const resources = new Map(registry.map((r) => [r.resource_id, r]));
  const projects = registry.filter(
    (r) => r.resource_type === 'project' && scopeProjects.has(r.resource_id)
  );
  const topics = registry.filter(
    (r) => r.resource_type === 'topic' && scopeTopics.has(r.resource_id)
  );
  const allEntities = registry.filter((r) => r.resource_type === 'entity');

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

  const entities = allEntities.filter((r) => scopeTopics.has(topicOf.get(r.resource_id) ?? ''));

  /* One-hop domain graph around every Domain resource; dedupe by 3-part key.

     This is O(resources) HTTP calls — fine at demo scale, but the experiment datasets are
     10-100x larger, so the fan-out is bounded. Projects and topics are always covered; entities
     are covered up to ENTITY_GRAPH_LIMIT. Whatever is skipped is reported through `truncated`,
     which the UI already surfaces, rather than silently pretending the graph is complete.
     The real fix is the backend workspace-graph read (integration_analysis.md §6.1). */
  const ENTITY_GRAPH_LIMIT = 1500;
  const entityRoots = entities.slice(0, ENTITY_GRAPH_LIMIT);
  const roots = [...entityRoots, ...topics, ...projects];
  emit({ phase: 'graphs', done: 0, total: roots.length });
  const seen = new Set<string>();
  const connections: ConnectionRecord[] = [];
  const summaries = new Map<string, string>();
  let pendingProjection = false;
  let truncated = entities.length > ENTITY_GRAPH_LIMIT;
  let graphsDone = 0;

  await mapLimit(roots, 8, async (root) => {
    try {
      const graph = await v1.domainGraph(root.resource_id);
      pendingProjection = pendingProjection || graph.pending_projection;
      truncated = truncated || graph.truncated;
      for (const node of graph.nodes) {
        if (node.summary) summaries.set(node.resource.resource_id, node.summary);
        if (!resources.has(node.resource.resource_id)) {
          resources.set(node.resource.resource_id, node.resource);
        }
      }
      for (const c of graph.connections) {
        const key = `${c.source_resource_id}|${c.connection_type_resource_id}|${c.target_resource_id}`;
        if (seen.has(key)) continue;
        seen.add(key);
        connections.push({
          source: c.source_resource_id,
          typeId: c.connection_type_resource_id,
          typeName: connectionTypes.get(c.connection_type_resource_id)?.name
            ?? c.connection_type_resource_id,
          target: c.target_resource_id
        });
      }
    } catch {
      /* A single unreadable root must not sink the whole workspace load. */
    }
    emit({ phase: 'graphs', done: ++graphsDone, total: roots.length });
  });

  const data: StoreData = {
    resources, projects, topics, entities, connectionTypes, topicMeta,
    topicOf, entityProps, connections, summaries,
    degree: computeDegree(connections),
    pendingProjection, truncated
  };
  replayRecentWrites(data);
  emit({ phase: 'done', done: 1, total: 1 });
  return data;
}

function computeDegree(connections: ConnectionRecord[]): Map<string, number> {
  const degree = new Map<string, number>();
  for (const c of connections) {
    degree.set(c.source, (degree.get(c.source) ?? 0) + 1);
    degree.set(c.target, (degree.get(c.target) ?? 0) + 1);
  }
  return degree;
}

/* Connection commands report the committed PostgreSQL outcome, but the Neo4j
   relationship projection is asynchronous — a store rebuild right after a
   write may not see it yet. Remember recent writes and re-apply them on top of
   every build inside a short grace window, so optimistic UI never flickers. */
const PROJECTION_GRACE_MS = 30_000;
const recentWrites: { record: { source: string; typeId: string; target: string }; present: boolean; at: number }[] = [];

export function rememberConnectionWrite(
  record: { source: string; typeId: string; target: string },
  present: boolean
): void {
  recentWrites.push({ record, present, at: Date.now() });
  if (storeSnapshot) applyConnectionLocally(storeSnapshot, record, present);
}

function replayRecentWrites(data: StoreData): void {
  const now = Date.now();
  while (recentWrites.length && now - recentWrites[0].at > PROJECTION_GRACE_MS) {
    recentWrites.shift();
  }
  for (const write of recentWrites) {
    applyConnectionLocally(data, write.record, write.present);
  }
}

/* Optimistic local mutation after a successful Connection command, so the UI
   reflects the committed PostgreSQL outcome before the Neo4j projection (and a
   full store reload) catches up. */
export function applyConnectionLocally(
  data: StoreData,
  record: { source: string; typeId: string; target: string },
  present: boolean
): void {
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
