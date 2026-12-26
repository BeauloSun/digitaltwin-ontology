/* Pure-logic tests for the client-side workspace composition: membership,
   degree, graph levels/expand, local entity listing, and optimistic writes.
   These cover the logic that replaced the mock server's graph endpoints. */

import { describe, expect, it, vi } from 'vitest';
import { graphOf, projectSummaryOf, topicEntitiesLocal } from '../adapters';
import { v1 } from '../v1/client';
import {
  applyConnectionLocally, entityEdges, invalidateStore, loadStore, memberEntityIds,
  projectTopicIds, StoreData
} from '../v1/graphStore';
import type { ResourceResponse } from '../v1/types';

const R = (id: string, type: ResourceResponse['resource_type'], name = id, description = ''): ResourceResponse =>
  ({ resource_id: id, resource_type: type, name, description, status: 'active', source_version: 1 });

it('loads the last project membership across pages and excludes other scenarios', async () => {
  const key = (source: string, target: string) => ({
    source_resource_id: source, connection_type_resource_id: 'ct-member', target_resource_id: target
  });
  const entity = (id: string) => ({ resource: R(id, 'entity'), property_values: [] });
  vi.spyOn(v1, 'resources').mockResolvedValue({
    items: [R('proj-ops', 'project'), R('top-machinery', 'topic'),
      R('proj-retail', 'project'), R('top-account', 'topic')],
    next_cursor: null
  });
  vi.spyOn(v1, 'connectionTypes').mockResolvedValue({ items: [], next_cursor: null });
  vi.spyOn(v1, 'topic').mockRejectedValue(new Error('Template unavailable'));
  const entities = vi.spyOn(v1, 'topicEntities')
    .mockResolvedValueOnce({ items: [entity('mill')], next_cursor: 'next-machine' })
    .mockResolvedValueOnce({ items: [entity('kiln')], next_cursor: null });
  const connections = vi.spyOn(v1, 'connections')
    .mockResolvedValueOnce({
      items: [key('account', 'proj-retail'), key('kiln', 'proj-retail'), key('account', 'proj-ops')],
      next_cursor: 'next-link'
    })
    .mockResolvedValueOnce({ items: [key('kiln', 'proj-ops')], next_cursor: null });
  const graph = vi.spyOn(v1, 'domainGraph').mockRejectedValue(new Error('Projection unavailable'));
  invalidateStore();
  try {
    const data = await loadStore();
    expect(entities).toHaveBeenCalledTimes(2);
    expect(entities).toHaveBeenLastCalledWith('top-machinery', { cursor: 'next-machine' });
    expect(connections).toHaveBeenLastCalledWith('next-link');
    expect(graph).not.toHaveBeenCalled();
    expect(data.connections).toHaveLength(1);
    expect(data.degree.get('kiln')).toBe(1);
    expect(projectTopicIds(data, 'proj-ops')).toEqual(['top-machinery']);
    expect(data.resources.has('proj-retail')).toBe(false);
  } finally {
    vi.restoreAllMocks();
    invalidateStore();
  }
});

function fixture(): StoreData {
  const resources = [
    R('proj-a', 'project', 'Project A'),
    R('proj-b', 'project', 'Project B'),
    R('top-1', 'topic', 'Machines'),
    R('top-2', 'topic', 'Sensors'),
    R('e1', 'entity', 'Kiln', 'primary kiln'),
    R('e2', 'entity', 'Mill', 'ball mill'),
    R('e3', 'entity', 'Probe', 'temperature probe'),
    R('e4', 'entity', 'Fan', 'exhaust fan')
  ];
  const data: StoreData = {
    resources: new Map(resources.map((r) => [r.resource_id, r])),
    projects: resources.filter((r) => r.resource_type === 'project'),
    topics: resources.filter((r) => r.resource_type === 'topic'),
    entities: resources.filter((r) => r.resource_type === 'entity'),
    connectionTypes: new Map([
      ['ct-feeds', {
        resource_id: 'ct-feeds', name: 'feeds', structure_key: 'directed_entity_to_entity',
        directionality: 'directed', allowed_source_types: ['entity'], allowed_target_types: ['entity'],
        system_managed: false, selectable: true
      }],
      ['ct-member-of', {
        resource_id: 'ct-member-of', name: 'member of', structure_key: 'directed_entity_to_project',
        directionality: 'directed', allowed_source_types: ['entity'], allowed_target_types: ['project'],
        system_managed: false, selectable: true
      }]
    ]),
    topicMeta: new Map(),
    topicOf: new Map([['e1', 'top-1'], ['e2', 'top-1'], ['e3', 'top-2'], ['e4', 'top-2']]),
    entityProps: new Map([
      ['e1', [{ key: 'status', value: 'running' }]],
      ['e3', [{ key: 'unit', value: 'celsius' }]]
    ]),
    connections: [
      { source: 'e1', typeId: 'ct-feeds', typeName: 'feeds', target: 'e2' },
      { source: 'e3', typeId: 'ct-feeds', typeName: 'feeds', target: 'e1' },
      { source: 'e1', typeId: 'ct-member-of', typeName: 'member of', target: 'proj-a' },
      { source: 'e2', typeId: 'ct-member-of', typeName: 'member of', target: 'proj-a' },
      /* reversed membership direction must still count */
      { source: 'proj-b', typeId: 'ct-member-of', typeName: 'member of', target: 'e3' }
    ],
    summaries: new Map(),
    degree: new Map(),
    pendingProjection: false,
    truncated: false
  };
  for (const c of data.connections) {
    data.degree.set(c.source, (data.degree.get(c.source) ?? 0) + 1);
    data.degree.set(c.target, (data.degree.get(c.target) ?? 0) + 1);
  }
  return data;
}

describe('membership', () => {
  it('collects member entities in both edge directions, entities only', () => {
    const data = fixture();
    expect([...memberEntityIds(data, 'proj-a')].sort()).toEqual(['e1', 'e2']);
    expect([...memberEntityIds(data, 'proj-b')]).toEqual(['e3']);
  });

  it('derives project topics from member entities', () => {
    const data = fixture();
    expect(projectTopicIds(data, 'proj-a')).toEqual(['top-1']);
    expect(projectTopicIds(data, 'proj-b')).toEqual(['top-2']);
  });

  it('feeds project summaries', () => {
    const data = fixture();
    const summary = projectSummaryOf(data, data.resources.get('proj-a')!);
    expect(summary.member_count).toBe(2);
    expect(summary.topic_ids).toEqual(['top-1']);
  });
});

describe('graph composition', () => {
  it('entity level excludes membership edges and marks members', () => {
    const data = fixture();
    const graph = graphOf(data, { project: 'proj-a', level: 'entity' });
    expect(graph.nodes.map((n) => n.resource_id).sort()).toEqual(['e1', 'e2']);
    expect(graph.nodes.every((n) => n.member)).toBe(true);
    /* e3→e1 crosses the scope boundary, so only e1→e2 remains */
    expect(graph.edges).toEqual([{ a: 'e1', b: 'e2', connection_type: 'feeds' }]);
  });

  it('expand adds one-hop context marked member:false', () => {
    const data = fixture();
    const graph = graphOf(data, { project: 'proj-a', level: 'entity', expand: true });
    const e3 = graph.nodes.find((n) => n.resource_id === 'e3');
    expect(e3?.member).toBe(false);
    expect(graph.edges).toHaveLength(2);
  });

  it('topic level aggregates cross-topic pairs with counts', () => {
    const data = fixture();
    const graph = graphOf(data, { level: 'topic' });
    expect(graph.nodes.map((n) => n.resource_id).sort()).toEqual(['top-1', 'top-2']);
    expect(graph.edges).toEqual([{ a: 'top-2', b: 'top-1', connection_type: 'feeds', count: 1 }]);
  });

  it('entityEdges never contains project endpoints', () => {
    const data = fixture();
    expect(entityEdges(data).every((c) =>
      data.resources.get(c.source)?.resource_type === 'entity' &&
      data.resources.get(c.target)?.resource_type === 'entity'
    )).toBe(true);
  });
});

describe('local topic entity listing', () => {
  it('searches names, descriptions and property values', () => {
    const data = fixture();
    expect(topicEntitiesLocal(data, 'top-1', { search: 'running' }).items.map((e) => e.resource_id)).toEqual(['e1']);
    expect(topicEntitiesLocal(data, 'top-2', { search: 'celsius' }).items.map((e) => e.resource_id)).toEqual(['e3']);
    expect(topicEntitiesLocal(data, 'top-1', { search: 'ball' }).items.map((e) => e.resource_id)).toEqual(['e2']);
  });

  it('sorts by degree ("salience") and paginates with a stable total', () => {
    const data = fixture();
    const page = topicEntitiesLocal(data, 'top-1', { limit: 1, offset: 0 });
    expect(page.total).toBe(2);
    expect(page.items[0].resource_id).toBe('e1'); // degree 3 beats degree 2
    expect(topicEntitiesLocal(data, 'top-1', { limit: 1, offset: 1 }).items[0].resource_id).toBe('e2');
  });
});

describe('optimistic connection writes', () => {
  it('adds and removes locally with degree recomputed', () => {
    const data = fixture();
    applyConnectionLocally(data, { source: 'e4', typeId: 'ct-feeds', target: 'e1' }, true);
    expect(data.degree.get('e4')).toBe(1);
    expect(entityEdges(data)).toHaveLength(3);
    applyConnectionLocally(data, { source: 'e4', typeId: 'ct-feeds', target: 'e1' }, false);
    expect(data.degree.get('e4') ?? 0).toBe(0);
    expect(entityEdges(data)).toHaveLength(2);
  });

  it('is idempotent for repeated applies', () => {
    const data = fixture();
    const record = { source: 'e1', typeId: 'ct-feeds', target: 'e2' };
    applyConnectionLocally(data, record, true);
    expect(entityEdges(data)).toHaveLength(2);
  });
});
