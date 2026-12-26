import { describe, expect, it } from 'vitest';
import type { Graph, GraphEdge } from '../../api/types';
import { bindPlant, twinOverlay } from './sceneConfig';

function graph(ids: string[], edges: GraphEdge[]): Graph {
  return {
    level: 'entity',
    nodes: ids.map((id) => ({
      resource_id: id, resource_type: 'entity', name: id, member: id === 'ent-kiln-1'
    })),
    edges
  };
}

describe('Digital Twin', () => {
  const feed = { a: 'ent-kiln-1', b: 'ent-cool-01', connection_type: 'feeds' };
  const monitor = { a: 'ent-sen-027', b: 'ent-cool-01', connection_type: 'monitors' };
  const data = graph(['ent-kiln-1', 'ent-cool-01', 'ent-sen-027', 'ent-mch-001'], [
    feed, monitor, { a: 'ent-mch-001', b: 'ent-kiln-1', connection_type: 'feeds' }
  ]);

  it('shows the plant network by default and binds generated masts to monitored equipment', () => {
    const { byResource } = bindPlant(data);
    expect(byResource.get('ent-sen-027')?.kind).toBe('mast');
    expect(byResource.get('ent-sen-027')?.pos[0]).toBe(byResource.get('ent-cool-01')?.pos[0]);
    const overlay = twinOverlay(data, byResource, false);
    expect(overlay.edges).toEqual([feed, monitor]);
    expect(overlay.objects.size).toBe(3);
  });

  it('shows links touching a project member but excludes links between two neighbours', () => {
    const { byResource } = bindPlant(data);
    const overlay = twinOverlay(data, byResource, true);
    expect(overlay.edges).toEqual([feed]);
    expect(overlay.objects.get('ent-kiln-1')).toBe(true);
    expect(overlay.objects.get('ent-cool-01')).toBe(false);
  });

  it('retains the original demo mast layout and never invents missing links', () => {
    const original = graph(['ent-sm-01', 'ent-kiln-1'], []);
    const { byResource } = bindPlant(original);
    expect(byResource.get('ent-sm-01')?.kind).toBe('mast');
    expect(twinOverlay(original, byResource, false).edges).toEqual([]);
  });
});
