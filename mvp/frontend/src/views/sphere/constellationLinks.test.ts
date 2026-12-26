import { describe, expect, it } from 'vitest';
import type { EntitySummary, Graph } from '../../api/types';
import { constellationLinks } from './constellationLinks';

const entity = (resource_id: string, topic_id: string): EntitySummary => ({
  resource_id, topic_id, resource_type: 'entity', name: resource_id, description: '', salience: 1
});
const edge = (a: string, b: string) => ({ a, b, connection_type: 'monitors' });

describe('Sphere topic drill-in', () => {
  const kiln = entity('kiln', 'machinery');
  const mill = entity('mill', 'machinery');
  const sensor = entity('sensor', 'sensors');

  it('preserves internal links and includes direct peers in either direction only once', () => {
    const graph: Graph = {
      level: 'entity', nodes: [kiln, mill, sensor, entity('remote', 'other')],
      edges: [edge('kiln', 'mill'), edge('sensor', 'kiln'), edge('mill', 'sensor'),
        edge('sensor', 'remote'), edge('kiln', 'missing')]
    };
    const result = constellationLinks([kiln, mill], graph, null);
    expect(result.peers).toEqual([sensor]);
    expect(result.edges).toEqual(graph.edges.slice(0, 3));
    expect(constellationLinks([], graph, null)).toEqual({ peers: [], edges: [] });
  });

  it('bounds hubs while keeping other stars represented and prioritizing the selection', () => {
    const sensors = Array.from({ length: 1000 }, (_, i) => entity('s' + i, 'sensors'));
    const graph: Graph = {
      level: 'entity', nodes: [kiln, mill, sensor, ...sensors],
      edges: [...sensors.map((s) => edge(s.resource_id, 'kiln')), edge('sensor', 'mill')]
    };
    const sample = constellationLinks([kiln, mill], graph, null);
    expect(sample.peers).toHaveLength(24);
    expect(sample.peers).toContain(sensor);
    const selected = constellationLinks([kiln, mill], graph, 's999');
    expect(selected.peers[0]).toBe(sensors[999]);
    expect(selected.edges[0]).toEqual(edge('s999', 'kiln'));
    expect(constellationLinks([kiln, mill, sensor, ...sensors], graph, null).edges).toHaveLength(120);
  });
});
