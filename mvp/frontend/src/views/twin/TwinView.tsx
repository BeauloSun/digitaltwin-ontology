import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { CameraControls, Html, QuadraticBezierLine, Sky, Text, useProgress } from '@react-three/drei';
import { api } from '../../api/client';
import type { GraphEdge } from '../../api/types';
import { useAsync } from '../../hooks';
import { useManju } from '../../state/store';
import { CAMERA_HOME, ROADS, ZONES, ZONE_BY_RESOURCE, bindPlant, twinOverlay, type TwinItem } from './sceneConfig';
import { Chimney, Cooler, Crusher, EveningLights, GlbObject, Kiln, Mast, Rock, Silo, SiloBank, Tower, Tree } from './objects';
import { ManualResizeObserver } from '../../three/manualResize';
import { ReadyBeacon } from '../../three/ReadyBeacon';
import '../../three/devAdvance';
import { activeDataset } from '../../config';

const NOOP_RAYCAST = () => null;
const EDGE_COLORS: Record<string, [string, string]> = {
  monitors: ['#6d28d9', '#c4a0ff'], feeds: ['#036985', '#39ecf7'],
  supplies: ['#b45309', '#ffba59'], operates: ['#b91c1c', '#ff8989'],
  located_in: ['#475569', '#cad6e6'], produced_by: ['#15803d', '#63eda2'],
  Dispatches: ['#b45309', '#ffba59'], 'Passes through': ['#15803d', '#63eda2'],
  'Serviced at': ['#b91c1c', '#ff8989'], 'Tests output of': ['#be185d', '#ff91cb'],
  Coordinates: ['#1d4ed8', '#83baff'], Serves: ['#854d0e', '#eee16a']
};
const edgeColor = (type: string, dark: boolean) =>
  EDGE_COLORS[type]?.[dark ? 1 : 0] ?? (dark ? '#fafafa' : '#334155');
const MAX_EDGES = 60;

/* ── one scene item: geometry + hover/click + selection ring ──────────── */
function Item({ item, name, hovered, selected, onHover, onSelect }: {
  item: TwinItem; name?: string; hovered: boolean; selected: boolean;
  onHover: (id: string | null) => void; onSelect: (item: TwinItem) => void;
}) {
  const interactive = !!item.resource && !!name;
  const body = (() => {
    switch (item.kind) {
      case 'glb': return <GlbObject item={item} />;
      case 'kiln': return <Kiln item={item} />;
      case 'silo': return <Silo item={item} />;
      case 'silobank': return <SiloBank item={item} />;
      case 'chimney': return <Chimney item={item} />;
      case 'tower': return <Tower item={item} />;
      case 'cooler': return <Cooler item={item} />;
      case 'crusher': return <Crusher item={item} />;
      case 'mast': return <Mast item={item} />;
      case 'tree': return <Tree item={item} />;
      case 'rock': return <Rock item={item} />;
      default: return null;
    }
  })();
  const ringR = Math.max(4, (item.size || 10) * 0.62);
  return (
    <group
      name={item.resource}
      position={item.pos}
      rotation={[0, item.rotY || 0, 0]}
      onClick={interactive ? (e) => { e.stopPropagation(); onSelect(item); } : undefined}
      onPointerOver={interactive ? (e) => { e.stopPropagation(); onHover(item.id); document.body.style.cursor = 'pointer'; } : undefined}
      onPointerOut={interactive ? () => { onHover(null); document.body.style.cursor = 'default'; } : undefined}
    >
      {body}
      {(hovered || selected) && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.12, 0]} raycast={NOOP_RAYCAST}>
          <ringGeometry args={[ringR, ringR + 0.7, 48]} />
          <meshBasicMaterial color={selected ? '#0891b2' : '#38bdf8'} transparent opacity={selected ? 0.95 : 0.6} />
        </mesh>
      )}
      {(hovered || selected) && (
        <Html position={[0, Math.max(10, (item.size || 10) * 0.9) + 3, 0]} center zIndexRange={[30, 10]}>
          <div style={{
            background: 'rgba(22,35,46,0.88)', color: '#fff', padding: '4px 10px', borderRadius: 7,
            font: '600 12px Segoe UI, sans-serif', whiteSpace: 'nowrap', pointerEvents: 'none',
            boxShadow: '0 2px 10px rgba(0,0,0,0.25)'
          }}>
            {name ?? item.label ?? item.id}
          </div>
        </Html>
      )}
    </group>
  );
}

/* ── project overlay: rings under members + animated connection pulses ── */
function MemberRing({ pos, r, color, secondary }: { pos: [number, number, number]; r: number; color: string; secondary: boolean }) {
  const ref = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => {
    if (!ref.current) return;
    const s = 1 + Math.sin(clock.elapsedTime * 2.2 + pos[0]) * 0.06;
    ref.current.scale.setScalar(s);
  });
  return (
    <mesh ref={ref} rotation={[-Math.PI / 2, 0, 0]} position={[pos[0], 0.09, pos[2]]} raycast={NOOP_RAYCAST}>
      <ringGeometry args={[r, r + (secondary ? 0.45 : 1.0), 48]} />
      <meshBasicMaterial color={color} transparent opacity={secondary ? 0.3 : 0.8} />
    </mesh>
  );
}

function PulseEdge({ a, b, color, primary }: {
  a: THREE.Vector3; b: THREE.Vector3; color: string; primary: boolean;
}) {
  const dot = useRef<THREE.Mesh>(null);
  const curve = useMemo(() => {
    const mid = a.clone().lerp(b, 0.5);
    mid.y = Math.max(a.y, b.y) + THREE.MathUtils.clamp(a.distanceTo(b) * 0.52, 10, 45);
    return new THREE.QuadraticBezierCurve3(a, mid, b);
  }, [a, b]);
  const phase = useMemo(() => Math.random(), []);
  useFrame(({ clock }) => {
    if (!dot.current) return;
    curve.getPoint((clock.elapsedTime * 0.3 + phase) % 1, dot.current.position);
  });
  return (
    <group raycast={NOOP_RAYCAST}>
      <QuadraticBezierLine start={a} mid={curve.v1} end={b} color={color} lineWidth={primary ? 2.5 : 1.6}
        transparent opacity={primary ? 0.95 : 0.72} depthWrite={false} toneMapped={false} raycast={NOOP_RAYCAST} />
      <mesh ref={dot} raycast={NOOP_RAYCAST}>
        <sphereGeometry args={[0.85, 10, 10]} />
        <meshBasicMaterial color={color} toneMapped={false} />
      </mesh>
    </group>
  );
}

/* Measure once after the models have loaded. A fixed height puts the pulses
   inside taller assets like the preheater, mill hall and silos. */
function AssetLinks({ models, items, edges, dark }: {
  models: React.RefObject<THREE.Group>; items: TwinItem[]; edges: GraphEdge[]; dark: boolean;
}) {
  const [anchors, setAnchors] = useState(new Map<string, THREE.Vector3>());
  useLayoutEffect(() => {
    const points = new Map<string, THREE.Vector3>();
    const box = new THREE.Box3();
    for (const model of models.current?.children ?? []) {
      if (!model.name) continue;
      const point = model.position.clone();
      point.y = box.setFromObject(model).max.y + 0.6;
      points.set(model.name, point);
    }
    setAnchors(points);
  }, [models, items]);
  return edges.map(({ a, b, connection_type: type }) => {
    const start = anchors.get(a);
    const end = anchors.get(b);
    return start && end
      ? <PulseEdge key={`${a}|${type}|${b}`} a={start} b={end} color={edgeColor(type, dark)} primary={type === 'feeds'} />
      : null;
  });
}

/* ── ground, roads, zones ──────────────────────────────────────────────── */
function Ground({ dark, onDeselect, onZone }: { dark: boolean; onDeselect: () => void; onZone: (resource: string) => void }) {
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow onDoubleClick={onDeselect}>
        <planeGeometry args={[620, 460]} />
        <meshStandardMaterial color={dark ? '#46525d' : '#ccd1c5'} roughness={1} />
      </mesh>
      {/* quarry pit */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[-165, 0.02, -95]} receiveShadow raycast={NOOP_RAYCAST}>
        <planeGeometry args={[130, 105]} />
        <meshStandardMaterial color={dark ? '#4a4638' : '#c0b195'} roughness={1} />
      </mesh>
      {ROADS.map((r, i) => (
        <mesh key={i} rotation={[-Math.PI / 2, 0, 0]} position={[r.x, 0.04, r.z]} receiveShadow raycast={NOOP_RAYCAST}>
          <planeGeometry args={[r.w, r.d]} />
          <meshStandardMaterial color={dark ? '#2c343b' : '#9aa1a7'} roughness={0.95} />
        </mesh>
      ))}
      {ZONES.map((z) => (
        <group key={z.id}>
          <mesh
            rotation={[-Math.PI / 2, 0, 0]} position={[z.pos[0], 0.06, z.pos[1]]}
            onClick={z.resource ? (e) => { e.stopPropagation(); onZone(z.resource!); } : undefined}
            onPointerOver={z.resource ? () => { document.body.style.cursor = 'pointer'; } : undefined}
            onPointerOut={z.resource ? () => { document.body.style.cursor = 'default'; } : undefined}
          >
            <planeGeometry args={[z.w, z.d]} />
            <meshBasicMaterial color={z.color} transparent opacity={0.14} />
          </mesh>
          <Text
            position={[z.pos[0] - z.w / 2 + 2, 0.15, z.pos[1] - z.d / 2 + 4]}
            rotation={[-Math.PI / 2, 0, 0]} fontSize={3.4} anchorX="left" anchorY="top"
            color={dark ? '#9fb2c2' : '#5a6a76'} fillOpacity={0.85} raycast={NOOP_RAYCAST}
          >
            {z.label.toUpperCase()}
          </Text>
        </group>
      ))}
    </group>
  );
}

/* ── camera: home + fly-to-selection ───────────────────────────────────── */
function CameraRig({ controls, byResource }: {
  controls: React.RefObject<CameraControls>; byResource: Map<string, TwinItem>;
}) {
  const selectedId = useManju((s) => s.selectedId);
  useLayoutEffect(() => {
    controls.current?.setLookAt(...CAMERA_HOME.position, ...CAMERA_HOME.target, false);
  }, [controls]);
  useEffect(() => {
    if (!selectedId || !controls.current) return;
    const item = byResource.get(selectedId);
    const zone = ZONE_BY_RESOURCE.get(selectedId);
    if (item) {
      const [x, , z] = item.pos;
      const s = Math.max(item.size || 0, item.dims?.[1] || 0, item.dims?.[0] || 0) || 10;
      const h = Math.max(8, s * 0.7);
      const d = Math.max(30, s * 2.6);
      controls.current.setLookAt(x + d * 0.72, h + d * 0.55, z + d * 0.72, x, h * 0.5, z, true);
    } else if (zone) {
      const [x, z] = zone.pos;
      const d = Math.max(zone.w, zone.d) * 1.6;
      controls.current.setLookAt(x + d * 0.5, d * 0.9, z + d * 0.5, x, 0, z, true);
    }
  }, [selectedId, controls, byResource]);
  return null;
}

/* dev-only: expose r3f state (camera, controls) for tooling */
function DevExpose() {
  const three = useThree();
  useEffect(() => {
    if (import.meta.env.DEV) (window as unknown as { __three?: unknown }).__three = three;
  });
  return null;
}

/* ── HUD bits ──────────────────────────────────────────────────────────── */
function LoaderHud() {
  const { active, progress } = useProgress();
  if (!active) return null;
  return <div className="load3d">Loading twin models… {progress.toFixed(0)}%</div>;
}

/* ═══ the view ═════════════════════════════════════════════════════════ */
export function TwinView() {
  const { projectScope, setProjectScope, select, selectedId, theme, refreshTick } = useManju();
  const dark = theme === 'dark';
  const [hovered, setHovered] = useState<string | null>(null);
  const [showLinks, setShowLinks] = useState(true);
  const models = useRef<THREE.Group>(null);
  const controls = useRef<CameraControls>(null);

  /* dev-only: expose camera controls for tooling (paired with __advance) */
  useEffect(() => {
    if (import.meta.env.DEV) (window as unknown as { __twinControls?: CameraControls | null }).__twinControls = controls.current;
  });

  const { data: projects } = useAsync(() => api.projects(), [refreshTick]);
  /* names for every bound entity (unscoped) */
  const { data: allGraph, error: graphError } = useAsync(() => api.graph({ level: 'entity' }), [refreshTick]);
  /* overlay data for the active project (members + 1-hop context) */
  const { data: scoped, loading: scopeLoading, error: scopeError } = useAsync(
    () => (projectScope === 'all' ? Promise.resolve(null) : api.graph({ project: projectScope, level: 'entity', expand: true })),
    [projectScope, refreshTick]
  );

  const { items, byResource, names } = useMemo(() => bindPlant(allGraph), [allGraph]);
  const activeProject = projects?.items.find((p) => p.resource_id === projectScope) || null;
  const graph = projectScope === 'all' ? allGraph : scopeLoading || scopeError ? null : scoped;
  const overlay = useMemo(() => {
    if (!graph || !allGraph) return null;
    const { objects, edges } = twinOverlay(graph, byResource, projectScope !== 'all');
    return { objects, edges: edges.slice(0, MAX_EDGES), total: edges.length };
  }, [graph, allGraph, byResource, projectScope]);

  return (
    <div className="canvashost">
      <Canvas shadows dpr={[1, 1.75]} gl={{ preserveDrawingBuffer: true }}
        resize={{ polyfill: ManualResizeObserver as unknown as typeof ResizeObserver }}
        camera={{ position: CAMERA_HOME.position as unknown as THREE.Vector3, fov: 42, near: 1, far: 1600 }}>
        {/* daylight ↔ evening (blue hour) depending on the UI theme */}
        <color attach="background" args={[dark ? '#1a2634' : '#dfe9f0']} />
        <fog attach="fog" args={[dark ? '#1a2634' : '#dfe9f0', dark ? 360 : 420, dark ? 1000 : 1100]} />
        {!dark && <Sky distance={3000} sunPosition={[120, 160, -80]} turbidity={5} rayleigh={0.6} />}
        <ambientLight intensity={dark ? 0.62 : 0.55} />
        <hemisphereLight args={dark ? ['#4a6c90', '#2e3b49', 0.78] : ['#dff0ff', '#c8c4ae', 0.5]} />
        <directionalLight
          position={[140, 190, -90]} intensity={dark ? 0.85 : 1.5} color={dark ? '#a9c9ef' : '#ffffff'} castShadow
          shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004}
          shadow-camera-left={-260} shadow-camera-right={260} shadow-camera-top={220} shadow-camera-bottom={-220} shadow-camera-far={620}
        />
        <Suspense fallback={null}>
          <Ground dark={dark} onDeselect={() => select(null)} onZone={(r) => select(r)} />
          <EveningLights lit={dark} />
          <group ref={models}>
            {items.map((item) => (
              <Item
                key={item.id} item={item}
                name={item.resource && names.get(item.resource)}
                hovered={hovered === item.id}
                selected={!!item.resource && selectedId === item.resource}
                onHover={setHovered}
                onSelect={(it) => select(it.resource!)}
              />
            ))}
          </group>
          {overlay && activeProject && Array.from(overlay.objects, ([id, member]) => {
            const item = byResource.get(id)!;
            return <MemberRing key={id} pos={item.pos} r={Math.max(4.5, (item.size || 10) * 0.66)}
              color={activeProject.color} secondary={!member} />;
          })}
          {showLinks && overlay && <AssetLinks models={models} items={items} edges={overlay.edges} dark={dark} />}
        </Suspense>
        <CameraControls ref={controls} makeDefault maxPolarAngle={Math.PI * 0.46} minDistance={22} maxDistance={520} />
        <CameraRig controls={controls} byResource={byResource} />
        <ReadyBeacon />
        <DevExpose />
      </Canvas>

      <LoaderHud />

      <div className="hud tl">
        <div className="hudcard">
          <div className="htitle">{activeDataset().emoji} {activeDataset().name} — Digital Twin</div>
          <div className="hsub">Click any object or zone to open its resource. Drag to orbit · scroll to zoom · double-click ground to deselect.</div>
          <div className="projlegend">
            <div className={'plrow' + (projectScope === 'all' ? ' on' : '')} onClick={() => setProjectScope('all')}>
              <span className="swatch" style={{ background: '#94a3b8' }} /> All projects · plant network
            </div>
            {(projects?.items || []).map((p) => (
              <div key={p.resource_id} className={'plrow' + (projectScope === p.resource_id ? ' on' : '')}
                onClick={() => setProjectScope(p.resource_id)}>
                <span className="swatch" style={{ background: p.color }} /> {p.icon} {p.name}
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="hud tr">
        <div className="hudstat">
          {graphError || scopeError ? 'Could not load plant connections' : !overlay ? 'Loading plant connections…'
            : `${overlay.objects.size} modeled assets · ${overlay.total > MAX_EDGES ? MAX_EDGES + ' of ' : ''}${overlay.total} connections`}
        </div>
        {showLinks && overlay && overlay.edges.length > 0 && (
          <div className="hudcard typelegend" title="Governed ConnectionTypes present in this overlay — colors match the pulsing edges">
            {[...new Set(overlay.edges.map((e) => e.connection_type))].sort().map((type) => (
              <span key={type} className="tlrow">
                <span className="swatch" style={{ background: edgeColor(type, dark) }} />
                {type.replace(/_/g, ' ')}
              </span>
            ))}
          </div>
        )}
        {!!overlay?.total && (
          <button className="tbtn" onClick={() => setShowLinks((on) => !on)}>
            {showLinks ? 'Hide connections' : 'Show connections'}
          </button>
        )}
        <button className="tbtn" onClick={() => controls.current?.setLookAt(...CAMERA_HOME.position, ...CAMERA_HOME.target, true)}>
          ⌂ Reset view
        </button>
      </div>
    </div>
  );
}
