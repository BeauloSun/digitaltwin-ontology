/* Digital-twin scene layout for Mock Cement Factory.
   Presentation data — lives in the frontend by design (the backend has no twin
   endpoint). Each item may bind to one resource_id; zones bind ground areas to
   Topics. Units are meters; +x = east, +z = south. */

import type { Graph } from '../../api/types';

export interface TwinItem {
  id: string;
  resource?: string;
  label?: string;
  kind: 'glb' | 'silo' | 'silobank' | 'chimney' | 'mast' | 'tower' | 'block' | 'cooler' | 'tree' | 'rock' | 'crusher' | 'kiln';
  model?: string;
  pos: [number, number, number];
  rotY?: number;
  size?: number;
  dims?: [number, number, number];
  color?: string;
}

export interface TwinZone {
  id: string;
  resource?: string;
  label: string;
  pos: [number, number];
  w: number;
  d: number;
  color: string;
}

export interface TwinRoad { x: number; z: number; w: number; d: number }

/* Keep both ends of the production line in view, including the warehouse dock. */
export const CAMERA_HOME = { position: [169, 238, 295] as const, target: [43, 0, -45] as const };

export const ZONES: TwinZone[] = [
  { id: 'zone-quarry', label: 'Quarry', pos: [-165, -95], w: 120, d: 95, color: '#b3a284' },
  { id: 'zone-production', resource: 'top-batches', label: 'Production line · batches', pos: [45, -60], w: 250, d: 80, color: '#8fa8b8' },
  { id: 'zone-parking', resource: 'top-vehicles', label: 'Parking · vehicles', pos: [35, 64], w: 44, d: 24, color: '#7d93a8' },
  { id: 'zone-campus', resource: 'top-employees', label: 'Campus · employees', pos: [-55, 64], w: 140, d: 30, color: '#9fae8e' }
];

export const ROADS: TwinRoad[] = [
  { x: 45, z: 32, w: 330, d: 9 },          // main east-west road
  { x: 62, z: 60, w: 8, d: 48 },           // spur to gate (south)
  { x: -150, z: -10, w: 8, d: 76 },        // quarry access (north from main road)
  { x: -150, z: -44, w: 8, d: 10 },
  { x: 216, z: 10, w: 8, d: 36 },          // warehouse dock spur
  { x: 120, z: 0, w: 8, d: 55 }            // silo/packing service road
];

export const ITEMS: TwinItem[] = [
  /* ── quarry (NW) ─────────────────────────────────────────────────── */
  { id: 'exc-01', resource: 'ent-exc-01', kind: 'glb', model: '/models/excavator.glb', pos: [-192, 0, -112], rotY: 0.7, size: 13 },
  { id: 'exc-02', resource: 'ent-exc-02', kind: 'glb', model: '/models/excavator.glb', pos: [-150, 0, -70], rotY: -1.9, size: 13 },
  { id: 'conv-q1', kind: 'glb', model: '/models/k-conveyor-long.glb', pos: [-158, 0, -94], rotY: 0.35, size: 30, label: 'Quarry conveyor' },
  { id: 'conv-q2', kind: 'glb', model: '/models/k-conveyor-long.glb', pos: [-128, 0, -84], rotY: 0.2, size: 30, label: 'Quarry conveyor' },
  { id: 'rock-1', kind: 'rock', pos: [-178, 0, -88], size: 10 },
  { id: 'rock-2', kind: 'rock', pos: [-163, 0, -118], size: 8 },
  { id: 'rock-3', kind: 'rock', pos: [-141, 0, -108], size: 6 },

  /* ── crushing & raw grinding ─────────────────────────────────────── */
  { id: 'crusher', resource: 'ent-crush-01', kind: 'crusher', pos: [-100, 0, -78], rotY: 0.2, size: 14 },
  { id: 'rawmill', resource: 'ent-rmill-01', kind: 'silo', pos: [-58, 0, -70], size: 11, dims: [9, 20, 9], color: '#8b95a3', label: 'Raw Mill' },
  { id: 'conv-1', kind: 'glb', model: '/models/k-conveyor-long.glb', pos: [-80, 0, -74], rotY: 0.15, size: 26 },
  { id: 'storehouse', kind: 'glb', model: '/models/k-storehouse.glb', pos: [-76, 0, -40], rotY: 0.1, size: 26, label: 'Raw material storage' },

  /* ── pyro line ───────────────────────────────────────────────────── */
  { id: 'preheater', resource: 'ent-preh-01', kind: 'tower', pos: [-28, 0, -76], size: 13 },
  { id: 'chimney-1', kind: 'chimney', pos: [-14, 0, -88], size: 26, label: 'Stack · line 1' },
  { id: 'chimney-2', kind: 'chimney', pos: [-14, 0, -44], size: 26, label: 'Stack · line 2' },
  { id: 'kiln-1', resource: 'ent-kiln-1', kind: 'kiln', pos: [14, 0, -78], rotY: 0, size: 40 },
  { id: 'kiln-2', resource: 'ent-kiln-2', kind: 'kiln', pos: [14, 0, -46], rotY: 0, size: 40 },
  { id: 'cooler', resource: 'ent-cool-01', kind: 'cooler', pos: [52, 0, -62], dims: [22, 6, 12] },

  /* ── grinding & storage ──────────────────────────────────────────── */
  { id: 'substation', kind: 'glb', model: '/models/k-substation.glb', pos: [70, 0, -36], rotY: Math.PI, size: 12, label: 'Substation' },
  { id: 'millhall', resource: 'ent-millhall', kind: 'glb', model: '/models/k-millhall.glb', pos: [96, 0, -68], rotY: Math.PI, size: 34 },
  { id: 'cmill-1', resource: 'ent-cmill-1', kind: 'glb', model: '/models/k-machine-window.glb', pos: [86, 0, -46], rotY: Math.PI, size: 11 },
  { id: 'cmill-2', resource: 'ent-cmill-2', kind: 'glb', model: '/models/k-machine.glb', pos: [106, 0, -46], rotY: Math.PI, size: 11 },
  { id: 'silo-a', resource: 'ent-silo-a', kind: 'silo', pos: [128, 0, -62], size: 8, dims: [7, 24, 7], color: '#d3d8de', label: 'Silo A' },
  { id: 'silo-b', resource: 'ent-silo-b', kind: 'silobank', pos: [146, 0, -62], rotY: 0.15, dims: [8, 26, 8] },
  { id: 'silo-c', resource: 'ent-silo-c', kind: 'silo', pos: [164, 0, -62], size: 8, dims: [7, 20, 7], color: '#d3d8de', label: 'Silo C' },

  /* ── packing & dispatch ──────────────────────────────────────────── */
  { id: 'packhouse', resource: 'ent-packhouse', kind: 'glb', model: '/models/k-packhouse.glb', pos: [186, 0, -52], rotY: Math.PI, size: 30 },
  { id: 'pack-1', resource: 'ent-pack-1', kind: 'glb', model: '/models/k-robot-arm.glb', pos: [178, 0, -32], rotY: Math.PI, size: 8 },
  { id: 'pack-2', resource: 'ent-pack-2', kind: 'glb', model: '/models/k-robot-arm.glb', pos: [194, 0, -32], rotY: Math.PI, size: 8 },
  { id: 'conv-2', kind: 'glb', model: '/models/k-conveyor-long.glb', pos: [186, 0, -24], rotY: Math.PI / 2, size: 16 },
  { id: 'warehouse', resource: 'ent-warehouse', kind: 'glb', model: '/models/k-warehouse.glb', pos: [222, 0, -10], rotY: Math.PI, size: 32 },
  { id: 'flt-01', resource: 'ent-flt-01', kind: 'glb', model: '/models/forklift.glb', pos: [212, 0, 8], rotY: 2.4, size: 4.5 },
  { id: 'flt-02', resource: 'ent-flt-02', kind: 'glb', model: '/models/forklift.glb', pos: [228, 0, 6], rotY: -0.8, size: 4.5 },
  { id: 'trk-102', resource: 'ent-trk-102', kind: 'glb', model: '/models/truck.glb', pos: [219, 0, 16], rotY: Math.PI / 2, size: 12 },
  { id: 'trk-104', resource: 'ent-trk-104', kind: 'glb', model: '/models/truck.glb', pos: [232, 0, 22], rotY: 1.2, size: 12 },
  { id: 'dock-crane', kind: 'glb', model: '/models/k-crane.glb', pos: [207, 0, 26], rotY: -0.5, size: 15, label: 'Dock crane' },
  { id: 'crate-1', kind: 'glb', model: '/models/k-box-large.glb', pos: [201, 0, 14], rotY: 0.3, size: 3.4 },
  { id: 'crate-2', kind: 'glb', model: '/models/k-box-long.glb', pos: [199, 0, 18], rotY: -0.6, size: 4 },
  { id: 'crate-3', kind: 'glb', model: '/models/k-box-wide.glb', pos: [203, 0, 17.5], rotY: 1.1, size: 3 },
  { id: 'crate-4', kind: 'glb', model: '/models/k-box-large.glb', pos: [172, 0, -16], rotY: 0.9, size: 3.2 },
  { id: 'crate-5', kind: 'glb', model: '/models/k-box-long.glb', pos: [176, 0, -14], rotY: 0.2, size: 3.8 },

  /* ── trucks en route ─────────────────────────────────────────────── */
  { id: 'trk-101', resource: 'ent-trk-101', kind: 'glb', model: '/models/truck.glb', pos: [120, 0, 30], rotY: -Math.PI / 2, size: 12 },
  { id: 'trk-103', resource: 'ent-trk-103', kind: 'glb', model: '/models/truck.glb', pos: [-60, 0, 34], rotY: Math.PI / 2, size: 12 },
  { id: 'trk-106', resource: 'ent-trk-106', kind: 'glb', model: '/models/truck.glb', pos: [58, 0, 52], rotY: 0.1, size: 12 },

  /* ── campus (south) ──────────────────────────────────────────────── */
  { id: 'office', resource: 'ent-office', kind: 'glb', model: '/models/k-block-office.glb', pos: [0, 0, 66], rotY: 0, size: 26 },
  { id: 'canteen', resource: 'ent-canteen', kind: 'glb', model: '/models/k-house-chimney.glb', pos: [-44, 0, 68], rotY: 0, size: 17 },
  { id: 'lab', resource: 'ent-lab', kind: 'glb', model: '/models/k-lab.glb', pos: [-82, 0, 62], rotY: 0, size: 15 },
  { id: 'workshop', resource: 'ent-workshop', kind: 'glb', model: '/models/k-workshop.glb', pos: [-120, 0, 66], rotY: 0, size: 24 },
  { id: 'trk-105', resource: 'ent-trk-105', kind: 'glb', model: '/models/truck.glb', pos: [-112, 0, 46], rotY: 2.6, size: 12 },
  { id: 'gate', resource: 'ent-gate', kind: 'glb', model: '/models/k-shed.glb', pos: [70, 0, 84], rotY: -Math.PI / 2, size: 12 },
  { id: 'car-cop', kind: 'glb', model: '/models/car-cop.glb', pos: [77, 0, 76], rotY: -1.2, size: 4.8, label: 'Security patrol' },
  { id: 'watertank', kind: 'glb', model: '/models/k-tank.glb', pos: [-20, 0, 46], size: 8, label: 'Water tank' },
  { id: 'fueltank', kind: 'glb', model: '/models/k-tank.glb', pos: [-130, 0, 50], size: 7, label: 'Fuel storage' },

  /* ── parking cars (decorative except the crew van) ───────────────── */
  { id: 'car-1', kind: 'glb', model: '/models/car-1.glb', pos: [22, 0, 60], rotY: 0, size: 4.6 },
  { id: 'car-2', kind: 'glb', model: '/models/car-2.glb', pos: [29, 0, 60], rotY: 0, size: 4.6 },
  { id: 'car-3', kind: 'glb', model: '/models/car-taxi.glb', pos: [36, 0, 60], rotY: 0, size: 4.6 },
  { id: 'car-4', kind: 'glb', model: '/models/car-2.glb', pos: [43, 0, 60], rotY: 0, size: 4.6 },
  { id: 'van-01', resource: 'ent-van-01', kind: 'glb', model: '/models/car-suv.glb', pos: [50, 0, 68], rotY: Math.PI, size: 5.2 },
  { id: 'car-5', kind: 'glb', model: '/models/car-1.glb', pos: [26, 0, 68], rotY: Math.PI, size: 4.6 },
  { id: 'car-6', kind: 'glb', model: '/models/car-suv.glb', pos: [33, 0, 68], rotY: Math.PI, size: 5 },
  { id: 'car-7', kind: 'glb', model: '/models/car-sport1.glb', pos: [15, 0, 60], rotY: 0, size: 4.4 },
  { id: 'car-8', kind: 'glb', model: '/models/car-sport2.glb', pos: [12, 0, 68], rotY: Math.PI, size: 4.4 },

  /* ── IoT sensor masts ────────────────────────────────────────────── */
  { id: 'sm-01', resource: 'ent-sm-01', kind: 'mast', pos: [30, 0, -82], size: 7 },
  { id: 'sm-02', resource: 'ent-sm-02', kind: 'mast', pos: [30, 0, -40], size: 7 },
  { id: 'sm-03', resource: 'ent-sm-03', kind: 'mast', pos: [80, 0, -40], size: 6 },
  { id: 'sm-04', resource: 'ent-sm-04', kind: 'mast', pos: [112, 0, -40], size: 6 },
  { id: 'sm-05', resource: 'ent-sm-05', kind: 'mast', pos: [-8, 0, -92], size: 8 },
  { id: 'sm-06', resource: 'ent-sm-06', kind: 'mast', pos: [-8, 0, -38], size: 8 },
  { id: 'sm-07', resource: 'ent-sm-07', kind: 'mast', pos: [126, 0, -50], size: 5 },
  { id: 'sm-08', resource: 'ent-sm-08', kind: 'mast', pos: [146, 0, -46], size: 5 },
  { id: 'sm-09', resource: 'ent-sm-09', kind: 'mast', pos: [166, 0, -50], size: 5 },
  { id: 'sm-10', resource: 'ent-sm-10', kind: 'mast', pos: [126, 0, 26], size: 3.5 },
  { id: 'sm-11', resource: 'ent-sm-11', kind: 'mast', pos: [78, 0, -56], size: 6 },
  { id: 'sm-12', resource: 'ent-sm-12', kind: 'mast', pos: [-34, 0, -64], size: 6 },

  /* ── greenery ────────────────────────────────────────────────────── */
  ...([[-20, 84], [-8, 86], [8, 88], [-60, 84], [-70, 80], [-96, 82], [16, 50], [-6, 50], [-30, 50], [82, 46], [96, 44], [110, 46], [140, 44], [-134, 46], [-88, 44], [24, 90], [46, 88], [170, 40], [200, 42], [230, 40]] as [number, number][])
    .map(([x, z], i) => ({ id: `tree-${i}`, kind: 'tree' as const, pos: [x, 0, z] as [number, number, number], size: 5 + (i % 3) }))
];

export const ZONE_BY_RESOURCE = new Map(ZONES.filter((z) => z.resource).map((z) => [z.resource!, z]));

/* Generated sensors monitor different machines than the original --seed demo.
   These are positions for masts, not an assertion about which sensors go there.
   Use the full graph for placement so changing projects never moves a mast. */
const SENSOR_SLOTS: [string, number, number][] = [
  ['ent-crush-01', -107, -67], ['ent-crush-01', -95, -67],
  ['ent-rmill-01', -53, -60], ['ent-preh-01', -34, -64], ['ent-preh-01', -22, -64],
  ['ent-cool-01', 52, -51],
  ['ent-cmill-1', 80, -38], ['ent-cmill-1', 90, -38],
  ['ent-cmill-2', 102, -38], ['ent-cmill-2', 112, -38],
  ['ent-pack-1', 170, -29], ['ent-pack-2', 201, -29]
];

export function bindPlant(graph: Graph | null) {
  const names = new Map(graph?.nodes.map((node) => [node.resource_id, node.name]));
  let items = ITEMS;
  if (graph?.nodes.some((node) => node.resource_id.startsWith('ent-sen-'))) {
    const monitors = graph.edges
      .filter(({ a, b, connection_type }) => connection_type === 'monitors' && names.has(a) && names.has(b))
      .sort((a, b) => a.a.localeCompare(b.a));
    const placed = new Set<string>();
    const masts: TwinItem[] = [];
    for (const [machine, x, z] of SENSOR_SLOTS) {
      const sensor = monitors.find((edge) => edge.b === machine && !placed.has(edge.a))?.a;
      if (!sensor) continue;
      placed.add(sensor);
      masts.push({ id: sensor, resource: sensor, kind: 'mast', pos: [x, 0, z], size: 7 });
    }
    items = [...ITEMS.filter((item) => item.kind !== 'mast'), ...masts];
  }
  const byResource = new Map<string, TwinItem>();
  for (const item of items) {
    if (item.resource && names.has(item.resource)) byResource.set(item.resource, item);
  }
  return { items, byResource, names };
}

/* A project graph includes its one-hop neighbours. Two neighbours can be linked
   elsewhere in the organization without that connection belonging to the project. */
export function twinOverlay(graph: Graph, byResource: Map<string, TwinItem>, scoped: boolean) {
  const objects = new Map<string, boolean>();
  for (const node of graph.nodes) {
    if (byResource.has(node.resource_id)) {
      objects.set(node.resource_id, !scoped || !!node.member);
    }
  }
  const edges = graph.edges.filter(({ a, b }) =>
    objects.has(a) && objects.has(b) && (objects.get(a) || objects.get(b))
  );
  return { objects, edges };
}
