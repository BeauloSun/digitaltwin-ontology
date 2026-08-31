import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { CameraControls, Html, QuadraticBezierLine, Sky, Text, useProgress } from '@react-three/drei';
import { api } from '../../api/client';
import { useAsync } from '../../hooks';
import { useManju } from '../../state/store';
import { CAMERA_HOME, ITEMS, RESOURCE_TO_ITEM, ROADS, ZONES, ZONE_BY_RESOURCE, type TwinItem } from './sceneConfig';
import { Chimney, Cooler, Crusher, EveningLights, GlbObject, Kiln, Mast, Rock, Silo, SiloBank, Tower, Tree } from './objects';
import { ManualResizeObserver } from '../../three/manualResize';
import { ReadyBeacon } from '../../three/ReadyBeacon';
import '../../three/devAdvance';
import { activeDataset } from '../../config';

const NOOP_RAYCAST = () => null;
const EDGE_COLORS: Record<string, string> = {
  monitors: '#7c3aed', feeds: '#0891b2', supplies: '#d97706', operates: '#dc2626',
  located_in: '#64748b', produced_by: '#16a34a'
};

/* ── one scene item: geometry + hover/click + selection ring ──────────── */
function Item({ item, name, hovered, selected, onHover, onSelect }: {
  item: TwinItem; name: string; hovered: boolean; selected: boolean;
  onHover: (id: string | null) => void; onSelect: (item: TwinItem) => void;
}) {
  const interactive = !!item.resource;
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
            {name}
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

function PulseEdge({ a, b, color }: { a: [number, number, number]; b: [number, number, number]; color: string }) {
  const dot = useRef<THREE.Mesh>(null);
  const { start, end, mid, curve } = useMemo(() => {
    const start = new THREE.Vector3(a[0], 3, a[2]);
    const end = new THREE.Vector3(b[0], 3, b[2]);
    const mid = start.clone().lerp(end, 0.5);
    mid.y = Math.max(11, start.distanceTo(end) * 0.22);
    return { start, end, mid, curve: new THREE.QuadraticBezierCurve3(start, mid, end) };
  }, [a, b]);
  const phase = useMemo(() => Math.random() * 1, [a, b]);
  useFrame(({ clock }) => {
    if (!dot.current) return;
    const t = (clock.elapsedTime * 0.22 + phase) % 1;
    dot.current.position.copy(curve.getPoint(t));
  });
  return (
    <group raycast={NOOP_RAYCAST}>
      <QuadraticBezierLine start={start} mid={mid} end={end} color={color} lineWidth={1.4} transparent opacity={0.5} raycast={NOOP_RAYCAST} />
      <mesh ref={dot} raycast={NOOP_RAYCAST}>
        <sphereGeometry args={[0.85, 10, 10]} />
        <meshBasicMaterial color={color} toneMapped={false} />
      </mesh>
    </group>
  );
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
function CameraRig({ controls }: { controls: React.RefObject<CameraControls> }) {
  const selectedId = useManju((s) => s.selectedId);
  useEffect(() => {
    if (!selectedId || !controls.current) return;
    const item = RESOURCE_TO_ITEM.get(selectedId);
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
  }, [selectedId, controls]);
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
  const controls = useRef<CameraControls>(null);

  /* dev-only: expose camera controls for tooling (paired with __advance) */
  useEffect(() => {
    if (import.meta.env.DEV) (window as unknown as { __twinControls?: CameraControls | null }).__twinControls = controls.current;
  });

  const { data: projects } = useAsync(() => api.projects(), []);
  /* names for every bound entity (unscoped) */
  const { data: allGraph } = useAsync(() => api.graph({ level: 'entity' }), [refreshTick]);
  /* overlay data for the active project (members + 1-hop context) */
  const { data: scoped } = useAsync(
    () => (projectScope === 'all' ? Promise.resolve(null) : api.graph({ project: projectScope, level: 'entity', expand: true })),
    [projectScope, refreshTick]
  );

  const names = useMemo(() => {
    const m = new Map<string, string>();
    allGraph?.nodes.forEach((n) => m.set(n.resource_id, n.name));
    return m;
  }, [allGraph]);

  const activeProject = projects?.items.find((p) => p.resource_id === projectScope) || null;
  const overlay = useMemo(() => {
    if (!scoped || !activeProject) return null;
    const members: { pos: [number, number, number]; r: number; secondary: boolean }[] = [];
    let memberCount = 0;
    scoped.nodes.forEach((n) => {
      const item = RESOURCE_TO_ITEM.get(n.resource_id);
      if (n.member) memberCount++;
      if (!item) return;
      members.push({ pos: item.pos, r: Math.max(4.5, (item.size || 10) * 0.66), secondary: !n.member });
    });
    const edges = scoped.edges
      .filter((e) => RESOURCE_TO_ITEM.has(e.a) && RESOURCE_TO_ITEM.has(e.b) && e.connection_type !== 'located_in')
      .slice(0, 40)
      .map((e) => ({
        a: RESOURCE_TO_ITEM.get(e.a)!.pos, b: RESOURCE_TO_ITEM.get(e.b)!.pos,
        color: EDGE_COLORS[e.connection_type] || '#64748b', type: e.connection_type
      }));
    return { members, edges, memberCount, color: activeProject.color };
  }, [scoped, activeProject]);

  const boundCount = useMemo(() => ITEMS.filter((i) => i.resource).length, []);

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
          {ITEMS.map((item) => (
            <Item
              key={item.id} item={item}
              name={(item.resource && names.get(item.resource)) || item.label || item.id}
              hovered={hovered === item.id}
              selected={!!item.resource && selectedId === item.resource}
              onHover={setHovered}
              onSelect={(it) => select(it.resource!)}
            />
          ))}
          {overlay && (
            <group>
              {overlay.members.map((m, i) => (
                <MemberRing key={i} pos={m.pos} r={m.r} color={overlay.color} secondary={m.secondary} />
              ))}
              {overlay.edges.map((e, i) => (
                <PulseEdge key={i} a={e.a} b={e.b} color={e.color} />
              ))}
            </group>
          )}
        </Suspense>
        <CameraControls ref={controls} makeDefault maxPolarAngle={Math.PI * 0.46} minDistance={22} maxDistance={520} />
        <CameraRig controls={controls} />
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
              <span className="swatch" style={{ background: '#94a3b8' }} /> All projects · no overlay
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
          {boundCount} bound objects · {ZONES.filter((z) => z.resource).length} topic zones
          {overlay ? ` · overlay: ${activeProject?.name} (${overlay.memberCount} members, ${overlay.edges.length} live connections)` : ''}
        </div>
        {overlay && overlay.edges.length > 0 && (
          <div className="hudcard typelegend" title="Governed ConnectionTypes present in this overlay — colors match the pulsing edges">
            {[...new Set(overlay.edges.map((e) => e.type))].sort().map((type) => (
              <span key={type} className="tlrow">
                <span className="swatch" style={{ background: EDGE_COLORS[type] || '#64748b' }} />
                {type.replace(/_/g, ' ')}
              </span>
            ))}
          </div>
        )}
        <button className="tbtn" onClick={() => controls.current?.setLookAt(...CAMERA_HOME.position, ...CAMERA_HOME.target, true)}>
          ⌂ Reset view
        </button>
      </div>
    </div>
  );
}
