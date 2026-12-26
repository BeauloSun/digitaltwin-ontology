import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Billboard, Html, Line, OrbitControls, Text } from '@react-three/drei';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import { api } from '../../api/client';
import { useAsync, useDebounced } from '../../hooks';
import { useManju } from '../../state/store';
import { ManualResizeObserver } from '../../three/manualResize';
import { ReadyBeacon } from '../../three/ReadyBeacon';
import '../../three/devAdvance';
import type { EntitySummary, Graph, GraphNode, ProjectSummary } from '../../api/types';
import { colorFor } from '../../config';
import { constellationLinks } from './constellationLinks';

const NOOP_RAYCAST = () => null;

/* ══ POC art direction ═══════════════════════════════════════════════════
   Ported from the POC canvas sphere (poc/src/App.jsx drawSphere/drawGalaxy/
   drawTrans): near-black ground, one neon hue per resource, a lat/long wire
   globe whose far side dims to a whisper, flat unlit dots, dark-haloed labels,
   and — on click — a morph rather than a camera move. */
const BG = '#070809';
const WIRE = '#82a0b4';        /* POC rgba(130,160,180,·) */
const WIRE_FRONT = 0.16;
const WIRE_BACK = 0.05;
const INK = '#e6edf2';
const INK2 = '#8ea0ad';
const HILITE = '#7af0e6';      /* POC --cyan2: selection + shared-topic arcs */
const LINK = '#3fe3d6';        /* POC --cyan: connection bundles */
const HOME_CAM = new THREE.Vector3(0, 5, 27);
/* radius of a drilled-in sphere — framed by HOME_CAM, which the camera never leaves */
const R_BIG = 6;

function rgba(hex: string, a: number): string {
  const h = hex.replace('#', '');
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
}

/* The app palette (config.ts) is tuned for the light Explorer; on the sphere's
   near-black ground the same hue has to glow instead. Keep the hue, force the
   POC's saturation/lightness so every dot reads like a neon marker. */
const neonCache = new Map<string, string>();
function neon(hex: string | undefined): string {
  const src = hex || '#7e8c98';
  const hit = neonCache.get(src);
  if (hit) return hit;
  const c = new THREE.Color(src);
  const hsl = { h: 0, s: 0, l: 0 };
  c.getHSL(hsl, THREE.SRGBColorSpace);
  c.setHSL(hsl.h, Math.max(hsl.s, 0.62), 0.63, THREE.SRGBColorSpace);
  const out = '#' + c.getHexString(THREE.SRGBColorSpace);
  neonCache.set(src, out);
  return out;
}

/* offset fibonacci sphere: i of n → unit position. The half-step offset keeps
   every point off the poles, so 2-3 item layouts read as a loose band instead
   of a stark pole-to-pole triangle. */
function fib(i: number, n: number): [number, number, number] {
  const y = 1 - ((i + 0.5) / Math.max(n, 1)) * 2;
  const r = Math.sqrt(Math.max(0, 1 - y * y));
  const th = Math.PI * (3 - Math.sqrt(5)) * i;
  return [Math.cos(th) * r, y, Math.sin(th) * r];
}
const fibVec = (i: number, n: number, R: number) => new THREE.Vector3(...fib(i, n)).multiplyScalar(R);

/* arc between two points around the shared origin: slerp the directions, lerp
   the radii and lift the middle outward — a connection always sweeps around
   the globe, never a chord through it, even for antipodal pairs */
const ARC_UP = new THREE.Vector3(0, 1, 0);
const ARC_SIDE = new THREE.Vector3(1, 0, 0);
function arcPoints(a: THREE.Vector3, b: THREE.Vector3, bulge = 1.3, segments = 24): THREE.Vector3[] {
  const ra = a.length() || 1e-6;
  const rb = b.length() || 1e-6;
  const an = a.clone().multiplyScalar(1 / ra);
  const bn = b.clone().multiplyScalar(1 / rb);
  const omega = an.angleTo(bn);
  const axis = new THREE.Vector3().crossVectors(an, bn);
  /* parallel or antipodal endpoints leave the great circle underdetermined —
     any stable perpendicular picks one */
  if (axis.lengthSq() < 1e-8) axis.crossVectors(Math.abs(an.y) < 0.9 ? ARC_UP : ARC_SIDE, an);
  axis.normalize();
  const q = new THREE.Quaternion();
  const pts: THREE.Vector3[] = [];
  for (let s = 0; s <= segments; s++) {
    const t = s / segments;
    const r = (ra + (rb - ra) * t) * (1 + (bulge - 1) * Math.sin(Math.PI * t));
    pts.push(an.clone().applyQuaternion(q.setFromAxisAngle(axis, omega * t)).multiplyScalar(r));
  }
  return pts;
}

/* ── shared geometry / textures ────────────────────────────────────────── */
const UNIT_SPHERE = new THREE.SphereGeometry(1, 20, 16);
const UNIT_CIRCLE = (() => {
  const pts: number[] = [];
  for (let i = 0; i < 96; i++) pts.push(Math.cos((i / 96) * Math.PI * 2), Math.sin((i / 96) * Math.PI * 2), 0);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
  return g;
})();
/* POC's radial globe fill: highlight offset up-left, fading to nothing at the rim */
const glowCache = new Map<string, THREE.Texture>();
function glowTexture(color: string): THREE.Texture {
  const hit = glowCache.get(color);
  if (hit) return hit;
  const S = 256;
  const cv = document.createElement('canvas');
  cv.width = cv.height = S;
  const g = cv.getContext('2d')!;
  const grd = g.createRadialGradient(S * 0.38, S * 0.35, S * 0.05, S / 2, S / 2, S / 2);
  grd.addColorStop(0, rgba(color, 0.30));
  grd.addColorStop(0.7, 'rgba(40,80,90,0.10)');
  grd.addColorStop(1, rgba(color, 0));
  g.fillStyle = grd;
  g.fillRect(0, 0, S, S);
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace;
  glowCache.set(color, t);
  return t;
}

type MatRef = React.MutableRefObject<THREE.Material | null>;

/* ── globe primitives ──────────────────────────────────────────────────── */
function GlobeGlow({ color, radius, matRef }: { color: string; radius: number; matRef?: MatRef }) {
  const tex = useMemo(() => glowTexture(color), [color]);
  return (
    <Billboard>
      <mesh raycast={NOOP_RAYCAST}>
        <planeGeometry args={[radius * 2.1, radius * 2.1]} />
        <meshBasicMaterial ref={matRef as never} map={tex} transparent depthWrite={false} blending={THREE.AdditiveBlending} />
      </mesh>
    </Billboard>
  );
}

/* the POC's flat silhouette circle — a billboarded ring, not a 3D wire sphere */
function GlobeRim({ color, radius, opacity = 0.2, lineRef }: {
  color: string; radius: number; opacity?: number; lineRef?: React.MutableRefObject<THREE.LineLoop | null>;
}) {
  const own = useRef<THREE.LineLoop | null>(null);
  const ref = lineRef ?? own;
  const { camera } = useThree();
  useFrame(() => {
    const o = ref.current;
    if (o) { o.quaternion.copy(camera.quaternion); o.scale.setScalar(radius); }
  });
  return (
    <lineLoop ref={ref} geometry={UNIT_CIRCLE} raycast={NOOP_RAYCAST}>
      <lineBasicMaterial color={color} transparent opacity={opacity} blending={THREE.AdditiveBlending} depthWrite={false} />
    </lineLoop>
  );
}

/* 5 latitude + 3 longitude great circles. The POC dims the far half to 0.05 and
   keeps the near half at 0.16; here that split is recomputed per frame from the
   camera position in the globe's own space, so it survives spin and orbit. */
function GlobeWires({ radius, matRef }: { radius: number; matRef?: MatRef }) {
  const ref = useRef<THREE.LineSegments>(null);
  const { camera } = useThree();

  const { geometry, base } = useMemo(() => {
    const pos: number[] = [];
    const push = (fn: (a: number) => [number, number, number]) => {
      const N = 64;
      for (let i = 0; i < N; i++) {
        const a = (i / N) * Math.PI * 2;
        const b = ((i + 1) / N) * Math.PI * 2;
        pos.push(...fn(a), ...fn(b));
      }
    };
    for (let k = -2; k <= 2; k++) {
      const lat = k / 3;
      const r = Math.sqrt(1 - lat * lat);
      push((a) => [Math.cos(a) * r, lat, Math.sin(a) * r]);
    }
    for (let k = 0; k < 3; k++) {
      const ph = (k / 3) * Math.PI;
      push((a) => [Math.cos(a) * Math.cos(ph), Math.sin(a), Math.cos(a) * Math.sin(ph)]);
    }
    /* unit sphere; the mesh scale carries the radius */
    const arr = new Float32Array(pos);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(new Float32Array(pos.length), 3));
    return { geometry: g, base: arr };
  }, []);

  /* front/back tints resolved in sRGB so the ratio matches the POC's alphas */
  const tints = useMemo(() => {
    const mk = (f: number) => {
      const src = new THREE.Color(WIRE);
      const rgb = { r: 0, g: 0, b: 0 };
      src.getRGB(rgb, THREE.SRGBColorSpace);
      return new THREE.Color().setRGB(rgb.r * f, rgb.g * f, rgb.b * f, THREE.SRGBColorSpace);
    };
    return { front: mk(WIRE_FRONT), back: mk(WIRE_BACK) };
  }, []);

  const camLocal = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    const o = ref.current;
    if (!o) return;
    o.scale.setScalar(radius);
    camLocal.copy(camera.position);
    o.worldToLocal(camLocal);   /* undoes the radius scale too → unit-sphere space */
    const col = o.geometry.getAttribute('color') as THREE.BufferAttribute;
    for (let i = 0; i < base.length; i += 3) {
      /* on a unit sphere a vertex faces the camera when v·cam > 1 */
      const d = base[i] * camLocal.x + base[i + 1] * camLocal.y + base[i + 2] * camLocal.z;
      const t = d > 1 ? tints.front : tints.back;
      col.array[i] = t.r; col.array[i + 1] = t.g; col.array[i + 2] = t.b;
    }
    col.needsUpdate = true;
  });

  return (
    <lineSegments ref={ref} geometry={geometry} raycast={NOOP_RAYCAST}>
      <lineBasicMaterial ref={matRef as never} vertexColors transparent depthWrite={false} blending={THREE.AdditiveBlending} />
    </lineSegments>
  );
}

/* the POC label: 600-weight name over a dark halo, muted mono sub-line */
function NodeLabel({ y, name, sub, size = 0.34, opacity = 1 }: {
  y: number; name: string; sub?: string; size?: number; opacity?: number;
}) {
  return (
    <Billboard position={[0, y, 0]}>
      <Text fontSize={size} color={INK} anchorX="center" fillOpacity={opacity}
        outlineWidth={size * 0.14} outlineColor="#0a0c0f" outlineOpacity={0.85 * opacity} raycast={NOOP_RAYCAST}>
        {name}
      </Text>
      {sub && (
        <Text position={[0, -size * 1.3, 0]} fontSize={size * 0.62} color={INK2} anchorX="center"
          fillOpacity={opacity * 0.9} outlineWidth={size * 0.08} outlineColor="#0a0c0f" outlineOpacity={0.7 * opacity}
          raycast={NOOP_RAYCAST}>
          {sub}
        </Text>
      )}
    </Billboard>
  );
}

/* group spin, honoring the auto-rotate toggle */
function SlowSpin({ children, speed = 0.05 }: { children: React.ReactNode; speed?: number }) {
  const g = useRef<THREE.Group>(null);
  const autoRotate = useManju((s) => s.autoRotate);
  useFrame((_, dt) => { if (g.current && autoRotate) g.current.rotation.y += dt * speed; });
  return <group ref={g}>{children}</group>;
}

/* ══ layer 1 — galaxy: one sphere per project ════════════════════════════ */
/* Projects range from a few dozen to thousands of members. Leave room for
   their labels and the paths between them even at the top of that range. */
const projectRadius = (p: ProjectSummary) => 2.2 + Math.min(0.85, Math.log10(1 + p.member_count) * 0.24);
const topicDotRadius = (t: GraphNode) => 0.22 + Math.min(0.3, (t.entity_count || 1) * 0.012);

function galaxyCenters(projects: ProjectSummary[]): Map<string, THREE.Vector3> {
  const m = new Map<string, THREE.Vector3>();
  projects.forEach((p, i) => {
    const [x, y, z] = fib(i, Math.max(projects.length, 2));
    m.set(p.resource_id, new THREE.Vector3(x * 12, y * 7.2 + 1.25, z * 8));
  });
  return m;
}
/* a topic dot's seat inside its project ball */
const topicSeat = (center: THREE.Vector3, i: number, n: number, R: number) =>
  center.clone().add(fibVec(i, n, R * 0.62));

function Galaxy({ projects, topicsByProject, onEnter }: {
  projects: ProjectSummary[];
  topicsByProject: Map<string, GraphNode[]>;
  onEnter: (p: ProjectSummary, center: THREE.Vector3) => void;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const centers = useMemo(() => galaxyCenters(projects), [projects]);

  const shared = useMemo(() => {
    /* Join matching dots. Centre-to-centre paths collapse multiple shared
       topics to a single stroke and a chain omits non-adjacent projects. */
    const homes = new Map<string, { id: string; pos: THREE.Vector3 }[]>();
    const arcs: { a: string; b: string; points: THREE.Vector3[] }[] = [];
    projects.forEach((project) => {
      const id = project.resource_id;
      const topics = topicsByProject.get(id) ?? [];
      topics.forEach((topic, index) => {
        const pos = topicSeat(centers.get(id)!, index, Math.max(2, topics.length), projectRadius(project));
        const others = homes.get(topic.resource_id) ?? [];
        for (const other of others) {
          const mid = other.pos.clone().lerp(pos, 0.5);
          mid.y += 0.2 * other.pos.distanceTo(pos);
          const points = new THREE.QuadraticBezierCurve3(other.pos, mid, pos).getPoints(24);
          arcs.push({ a: other.id, b: id, points });
        }
        others.push({ id, pos });
        homes.set(topic.resource_id, others);
      });
    });
    return arcs;
  }, [projects, topicsByProject, centers]);

  return (
    <SlowSpin>
      {projects.map((p) => {
        const c = centers.get(p.resource_id)!;
        const topics = topicsByProject.get(p.resource_id) || [];
        const R = projectRadius(p);
        const hot = hover === p.resource_id;
        const col = neon(p.color);
        return (
          <group key={p.resource_id} position={c}>
            <GlobeGlow color={col} radius={R} />
            <GlobeRim color={col} radius={R} opacity={hot ? 0.9 : 0.38} />
            <mesh
              onClick={(e) => { e.stopPropagation(); onEnter(p, c); }}
              onPointerOver={(e) => { e.stopPropagation(); setHover(p.resource_id); document.body.style.cursor = 'pointer'; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = 'default'; }}
            >
              <sphereGeometry args={[R, 24, 18]} />
              <meshBasicMaterial color={col} transparent opacity={hot ? 0.07 : 0.02} depthWrite={false} />
            </mesh>
            {topics.map((t, i) => (
              <mesh key={t.resource_id} geometry={UNIT_SPHERE} raycast={NOOP_RAYCAST}
                position={fibVec(i, Math.max(topics.length, 2), R * 0.62)}
                scale={topicDotRadius(t)}>
                <meshBasicMaterial color={neon(t.color)} />
              </mesh>
            ))}
            <NodeLabel y={-R - 0.8} size={0.42} name={p.icon + ' ' + p.name}
              sub={`${topics.length} topics · ${p.member_count} resources`} />
          </group>
        );
      })}
      {shared.map((s, i) => (
        <Line key={i} points={s.points} color={HILITE} transparent depthWrite={false}
          opacity={!hover ? 0.58 : hover === s.a || hover === s.b ? 0.95 : 0.12}
          lineWidth={1.5} dashed dashSize={0.32} gapSize={0.18} raycast={NOOP_RAYCAST} />
      ))}
    </SlowSpin>
  );
}

/* ══ layer 2 — one project: topic nodes on a wire globe ══════════════════ */
const topicNodeRadius = (n: GraphNode) => 0.42 + Math.min(0.85, Math.sqrt(n.entity_count || 1) * 0.14);

function ProjectSphere({ graph, color, onDrill }: {
  graph: Graph; color: string;
  onDrill: (node: GraphNode, seat: THREE.Vector3) => void;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const col = neon(color);
  const pos = useMemo(() => {
    const m = new Map<string, THREE.Vector3>();
    graph.nodes.forEach((n, i) => m.set(n.resource_id, fibVec(i, Math.max(graph.nodes.length, 2), R_BIG)));
    return m;
  }, [graph]);
  const maxCount = Math.max(1, ...graph.edges.map((e) => e.count || 1));

  return (
    <SlowSpin>
      <GlobeGlow color={col} radius={R_BIG} />
      <GlobeRim color={col} radius={R_BIG} />
      <GlobeWires radius={R_BIG} />
      {graph.edges.map((e, i) => {
        const a = pos.get(e.a);
        const b = pos.get(e.b);
        if (!a || !b) return null;
        const w = (e.count || 1) / maxCount;
        return (
          <Line key={i} points={arcPoints(a, b, 1.35)} color={LINK} transparent
            opacity={0.22 + 0.5 * w} lineWidth={1 + 2.4 * w} raycast={NOOP_RAYCAST} />
        );
      })}
      {graph.nodes.map((n) => {
        const p = pos.get(n.resource_id)!;
        const r = topicNodeRadius(n);
        const hot = hover === n.resource_id;
        return (
          <group key={n.resource_id} position={p}>
            <mesh geometry={UNIT_SPHERE} scale={r}
              onClick={(e) => { e.stopPropagation(); onDrill(n, p); }}
              onPointerOver={(e) => { e.stopPropagation(); setHover(n.resource_id); document.body.style.cursor = 'pointer'; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = 'default'; }}
            >
              <meshBasicMaterial color={neon(n.color)} />
            </mesh>
            {hot && <GlobeRim color={HILITE} radius={r + 0.16} opacity={0.9} />}
            <NodeLabel y={-r - 0.5} name={n.name} sub={`${n.entity_count} entities`} />
          </group>
        );
      })}
    </SlowSpin>
  );
}

/* ══ layer 3 — topic drill-in: top-N entity constellation ════════════════ */
const entityRadius = (salience: number, maxSal: number) => 0.14 + 0.3 * Math.sqrt(salience / maxSal);

function Constellation({ items, color, links, onPick, selectedId }: {
  items: EntitySummary[]; color: string;
  links: ReturnType<typeof constellationLinks>;
  onPick: (id: string) => void; selectedId: string | null;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const col = neon(color);
  const pos = useMemo(() => {
    const m = new Map<string, THREE.Vector3>();
    items.forEach((e, i) => m.set(e.resource_id, fibVec(i, Math.max(items.length, 2), R_BIG)));
    links.peers.forEach((e, i) => m.set(e.resource_id, fibVec(i, links.peers.length, R_BIG * 0.55)));
    return m;
  }, [items, links]);
  const paths = useMemo(() => links.edges.map(({ a, b }) => ({
    a, b, points: arcPoints(pos.get(a)!, pos.get(b)!, 1.18)
  })), [links, pos]);
  const focus = hover ?? (selectedId && pos.has(selectedId) ? selectedId : null);
  const maxSal = Math.max(1, ...items.map((e) => e.salience));

  return (
    <SlowSpin speed={0.04}>
      <GlobeGlow color={col} radius={R_BIG} />
      <GlobeRim color={col} radius={R_BIG} />
      <GlobeWires radius={R_BIG} />
      {paths.map(({ a, b, points }, i) => (
        <Line key={i} points={points} color={HILITE} transparent depthWrite={false}
          opacity={!focus ? 0.4 : focus === a || focus === b ? 0.95 : 0.1}
          lineWidth={focus === a || focus === b ? 2 : 1} raycast={NOOP_RAYCAST} />
      ))}
      {[...items, ...links.peers].map((e, i) => {
        const p = pos.get(e.resource_id)!;
        const peer = i >= items.length;
        const r = peer ? 0.2 : entityRadius(e.salience ?? 0, maxSal);
        const tint = peer && e.topic_id ? neon(colorFor(e.topic_id)) : col;
        const active = hover === e.resource_id || selectedId === e.resource_id;
        return (
          <group key={e.resource_id} position={p}>
            <mesh geometry={UNIT_SPHERE} scale={r}
              onClick={(ev) => { ev.stopPropagation(); onPick(e.resource_id); }}
              onPointerOver={(ev) => { ev.stopPropagation(); setHover(e.resource_id); document.body.style.cursor = 'pointer'; }}
              onPointerOut={() => { setHover(null); document.body.style.cursor = 'default'; }}
            >
              <meshBasicMaterial color={tint} />
            </mesh>
            {active && <GlobeRim color={selectedId === e.resource_id ? HILITE : tint} radius={r + 0.12} opacity={0.95} />}
            {active && (
              <Html position={[0, r + 0.3, 0]} center zIndexRange={[30, 10]}>
                <div className="spherechip">{e.name} · {peer ? 'related entity' : `${e.salience} conn`}</div>
              </Html>
            )}
          </group>
        );
      })}
    </SlowSpin>
  );
}

/* ══ the morph ═══════════════════════════════════════════════════════════
   The POC never moves the camera on a drill-in. The clicked ball's outline
   grows into the next layer's globe while its contents fly from their seats to
   their new positions; every sibling drifts outward and fades; the target's
   wire globe and connection bundles only resolve in the last 45% of the run.
   Playing the same path backwards is the "back" transition. */
const MORPH_SECONDS = 0.9;
const MORPH_ARC_SEG = 16;      /* line segments per in-flight connection arc */
const ease = (u: number) => (u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);

interface Shell { pos: THREE.Vector3; r: number; color: string; name: string; sub: string; selected: boolean }
interface Mover { from: THREE.Vector3; to: THREE.Vector3; r0: number; r1: number; color: string; selected: boolean }
interface MorphSpec {
  id: number;
  dir: 'in' | 'out';
  color: string;                                       /* the target globe's hue */
  shells: Shell[];
  movers: Mover[];
  edges: React.MutableRefObject<[number, number][]>;   /* indices into movers; filled late is fine */
  swap: () => void;
}

function MorphRunner({ spec, onDone }: { spec: MorphSpec; onDone: () => void }) {
  const t = useRef(0);
  const done = useRef(false);
  const rims = useRef<(THREE.LineLoop | null)[]>([]);
  const labels = useRef<(THREE.Group | null)[]>([]);
  const dots = useRef<(THREE.Mesh | null)[]>([]);
  const glow = useRef<THREE.Material | null>(null);
  const rim = useRef<THREE.LineLoop | null>(null);
  const wires = useRef<THREE.Material | null>(null);
  const edgeLine = useRef<THREE.LineSegments>(null);
  const edgeCount = useRef(0);
  const { camera } = useThree();

  useEffect(() => { t.current = 0; done.current = false; }, [spec.id]);

  useFrame((_, dt) => {
    if (done.current) return;
    /* clamp dt so a suspended tab (or stepped frames) can't skip the morph */
    t.current = Math.min(1, t.current + Math.min(dt, 0.05) / MORPH_SECONDS);
    const k = ease(t.current);
    /* f = progress toward the big sphere; 'out' plays the same path backwards */
    const f = spec.dir === 'in' ? k : 1 - k;
    const late = Math.max(0, (f - 0.55) / 0.45);

    spec.shells.forEach((s, i) => {
      const scale = s.selected ? 1 - f : 1 + 0.45 * f;
      const r = s.selected ? s.r + (R_BIG - s.r) * f : s.r;
      const a = s.selected ? (1 - f * 0.85) : (1 - f);
      const o = rims.current[i];
      if (o) {
        o.position.copy(s.pos).multiplyScalar(scale);
        o.scale.setScalar(r);
        o.quaternion.copy(camera.quaternion);
        (o.material as THREE.Material).opacity = 0.38 * a;
        o.visible = a > 0.01;
      }
      const lg = labels.current[i];
      if (lg) {
        lg.position.copy(s.pos).multiplyScalar(scale).setY(s.pos.y * scale - r - 0.9);
        lg.visible = f < 0.55;
        /* labels are the first thing to go — gone well before the layout settles */
        const la = Math.max(0, Math.min(1, 1 - f * 1.8));
        lg.traverse((child) => {
          const txt = child as unknown as { fillOpacity?: number; outlineOpacity?: number };
          if (txt.fillOpacity !== undefined) { txt.fillOpacity = la; txt.outlineOpacity = 0.85 * la; }
        });
      }
    });

    spec.movers.forEach((m, i) => {
      const o = dots.current[i];
      if (!o) return;
      if (m.selected) {
        o.position.lerpVectors(m.from, m.to, f);
        o.scale.setScalar(m.r0 + (m.r1 - m.r0) * f);
        (o.material as THREE.Material).opacity = 1;
      } else {
        o.position.copy(m.from).multiplyScalar(1 + 0.45 * f);
        o.scale.setScalar(m.r0);
        (o.material as THREE.Material).opacity = 1 - f;
        o.visible = f < 0.99;
      }
    });

    if (glow.current) glow.current.opacity = late;
    if (wires.current) wires.current.opacity = late;
    if (rim.current) {
      rim.current.quaternion.copy(camera.quaternion);
      rim.current.scale.setScalar(R_BIG);
      (rim.current.material as THREE.Material).opacity = 0.2 * Math.max(late, f * 0.4);
    }

    /* connection bundles fade in over the last stretch, drawn between the dots'
       current positions so they arrive with the layout rather than after it */
    const line = edgeLine.current;
    const pairs = spec.edges.current;
    if (line) {
      if (pairs.length !== edgeCount.current) {
        edgeCount.current = pairs.length;
        line.geometry.dispose();
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(pairs.length * MORPH_ARC_SEG * 6), 3));
        line.geometry = g;
      }
      const attr = line.geometry.getAttribute('position') as THREE.BufferAttribute | undefined;
      if (attr && pairs.length && late > 0.01) {
        pairs.forEach(([a, b], i) => {
          const A = dots.current[a];
          const B = dots.current[b];
          if (!A || !B) return;
          /* the same curved sweep the settled layer draws, between in-flight dots */
          const arc = arcPoints(A.position, B.position, 1.35, MORPH_ARC_SEG);
          let w = i * MORPH_ARC_SEG * 6;
          for (let s = 0; s < MORPH_ARC_SEG; s++) {
            const p = arc[s];
            const n = arc[s + 1];
            attr.array[w++] = p.x; attr.array[w++] = p.y; attr.array[w++] = p.z;
            attr.array[w++] = n.x; attr.array[w++] = n.y; attr.array[w++] = n.z;
          }
        });
        attr.needsUpdate = true;
      }
      (line.material as THREE.Material).opacity = 0.45 * late;
      line.visible = late > 0.01;
    }

    if (t.current >= 1) {
      done.current = true;
      onDone();
    }
  });

  return (
    <SlowSpin>
      <GlobeGlow color={spec.color} radius={R_BIG} matRef={glow} />
      <GlobeRim color={spec.color} radius={R_BIG} opacity={0} lineRef={rim} />
      <GlobeWires radius={R_BIG} matRef={wires} />
      {spec.shells.map((s, i) => (
        <group key={'s' + i}>
          <lineLoop ref={(o) => { rims.current[i] = o; }} geometry={UNIT_CIRCLE} raycast={NOOP_RAYCAST}>
            <lineBasicMaterial color={s.color} transparent depthWrite={false} blending={THREE.AdditiveBlending} />
          </lineLoop>
          <group ref={(o) => { labels.current[i] = o; }}>
            <NodeLabel y={0} size={0.42} name={s.name} sub={s.sub} />
          </group>
        </group>
      ))}
      {spec.movers.map((m, i) => (
        <mesh key={'m' + i} ref={(o) => { dots.current[i] = o; }} geometry={UNIT_SPHERE} raycast={NOOP_RAYCAST}>
          <meshBasicMaterial color={m.color} transparent />
        </mesh>
      ))}
      <lineSegments ref={edgeLine} raycast={NOOP_RAYCAST}>
        <bufferGeometry />
        <lineBasicMaterial color={LINK} transparent opacity={0} depthWrite={false} blending={THREE.AdditiveBlending} />
      </lineSegments>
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

/* graph edges → index pairs into a morph's mover list (unknown endpoints dropped) */
function edgePairs(graph: Graph | null | undefined, idx: Map<string, number>): [number, number][] {
  if (!graph) return [];
  const out: [number, number][] = [];
  graph.edges.forEach((e) => {
    const a = idx.get(e.a);
    const b = idx.get(e.b);
    if (a !== undefined && b !== undefined) out.push([a, b]);
  });
  return out;
}

/* ═══ the view ═════════════════════════════════════════════════════════ */
type Level ={ kind: 'galaxy' } | { kind: 'project'; projectId: string } | { kind: 'topic'; projectId: string | null; topicId: string };

export function SphereView() {
  const { select, selectedId, topN, setTopN, projectScope, setProjectScope, autoRotate, setAutoRotate, refreshTick } = useManju();
  const [level, setLevel] = useState<Level>(
    projectScope !== 'all' ? { kind: 'project', projectId: projectScope } : { kind: 'galaxy' }
  );
  const [morph, setMorph] = useState<MorphSpec | null>(null);
  const [search, setSearch] = useState('');
  const dq = useDebounced(search, 250);
  const controlsRef = useRef<OrbitControlsImpl>(null!);
  const morphSeq = useRef(0);
  /* edges arrive with the target layer's fetch, often mid-morph — the runner
     reads this ref every frame instead of capturing an empty list at click time */
  const morphEdges = useRef<[number, number][]>([]);
  const moverIndex = useRef<Map<string, number>>(new Map());

  /* Also follow the project selector in the application header. */
  useEffect(() => {
    if (projectScope === (level.kind === 'galaxy' ? 'all' : level.projectId)) return;
    setMorph(null);
    setLevel(projectScope === 'all' ? { kind: 'galaxy' } : { kind: 'project', projectId: projectScope });
  }, [projectScope, level]);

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

  /* the drilled project's topic graph — no one-hop expansion, so the node set
     is exactly the topics counted on the galaxy ball; keyed by project id (not
     level) so it survives a topic drill-in and can power the back morph */
  const graphProjectId = level.kind === 'galaxy' ? null : level.projectId;
  const { data: projGraph } = useAsync(
    () => (graphProjectId ? api.graph({ project: graphProjectId, level: 'topic' }) : Promise.resolve(null)),
    [graphProjectId, refreshTick]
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
  const { data: entGraph } = useAsync(
    () => level.kind === 'topic' ? api.graph({ level: 'entity' }) : Promise.resolve(null),
    [level.kind, refreshTick]
  );
  const links = useMemo(() => constellationLinks(ents?.items ?? [], entGraph, selectedId), [ents, entGraph, selectedId]);

  const activeProject = level.kind === 'project' ? projects?.items.find((p) => p.resource_id === level.projectId) : null;

  /* the target layer's edges land after the click; publish them into the ref so
     the running morph can draw them as they arrive */
  useEffect(() => {
    if (!morph || !projGraph) return;
    morphEdges.current = edgePairs(projGraph, moverIndex.current);
  }, [morph, projGraph]);

  /* ── morph builders ──────────────────────────────────────────────────── */

  /* galaxy ⇄ one project. shells = every project ball; movers = every project's
     topic dots, the clicked project's flying to their seats on the big globe. */
  const buildProjectMorph = (target: ProjectSummary, dir: 'in' | 'out', swap: () => void): MorphSpec | null => {
    if (!projects || !galaxyTopics) return null;
    const centers = galaxyCenters(projects.items);
    const shells: Shell[] = [];
    const movers: Mover[] = [];
    const idx = new Map<string, number>();
    projects.items.forEach((p) => {
      const c = centers.get(p.resource_id)!;
      const R = projectRadius(p);
      const topics = galaxyTopics.get(p.resource_id) || [];
      const selected = p.resource_id === target.resource_id;
      shells.push({
        pos: c, r: R, color: neon(p.color), selected,
        name: p.icon + ' ' + p.name, sub: `${topics.length} topics · ${p.member_count} resources`
      });
      topics.forEach((t, i) => {
        if (selected) idx.set(t.resource_id, movers.length);
        movers.push({
          from: topicSeat(c, i, Math.max(topics.length, 2), R),
          to: fibVec(i, Math.max(topics.length, 2), R_BIG),
          r0: topicDotRadius(t), r1: topicNodeRadius(t), color: neon(t.color), selected
        });
      });
    });
    moverIndex.current = idx;
    /* on the way out the topic graph is already loaded — take its edges now, since
       leaving the project level clears it before the effect below could fire */
    morphEdges.current = dir === 'out' ? edgePairs(projGraph, idx) : [];
    return { id: ++morphSeq.current, dir, color: neon(target.color), shells, movers, edges: morphEdges, swap };
  };

  /* project ⇄ one topic. shells = the project's topic nodes; movers = the
     clicked topic's entities, bursting out of the node into the constellation. */
  const buildTopicMorph = (node: GraphNode, seat: THREE.Vector3, dir: 'in' | 'out', swap: () => void): MorphSpec | null => {
    if (!projGraph) return null;
    const shells: Shell[] = projGraph.nodes.map((n, i) => ({
      pos: fibVec(i, Math.max(projGraph.nodes.length, 2), R_BIG),
      r: topicNodeRadius(n), color: neon(n.color), selected: n.resource_id === node.resource_id,
      name: n.name, sub: `${n.entity_count} entities`
    }));
    const n = Math.max(2, Math.min(topN, node.entity_count || 12));
    const r0 = topicNodeRadius(node);
    const movers: Mover[] = Array.from({ length: n }, (_, i) => ({
      from: seat.clone().add(fibVec(i, n, r0 * 0.7)),
      to: fibVec(i, n, R_BIG),
      r0: 0.05, r1: 0.26, color: neon(node.color), selected: true
    }));
    moverIndex.current = new Map();
    morphEdges.current = [];
    return { id: ++morphSeq.current, dir, color: neon(node.color), shells, movers, edges: morphEdges, swap };
  };

  const run = (spec: MorphSpec | null, fallback: () => void) => {
    if (!spec) { fallback(); return; }
    spec.swap();          /* level flips now so the next layer's fetch overlaps the morph */
    setMorph(spec);
  };

  const enterProject = (p: ProjectSummary) => {
    if (morph) return;
    const swap = () => { setLevel({ kind: 'project', projectId: p.resource_id }); setProjectScope(p.resource_id); };
    run(buildProjectMorph(p, 'in', swap), swap);
  };

  const enterTopic = (n: GraphNode, seat: THREE.Vector3) => {
    if (morph) return;
    const swap = () => {
      setLevel({ kind: 'topic', projectId: level.kind === 'project' ? level.projectId : null, topicId: n.resource_id });
      setSearch('');
      select(n.resource_id);
    };
    run(buildTopicMorph(n, seat, 'in', swap), swap);
  };

  const back = () => {
    if (morph) return;
    if (level.kind === 'topic') {
      const parent = level.projectId;
      const swap = () => setLevel(parent ? { kind: 'project', projectId: parent } : { kind: 'galaxy' });
      const node = projGraph?.nodes.find((n) => n.resource_id === level.topicId);
      const seatIdx = projGraph?.nodes.findIndex((n) => n.resource_id === level.topicId) ?? -1;
      const seat = seatIdx >= 0 ? fibVec(seatIdx, Math.max(projGraph!.nodes.length, 2), R_BIG) : new THREE.Vector3();
      run(node ? buildTopicMorph(node, seat, 'out', swap) : null, swap);
    } else if (level.kind === 'project') {
      const p = activeProject;
      const swap = () => { setLevel({ kind: 'galaxy' }); setProjectScope('all'); };
      run(p ? buildProjectMorph(p, 'out', swap) : null, swap);
    }
  };

  const crumb =
    level.kind === 'galaxy' ? 'Galaxy — all projects' :
    level.kind === 'project' ? (activeProject?.name || level.projectId) :
    (topic?.name || level.topicId);

  return (
    <div className="canvashost sphereskin">
      <Canvas dpr={[1, 1.75]} gl={{ preserveDrawingBuffer: true }}
        resize={{ polyfill: ManualResizeObserver as unknown as typeof ResizeObserver }}
        camera={{ position: HOME_CAM.toArray(), fov: 46, near: 0.1, far: 300 }}>
        <color attach="background" args={[BG]} />
        <ambientLight intensity={0.7} />
        <Suspense fallback={null}>
          {morph && <MorphRunner spec={morph} onDone={() => setMorph(null)} />}
          {!morph && level.kind === 'galaxy' && projects && galaxyTopics && (
            <Galaxy projects={projects.items} topicsByProject={galaxyTopics} onEnter={enterProject} />
          )}
          {!morph && level.kind === 'project' && projGraph && (
            <ProjectSphere graph={projGraph} color={activeProject?.color || LINK} onDrill={enterTopic} />
          )}
          {!morph && level.kind === 'topic' && ents && topic && (
            <Constellation items={ents.items} color={topic.color || LINK} links={links}
              onPick={(id) => select(id)} selectedId={selectedId} />
          )}
        </Suspense>
        <OrbitControls
          ref={controlsRef} makeDefault
          enablePan screenSpacePanning enableDamping dampingFactor={0.09}
          mouseButtons={{ LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }}
          minDistance={4} maxDistance={70}
        />
        <ReadyBeacon />
        <DevExpose controlsRef={controlsRef} />
      </Canvas>

      <div className="hud tl">
        <div className="hudcard">
          <div className="htitle">🌐 Ontology Sphere</div>
          <div className="hsub">
            {level.kind === 'galaxy' && 'Each sphere is a Project; dots are its Topics. Dashed arcs join Topics shared across projects. Click a sphere to open it.'}
            {level.kind === 'project' && 'Nodes are Topics sized by entity count; arcs aggregate the entity-level connections between them. Click a topic to open its constellation.'}
            {level.kind === 'topic' && 'Outer stars are the most connected entities in this topic. Inner stars show a sample of their direct neighbors. Click a star to inspect its connections.'}
          </div>
          <div className="hsub" style={{ marginTop: 4 }}>
            Left-drag rotate · right-drag move · scroll zoom
          </div>
          <div className="sphere-crumb" style={{ marginTop: 9 }}>
            {level.kind !== 'galaxy' && <button onClick={back} disabled={!!morph}>‹ Back</button>}
            <span style={{ fontSize: 12.5, fontWeight: 700 }}>{crumb}</span>
          </div>
        </div>
      </div>

      <div className="hud tr">
        <button className="tbtn" onClick={() => setAutoRotate(!autoRotate)}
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
              {ents ? `${ents.items.length} of ${ents.total} entities · ${links.peers.length} neighbors · ${links.edges.length} connections shown` : 'loading…'}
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
