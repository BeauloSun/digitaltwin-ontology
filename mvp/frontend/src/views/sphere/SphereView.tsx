import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Billboard, Html, Line, OrbitControls, Stars, Text } from '@react-three/drei';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import { api } from '../../api/client';
import { useAsync, useDebounced } from '../../hooks';
import { useManju } from '../../state/store';
import { ManualResizeObserver } from '../../three/manualResize';
import { ReadyBeacon } from '../../three/ReadyBeacon';
import '../../three/devAdvance';
import type { EntitySummary, Graph, GraphNode, ProjectSummary } from '../../api/types';

const NOOP_RAYCAST = () => null;

/* fibonacci sphere: i of n → unit position */
function fib(i: number, n: number): [number, number, number] {
  const y = n <= 1 ? 0 : 1 - (i / (n - 1)) * 2;
  const r = Math.sqrt(Math.max(0, 1 - y * y));
  const th = Math.PI * (3 - Math.sqrt(5)) * i;
  return [Math.cos(th) * r, y, Math.sin(th) * r];
}

/* arc between two points on a sphere, bulged outward */
function arcPoints(a: THREE.Vector3, b: THREE.Vector3, bulge = 1.3, segments = 24): THREE.Vector3[] {
  const mid = a.clone().add(b).multiplyScalar(0.5).normalize().multiplyScalar(a.length() * bulge);
  const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
  return curve.getPoints(segments);
}

/* group spin, honoring the auto-rotate toggle */
function SlowSpin({ children, speed = 0.05 }: { children: React.ReactNode; speed?: number }) {
  const g = useRef<THREE.Group>(null);
  const autoRotate = useManju((s) => s.autoRotate);
  useFrame((_, dt) => { if (g.current && autoRotate) g.current.rotation.y += dt * speed; });
  return <group ref={g}>{children}</group>;
}

/* ── layer dive transition ─────────────────────────────────────────────
   Click a sphere → the camera dives into it while a color-tinted cover fades
   in; content swaps behind the cover; the camera pulls back out of the new
   layer as the cover clears. Runs in useFrame (60 fps), eased per half. */
export interface Dive {
  dir: 'in' | 'out';
  center: THREE.Vector3;      /* world center of the clicked sphere ('in') or origin ('out') */
  color: string;
  swap: () => void;           /* called once, mid-transition, behind the cover */
}
const DIVE_SECONDS = 1.05;
const HOME_CAM = new THREE.Vector3(0, 5, 27);
const ease = (u: number) => (u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);

function TransitionRunner({ dive, onDone, coverRef, controlsRef }: {
  dive: Dive | null;
  onDone: () => void;
  coverRef: React.RefObject<HTMLDivElement>;
  controlsRef: React.RefObject<OrbitControlsImpl>;
}) {
  const { camera } = useThree();
  const st = useRef<{ t: number; swapped: boolean; done: boolean; camA: THREE.Vector3; tgtA: THREE.Vector3; camAEnd: THREE.Vector3 } | null>(null);

  useEffect(() => { st.current = null; }, [dive]);

  useFrame((_, dt) => {
    if (!dive) return;
    /* latched: once finished, ignore frames until the dive prop actually changes
       (React may commit setDive(null) a frame later than we complete) */
    if (st.current?.done) return;
    const controls = controlsRef.current;
    if (!st.current) {
      const camA = camera.position.clone();
      const tgtA = (controls?.target || new THREE.Vector3()).clone();
      /* phase-A destination: just inside the clicked sphere ('in'), or far out ('out') */
      const dir = camA.clone().sub(dive.center);
      if (dir.lengthSq() < 1e-6) dir.set(0, 0, 1);
      dir.normalize();
      const camAEnd = dive.dir === 'in'
        ? dive.center.clone().add(dir.multiplyScalar(1.6))
        : dive.center.clone().add(dir.multiplyScalar(58));
      st.current = { t: 0, swapped: false, done: false, camA, tgtA, camAEnd };
      if (controls) controls.enabled = false;
    }
    const s = st.current;
    /* clamp delta so a paused tab (or stepped frames) can't skip the animation */
    s.t = Math.min(1, s.t + Math.min(dt, 0.05) / DIVE_SECONDS);
    if (import.meta.env.DEV) (window as unknown as { __diveState?: unknown }).__diveState = { t: s.t, swapped: s.swapped, dir: dive.dir };

    /* cover opacity: bell around the midpoint, fully opaque for the swap */
    if (coverRef.current) {
      const o = Math.min(1, Math.max(0, 1 - Math.abs(s.t - 0.5) / 0.24));
      coverRef.current.style.opacity = String(o);
    }

    if (s.t < 0.5) {
      const u = ease(s.t * 2);
      camera.position.lerpVectors(s.camA, s.camAEnd, u);
      controlsRef.current?.target.lerpVectors(s.tgtA, dive.center, u);
    } else {
      if (!s.swapped) {
        s.swapped = true;
        dive.swap();
        if (controlsRef.current) controlsRef.current.target.set(0, 0, 0);
      }
      const u = ease((s.t - 0.5) * 2);
      /* phase B: settle out of (dir 'in') or into (dir 'out') the new layer toward home */
      const from = dive.dir === 'in' ? new THREE.Vector3(0, 1.2, 6) : new THREE.Vector3(0, 8, 48);
      camera.position.lerpVectors(from, HOME_CAM, u);
      controlsRef.current?.target.set(0, 0, 0);
    }
    camera.updateProjectionMatrix();
    controlsRef.current?.update();

    if (s.t >= 1) {
      s.done = true;
      if (coverRef.current) coverRef.current.style.opacity = '0';
      if (controlsRef.current) controlsRef.current.enabled = true;
      onDone();
    }
  });
  return null;
}

/* ── galaxy: one sphere per project ────────────────────────────────────── */
function Galaxy({ projects, topicsByProject, onEnter }: {
  projects: ProjectSummary[];
  topicsByProject: Map<string, GraphNode[]>;
  onEnter: (p: ProjectSummary, worldCenter: THREE.Vector3) => void;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const centers = useMemo(() => {
    const m = new Map<string, THREE.Vector3>();
    projects.forEach((p, i) => {
      const [x, y, z] = fib(i, Math.max(projects.length, 2));
      m.set(p.resource_id, new THREE.Vector3(x * 11, y * 5, z * 11));
    });
    return m;
  }, [projects]);

  const shared = useMemo(() => {
    const topicHomes = new Map<string, string[]>();
    topicsByProject.forEach((topics, pid) => {
      topics.forEach((t) => topicHomes.set(t.resource_id, [...(topicHomes.get(t.resource_id) || []), pid]));
    });
    const arcs: { from: THREE.Vector3; to: THREE.Vector3 }[] = [];
    topicHomes.forEach((pids) => {
      for (let i = 0; i < pids.length - 1; i++) {
        const a = centers.get(pids[i]);
        const b = centers.get(pids[i + 1]);
        if (a && b) arcs.push({ from: a, to: b });
      }
    });
    return arcs;
  }, [topicsByProject, centers]);

  return (
    <SlowSpin>
      {projects.map((p) => {
        const c = centers.get(p.resource_id)!;
        const topics = topicsByProject.get(p.resource_id) || [];
        const R = 2.6 + Math.min(2, p.member_count * 0.04);
        return (
          <group key={p.resource_id} position={c}>
            <mesh
              onClick={(e) => {
                e.stopPropagation();
                const world = new THREE.Vector3();
                e.object.getWorldPosition(world);
                onEnter(p, world);
              }}
              onPointerOver={(e) => { e.stopPropagation(); setHover(p.resource_id); document.body.style.cursor = 'pointer'; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = 'default'; }}
            >
              <sphereGeometry args={[R, 32, 24]} />
              <meshBasicMaterial color={p.color} transparent opacity={hover === p.resource_id ? 0.2 : 0.09} />
            </mesh>
            <mesh raycast={NOOP_RAYCAST}>
              <sphereGeometry args={[R, 24, 16]} />
              <meshBasicMaterial color={p.color} wireframe transparent opacity={hover === p.resource_id ? 0.35 : 0.16} />
            </mesh>
            {topics.map((t, i) => {
              const [x, y, z] = fib(i, Math.max(topics.length, 2));
              return (
                <mesh key={t.resource_id} position={[x * R * 0.62, y * R * 0.62, z * R * 0.62]} raycast={NOOP_RAYCAST}>
                  <sphereGeometry args={[0.22 + Math.min(0.3, (t.entity_count || 1) * 0.012), 12, 10]} />
                  <meshBasicMaterial color={t.color || '#8ea0ad'} />
                </mesh>
              );
            })}
            <Billboard position={[0, -R - 0.9, 0]}>
              <Text fontSize={0.62} color="#dfe9f2" anchorX="center" outlineWidth={0.02} outlineColor="#0b1420" raycast={NOOP_RAYCAST}>
                {p.icon + ' ' + p.name}
              </Text>
              <Text position={[0, -0.8, 0]} fontSize={0.36} color="#7d93a8" anchorX="center" raycast={NOOP_RAYCAST}>
                {`${topics.length} topics · ${p.member_count} resources`}
              </Text>
            </Billboard>
          </group>
        );
      })}
      {shared.map((s, i) => (
        <Line key={i} points={arcPoints(s.from, s.to, 1.25, 28)} color="#22b8d4" transparent opacity={0.35}
          lineWidth={1} dashed dashSize={0.4} gapSize={0.25} raycast={NOOP_RAYCAST} />
      ))}
    </SlowSpin>
  );
}

/* ── one project: topic nodes on a sphere ──────────────────────────────── */
function ProjectSphere({ graph, color, onDrill }: {
  graph: Graph; color: string;
  onDrill: (node: GraphNode, worldCenter: THREE.Vector3) => void;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const R = 6;
  const pos = useMemo(() => {
    const m = new Map<string, THREE.Vector3>();
    graph.nodes.forEach((n, i) => {
      const [x, y, z] = fib(i, Math.max(graph.nodes.length, 2));
      m.set(n.resource_id, new THREE.Vector3(x * R, y * R, z * R));
    });
    return m;
  }, [graph]);
  const maxCount = Math.max(1, ...graph.edges.map((e) => e.count || 1));

  return (
    <SlowSpin>
      <mesh raycast={NOOP_RAYCAST}>
        <sphereGeometry args={[R, 32, 24]} />
        <meshBasicMaterial color={color} wireframe transparent opacity={0.07} />
      </mesh>
      {graph.edges.map((e, i) => {
        const a = pos.get(e.a);
        const b = pos.get(e.b);
        if (!a || !b) return null;
        return (
          <Line key={i} points={arcPoints(a, b, 1.35)} color="#22b8d4" transparent
            opacity={0.25 + 0.5 * ((e.count || 1) / maxCount)} lineWidth={1 + 2.4 * ((e.count || 1) / maxCount)} raycast={NOOP_RAYCAST} />
        );
      })}
      {graph.nodes.map((n) => {
        const p = pos.get(n.resource_id)!;
        const r = 0.42 + Math.min(0.85, Math.sqrt(n.entity_count || 1) * 0.14);
        return (
          <group key={n.resource_id} position={p}>
            <mesh
              onClick={(e) => {
                e.stopPropagation();
                const world = new THREE.Vector3();
                e.object.getWorldPosition(world);
                onDrill(n, world);
              }}
              onPointerOver={(e) => { e.stopPropagation(); setHover(n.resource_id); document.body.style.cursor = 'pointer'; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = 'default'; }}
            >
              <sphereGeometry args={[r, 20, 16]} />
              <meshStandardMaterial color={n.color || '#8ea0ad'} emissive={n.color || '#8ea0ad'}
                emissiveIntensity={hover === n.resource_id ? 0.9 : 0.35} roughness={0.4} />
            </mesh>
            <Billboard position={[0, -r - 0.46, 0]}>
              <Text fontSize={0.4} color="#eaf2f8" anchorX="center" outlineWidth={0.016} outlineColor="#0b1420" raycast={NOOP_RAYCAST}>
                {n.name}
              </Text>
              <Text position={[0, -0.5, 0]} fontSize={0.26} color="#7d93a8" anchorX="center" raycast={NOOP_RAYCAST}>
                {`${n.entity_count} entities`}
              </Text>
            </Billboard>
          </group>
        );
      })}
    </SlowSpin>
  );
}

/* ── topic drill-in: top-N entity constellation ────────────────────────── */
function Constellation({ items, color, edges, onPick, selectedId }: {
  items: EntitySummary[]; color: string;
  edges: { a: string; b: string }[];
  onPick: (id: string) => void; selectedId: string | null;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const R = 6;
  const pos = useMemo(() => {
    const m = new Map<string, THREE.Vector3>();
    items.forEach((e, i) => {
      const [x, y, z] = fib(i, Math.max(items.length, 2));
      m.set(e.resource_id, new THREE.Vector3(x * R, y * R, z * R));
    });
    return m;
  }, [items]);
  const maxSal = Math.max(1, ...items.map((e) => e.salience));

  return (
    <SlowSpin speed={0.04}>
      <mesh raycast={NOOP_RAYCAST}>
        <sphereGeometry args={[R, 32, 24]} />
        <meshBasicMaterial color={color} wireframe transparent opacity={0.06} />
      </mesh>
      {edges.map((e, i) => {
        const a = pos.get(e.a);
        const b = pos.get(e.b);
        if (!a || !b) return null;
        return <Line key={i} points={arcPoints(a, b, 1.18)} color="#7af0e6" transparent opacity={0.22} lineWidth={1} raycast={NOOP_RAYCAST} />;
      })}
      {items.map((e) => {
        const p = pos.get(e.resource_id)!;
        const r = 0.14 + 0.3 * Math.sqrt(e.salience / maxSal);
        const active = hover === e.resource_id || selectedId === e.resource_id;
        return (
          <group key={e.resource_id} position={p}>
            <mesh
              onClick={(ev) => { ev.stopPropagation(); onPick(e.resource_id); }}
              onPointerOver={(ev) => { ev.stopPropagation(); setHover(e.resource_id); document.body.style.cursor = 'pointer'; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = 'default'; }}
            >
              <sphereGeometry args={[r, 14, 12]} />
              <meshStandardMaterial color={color} emissive={color} emissiveIntensity={active ? 1.4 : 0.4} roughness={0.4} />
            </mesh>
            {selectedId === e.resource_id && (
              <mesh raycast={NOOP_RAYCAST}>
                <sphereGeometry args={[r + 0.12, 14, 12]} />
                <meshBasicMaterial color="#7af0e6" wireframe transparent opacity={0.7} />
              </mesh>
            )}
            {active && (
              <Html position={[0, r + 0.3, 0]} center zIndexRange={[30, 10]}>
                <div style={{
                  background: 'rgba(10,18,26,0.92)', color: '#eaf2f8', padding: '3px 9px', borderRadius: 6,
                  font: '600 11.5px Segoe UI, sans-serif', whiteSpace: 'nowrap', pointerEvents: 'none',
                  border: '1px solid rgba(122,240,230,0.25)'
                }}>
                  {e.name} · {e.salience} conn
                </div>
              </Html>
            )}
          </group>
        );
      })}
    </SlowSpin>
  );
}

function DevExpose({ controlsRef }: { controlsRef: React.RefObject<OrbitControlsImpl> }) {
  const three = useThree();
  useEffect(() => {
    if (import.meta.env.DEV) {
      (window as unknown as { __sphereThree?: unknown }).__sphereThree = three;
      (window as unknown as { __sphereControls?: unknown }).__sphereControls = controlsRef.current;
    }
  });
  return null;
}

/* ═══ the view ═════════════════════════════════════════════════════════ */
type Level = { kind: 'galaxy' } | { kind: 'project'; projectId: string } | { kind: 'topic'; projectId: string | null; topicId: string };

export function SphereView() {
  const { select, selectedId, topN, setTopN, projectScope, setProjectScope, autoRotate, setAutoRotate, refreshTick } = useManju();
  const [level, setLevel] = useState<Level>(
    projectScope !== 'all' ? { kind: 'project', projectId: projectScope } : { kind: 'galaxy' }
  );
  const [dive, setDive] = useState<Dive | null>(null);
  const [search, setSearch] = useState('');
  const dq = useDebounced(search, 250);
  const coverRef = useRef<HTMLDivElement>(null);
  const controlsRef = useRef<OrbitControlsImpl>(null!);

  const { data: projects } = useAsync(() => api.projects(), [refreshTick]);

  const { data: galaxyTopics } = useAsync(async () => {
    if (!projects) return null;
    const m = new Map<string, GraphNode[]>();
    await Promise.all(projects.items.map(async (p) => {
      const g = await api.graph({ project: p.resource_id, level: 'topic' });
      m.set(p.resource_id, g.nodes);
    }));
    return m;
  }, [projects, refreshTick]);

  const { data: projGraph } = useAsync(
    () => (level.kind === 'project' ? api.graph({ project: level.projectId, level: 'topic', expand: true }) : Promise.resolve(null)),
    [level, refreshTick]
  );

  const { data: topic } = useAsync(
    () => (level.kind === 'topic' ? api.topic(level.topicId) : Promise.resolve(null)),
    [level, refreshTick]
  );
  const { data: ents } = useAsync(
    () => (level.kind === 'topic'
      ? api.topicEntities(level.topicId, { limit: topN, sort: 'salience', search: dq })
      : Promise.resolve(null)),
    [level, topN, dq, refreshTick]
  );
  const { data: entGraph } = useAsync(() => api.graph({ level: 'entity' }), [refreshTick]);

  const constellationEdges = useMemo(() => {
    if (!ents || !entGraph) return [];
    const shown = new Set(ents.items.map((e) => e.resource_id));
    return entGraph.edges.filter((e) => shown.has(e.a) && shown.has(e.b)).map((e) => ({ a: e.a, b: e.b }));
  }, [ents, entGraph]);

  const activeProject = level.kind === 'project' ? projects?.items.find((p) => p.resource_id === level.projectId) : null;

  /* dive helpers — content swaps behind the cover, mid-flight */
  const startDive = (dir: 'in' | 'out', center: THREE.Vector3, color: string, swap: () => void) => {
    if (dive) return;
    if (coverRef.current) {
      coverRef.current.style.background = `radial-gradient(60% 60% at 50% 50%, ${color}33 0%, #0d1722 70%)`;
    }
    setDive({ dir, center, color, swap });
  };

  const enterProject = (p: ProjectSummary, world: THREE.Vector3) =>
    startDive('in', world, p.color, () => {
      setLevel({ kind: 'project', projectId: p.resource_id });
      setProjectScope(p.resource_id);
    });

  const enterTopic = (n: GraphNode, world: THREE.Vector3) =>
    startDive('in', world, n.color || '#22b8d4', () => {
      setLevel({ kind: 'topic', projectId: level.kind === 'project' ? level.projectId : null, topicId: n.resource_id });
      setSearch('');
      select(n.resource_id);
    });

  const back = () => {
    const color = level.kind === 'topic' ? (topic?.color || '#22b8d4') : (activeProject?.color || '#0891b2');
    startDive('out', new THREE.Vector3(0, 0, 0), color, () => {
      if (level.kind === 'topic') setLevel(level.projectId ? { kind: 'project', projectId: level.projectId } : { kind: 'galaxy' });
      else { setLevel({ kind: 'galaxy' }); setProjectScope('all'); }
    });
  };

  const crumb =
    level.kind === 'galaxy' ? 'Galaxy — all projects' :
    level.kind === 'project' ? (activeProject?.name || level.projectId) :
    (topic?.name || level.topicId);

  return (
    <div className="canvashost" style={{ background: 'radial-gradient(1200px 800px at 50% 40%, #14222f 0%, #0b141d 60%, #070d13 100%)' }}>
      <Canvas dpr={[1, 1.75]} gl={{ preserveDrawingBuffer: true }}
        resize={{ polyfill: ManualResizeObserver as unknown as typeof ResizeObserver }}
        camera={{ position: [0, 5, 27], fov: 46, near: 0.1, far: 300 }}>
        <color attach="background" args={['#0d1722']} />
        <ambientLight intensity={0.7} />
        <pointLight position={[20, 24, 18]} intensity={900} color="#dff0ff" />
        <Stars radius={90} depth={40} count={2200} factor={3} saturation={0} fade speed={0.4} />
        <Suspense fallback={null}>
          {level.kind === 'galaxy' && projects && galaxyTopics && (
            <Galaxy projects={projects.items} topicsByProject={galaxyTopics} onEnter={enterProject} />
          )}
          {level.kind === 'project' && projGraph && (
            <ProjectSphere graph={projGraph} color={activeProject?.color || '#0891b2'} onDrill={enterTopic} />
          )}
          {level.kind === 'topic' && ents && topic && (
            <Constellation items={ents.items} color={topic.color || '#22b8d4'} edges={constellationEdges}
              onPick={(id) => select(id)} selectedId={selectedId} />
          )}
        </Suspense>
        <OrbitControls
          ref={controlsRef} makeDefault
          enablePan screenSpacePanning enableDamping dampingFactor={0.09}
          mouseButtons={{ LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }}
          minDistance={4} maxDistance={70}
        />
        <TransitionRunner dive={dive} onDone={() => setDive(null)} coverRef={coverRef} controlsRef={controlsRef} />
        <ReadyBeacon />
        <DevExpose controlsRef={controlsRef} />
      </Canvas>

      {/* dive cover — tinted with the clicked sphere's color, driven per-frame */}
      <div ref={coverRef} style={{
        position: 'absolute', inset: 0, opacity: 0, pointerEvents: 'none', zIndex: 15,
        background: '#0d1722', transition: 'none'
      }} />

      <div className="hud tl">
        <div className="hudcard">
          <div className="htitle">🌐 Ontology Sphere</div>
          <div className="hsub">
            {level.kind === 'galaxy' && 'Each sphere is a Project; dots are its Topics. Dashed arcs join Topics shared across projects. Click a sphere to dive in.'}
            {level.kind === 'project' && 'Nodes are Topics sized by entity count; arcs aggregate the entity-level connections between them. Click a topic to dive into its constellation.'}
            {level.kind === 'topic' && 'The constellation shows the top-N most connected entities. Adjust N, search to pull anything in, click a star to inspect.'}
          </div>
          <div className="hsub" style={{ marginTop: 4 }}>
            Left-drag rotate · right-drag move · scroll zoom
          </div>
          <div className="sphere-crumb" style={{ marginTop: 9 }}>
            {level.kind !== 'galaxy' && <button onClick={back} disabled={!!dive}>‹ Back</button>}
            <span style={{ fontSize: 12.5, fontWeight: 700 }}>{crumb}</span>
          </div>
        </div>
      </div>

      <div className="hud tr">
        <button className={'tbtn' + (autoRotate ? '' : '')} onClick={() => setAutoRotate(!autoRotate)}
          title="Toggle the slow automatic rotation of the spheres">
          {autoRotate ? '⟳ Auto-rotate: on' : '⊘ Auto-rotate: off'}
        </button>
        {level.kind === 'topic' && (
          <>
            <div className="hudcard">
              <div className="hudslider">
                <span>Top</span>
                <input type="range" min={10} max={200} step={5} value={topN} onChange={(e) => setTopN(parseInt(e.target.value))} />
                <b>{topN}</b>
              </div>
              <input
                type="search" placeholder="Search entities…" value={search} onChange={(e) => setSearch(e.target.value)}
                style={{ marginTop: 8, width: '100%', padding: '6px 10px', border: '1px solid var(--line)', borderRadius: 7, fontSize: 12.5, background: 'var(--panel)', color: 'var(--ink)' }}
              />
            </div>
            <div className="hudstat">
              {ents ? `${ents.items.length} of ${ents.total} entities · ${constellationEdges.length} connections shown` : 'loading…'}
            </div>
          </>
        )}
        {level.kind === 'project' && projGraph && (
          <div className="hudstat">{projGraph.nodes.length} topics · {projGraph.edges.length} aggregated connection bundles</div>
        )}
        {level.kind === 'galaxy' && projects && (
          <div className="hudstat">{projects.items.length} projects · shared topics linked by dashed arcs</div>
        )}
      </div>
    </div>
  );
}
