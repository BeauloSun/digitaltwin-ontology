import type { EntitySummary, Graph, GraphEdge, GraphNode } from '../../api/types';

/* The selected topic defines the primary stars. Many real edges cross that
   topic boundary, so include a small, separate inner shell of direct peers.
   Bound both draw calls and clutter even for a hub with thousands of links. */
const MAX_PEERS = 24;
const MAX_LINKS = 120;

export function constellationLinks(
  items: EntitySummary[], graph: Graph | null, selectedId: string | null
): { peers: GraphNode[]; edges: GraphEdge[] } {
  if (!graph || !items.length) return { peers: [], edges: [] };
  const shown = new Set(items.map((item) => item.resource_id));
  const nodes = new Map(graph.nodes.map((node) => [node.resource_id, node]));
  const peers = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const focused: GraphEdge[] = [];
  const internal: GraphEdge[] = [];
  const firstNeighbor = new Map<string, GraphEdge>();
  const external: GraphEdge[] = [];
  for (const edge of graph.edges) {
    const a = shown.has(edge.a);
    const b = shown.has(edge.b);
    if (!a && !b) continue;
    if (edge.a === selectedId || edge.b === selectedId) focused.push(edge);
    else if (a && b) internal.push(edge);
    else {
      // Spread a finite neighbor budget over the visible stars before
      // adding more links to an already represented hub.
      const id = a ? edge.a : edge.b;
      if (firstNeighbor.has(id)) external.push(edge);
      else firstNeighbor.set(id, edge);
    }
  }
  for (const edge of [...focused, ...internal, ...firstNeighbor.values(), ...external]) {
    if (edges.length === MAX_LINKS) break;
    const other = shown.has(edge.a) ? edge.b : edge.a;
    if (!shown.has(other) && !peers.has(other)) {
      const node = nodes.get(other);
      if (!node || peers.size === MAX_PEERS) continue;
      peers.set(other, node);
    }
    edges.push(edge);
  }
  return { peers: [...peers.values()], edges };
}
