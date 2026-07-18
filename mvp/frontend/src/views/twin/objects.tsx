import { useMemo, useRef } from 'react';
import * as THREE from 'three';
import { useGLTF } from '@react-three/drei';
import { useFrame } from '@react-three/fiber';
import type { TwinItem } from './sceneConfig';

/* ── GLB with normalization ─────────────────────────────────────────────
   Downloaded models come in wildly different native units. We clone the
   cached scene, then scale so the largest dimension equals item.size and
   snap the base to the ground plane — placement in sceneConfig stays in
   plain meters regardless of the source asset. */
/* bump when public/models content changes — busts stale browser caches */
export const MODEL_VERSION = 'v4';
export const modelUrl = (p: string) => `${p}?${MODEL_VERSION}`;

export function GlbObject({ item }: { item: TwinItem }) {
  const { scene } = useGLTF(modelUrl(item.model!));
  const object = useMemo(() => {
    const clone = scene.clone(true);
    const box = new THREE.Box3().setFromObject(clone);
    const dim = new THREE.Vector3();
    box.getSize(dim);
    const maxDim = Math.max(dim.x, dim.y, dim.z) || 1;
    const s = (item.size || 10) / maxDim;
    const center = new THREE.Vector3();
    box.getCenter(center);
    const wrapper = new THREE.Group();
    /* recenter horizontally, rest base on y=0, then scale */
    clone.position.set(-center.x, -box.min.y, -center.z);
    wrapper.add(clone);
    wrapper.scale.setScalar(s);
    wrapper.traverse((o) => {
      if ((o as THREE.Mesh).isMesh) {
        o.castShadow = true;
        o.receiveShadow = true;
      }
    });
    return wrapper;
  }, [scene, item.size]);
  return <primitive object={object} />;
}

/* ── procedural pieces ─────────────────────────────────────────────────── */

export function Silo({ item }: { item: TwinItem }) {
  const [r, h] = [(item.dims?.[0] || 7) / 2, item.dims?.[1] || 22];
  const color = item.color || '#c8cdd4';
  return (
    <group>
      <mesh position={[0, h / 2, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[r, r, h, 24]} />
        <meshStandardMaterial color={color} roughness={0.6} metalness={0.15} />
      </mesh>
      <mesh position={[0, h + r * 0.36, 0]} castShadow>
        <coneGeometry args={[r * 1.02, r * 0.8, 24]} />
        <meshStandardMaterial color="#9aa3ad" roughness={0.55} metalness={0.2} />
      </mesh>
      <mesh position={[r * 0.8, h * 0.5, r * 0.8]} castShadow>
        <boxGeometry args={[0.6, h, 0.6]} />
        <meshStandardMaterial color="#7b8591" roughness={0.7} />
      </mesh>
    </group>
  );
}

/* twin-cylinder cement silo battery with top gallery (SILO-B centerpiece) */
export function SiloBank({ item }: { item: TwinItem }) {
  const h = item.dims?.[1] || 26;
  const r = (item.dims?.[0] || 8) / 2;
  return (
    <group>
      {[-1.1, 1.1].map((f, i) => (
        <mesh key={i} position={[f * r, h / 2, 0]} castShadow receiveShadow>
          <cylinderGeometry args={[r, r, h, 28]} />
          <meshStandardMaterial color="#d3d8de" roughness={0.55} metalness={0.15} />
        </mesh>
      ))}
      {/* top gallery spanning both cylinders */}
      <mesh position={[0, h + 1.2, 0]} castShadow>
        <boxGeometry args={[r * 4.6, 2.4, r * 1.4]} />
        <meshStandardMaterial color="#8b95a3" roughness={0.6} />
      </mesh>
      {/* stair tower */}
      <mesh position={[r * 2.6, h / 2 + 0.6, 0]} castShadow>
        <boxGeometry args={[1.4, h + 1.2, 1.4]} />
        <meshStandardMaterial color="#7b8591" roughness={0.7} />
      </mesh>
      {/* discharge cones */}
      {[-1.1, 1.1].map((f, i) => (
        <mesh key={'c' + i} position={[f * r, h + 2.4 + r * 0.3, 0]} castShadow>
          <coneGeometry args={[r * 0.95, r * 0.75, 28]} />
          <meshStandardMaterial color="#9aa3ad" roughness={0.55} />
        </mesh>
      ))}
    </group>
  );
}

/* procedural rotary kiln: inclined tube on piers, riding rings, firing hood.
   (The downloaded "rotary kiln" GLB turned out to be a brick construction kit.) */
export function Kiln({ item }: { item: TwinItem }) {
  const L = item.size || 38;
  const R = L * 0.055;
  const incline = 0.045;
  return (
    <group rotation={[0, 0, incline]}>
      {/* main shell (feed end, west) */}
      <mesh position={[-L * 0.14, R + 1.6, 0]} rotation={[0, 0, Math.PI / 2]} castShadow receiveShadow>
        <cylinderGeometry args={[R, R, L * 0.72, 20]} />
        <meshStandardMaterial color="#97a2ad" roughness={0.45} metalness={0.35} />
      </mesh>
      {/* hot zone near the firing hood (east) */}
      <mesh position={[L * 0.29, R + 1.6, 0]} rotation={[0, 0, Math.PI / 2]} castShadow receiveShadow>
        <cylinderGeometry args={[R, R, L * 0.14, 20]} />
        <meshStandardMaterial color="#8d6e63" emissive="#b45309" emissiveIntensity={0.55} roughness={0.5} metalness={0.3} />
      </mesh>
      {/* riding rings */}
      {[-0.3, 0, 0.22].map((f, i) => (
        <mesh key={i} position={[L * f, R + 1.6, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[R * 1.18, R * 1.18, R * 0.5, 20]} />
          <meshStandardMaterial color="#5f6b76" roughness={0.4} metalness={0.5} />
        </mesh>
      ))}
      {/* support piers */}
      {[-0.3, 0, 0.22].map((f, i) => (
        <mesh key={'p' + i} position={[L * f, (R + 1.6) / 2 - 0.2, 0]} castShadow receiveShadow>
          <boxGeometry args={[R * 1.6, R + 1.2, R * 2.6]} />
          <meshStandardMaterial color="#aeb6bf" roughness={0.75} />
        </mesh>
      ))}
      {/* firing hood (east end) */}
      <mesh position={[L * 0.4, R + 1.4, 0]} castShadow receiveShadow>
        <boxGeometry args={[R * 2.6, R * 3.4, R * 3]} />
        <meshStandardMaterial color="#7b8591" roughness={0.6} metalness={0.25} />
      </mesh>
      {/* feed chute (west end, from preheater) */}
      <mesh position={[-L * 0.44, R + 2.6, 0]} rotation={[0, 0, -0.5]} castShadow>
        <boxGeometry args={[R * 1.4, R * 3.6, R * 1.4]} />
        <meshStandardMaterial color="#aeb6bf" roughness={0.7} />
      </mesh>
    </group>
  );
}

export function Chimney({ item }: { item: TwinItem }) {
  const h = item.size || 26;
  return (
    <group>
      <mesh position={[0, h / 2, 0]} castShadow>
        <cylinderGeometry args={[h * 0.045, h * 0.075, h, 18]} />
        <meshStandardMaterial color="#d8dade" roughness={0.6} />
      </mesh>
      <mesh position={[0, h * 0.88, 0]}>
        <cylinderGeometry args={[h * 0.052, h * 0.052, h * 0.1, 18]} />
        <meshStandardMaterial color="#d97706" roughness={0.5} />
      </mesh>
    </group>
  );
}

/* preheater: stacked shrinking boxes on a frame — the cyclone tower */
export function Tower({ item }: { item: TwinItem }) {
  const w = item.size || 13;
  const levels = 5;
  return (
    <group>
      {[...Array(levels)].map((_, i) => {
        const lw = w * (1 - i * 0.1);
        const lh = w * 0.62;
        return (
          <mesh key={i} position={[0, lh * (i + 0.5), 0]} castShadow receiveShadow>
            <boxGeometry args={[lw, lh * 0.92, lw]} />
            <meshStandardMaterial color={i % 2 ? '#aeb6bf' : '#c2c9d1'} roughness={0.65} metalness={0.1} />
          </mesh>
        );
      })}
      <mesh position={[0, w * 0.62 * levels + w * 0.3, 0]} castShadow>
        <cylinderGeometry args={[w * 0.1, w * 0.1, w * 0.6, 12]} />
        <meshStandardMaterial color="#8b95a3" roughness={0.6} />
      </mesh>
    </group>
  );
}

export function Cooler({ item }: { item: TwinItem }) {
  const [w, h, d] = item.dims || [22, 6, 12];
  return (
    <group>
      <mesh position={[0, h / 2, 0]} castShadow receiveShadow>
        <boxGeometry args={[w, h, d]} />
        <meshStandardMaterial color="#a7b0ba" roughness={0.65} metalness={0.12} />
      </mesh>
      {[...Array(4)].map((_, i) => (
        <mesh key={i} position={[-w / 2 + (i + 0.5) * (w / 4), h + 0.9, 0]} castShadow>
          <boxGeometry args={[w / 4 - 1, 1.8, d * 0.6]} />
          <meshStandardMaterial color="#8b95a3" roughness={0.6} />
        </mesh>
      ))}
    </group>
  );
}

export function Crusher({ item }: { item: TwinItem }) {
  const s = item.size || 14;
  return (
    <group>
      <mesh position={[0, s * 0.25, 0]} castShadow receiveShadow>
        <boxGeometry args={[s, s * 0.5, s * 0.75]} />
        <meshStandardMaterial color="#9aa3ad" roughness={0.7} />
      </mesh>
      <mesh position={[0, s * 0.62, 0]} castShadow>
        <cylinderGeometry args={[s * 0.3, s * 0.42, s * 0.35, 4]} />
        <meshStandardMaterial color="#d97706" roughness={0.6} />
      </mesh>
      <mesh position={[s * 0.42, s * 0.16, s * 0.3]} castShadow>
        <boxGeometry args={[s * 0.25, s * 0.32, s * 0.2]} />
        <meshStandardMaterial color="#7b8591" roughness={0.7} />
      </mesh>
    </group>
  );
}

/* IoT mast: pole + equipment box + self-pulsing beacon light */
export function Mast({ item }: { item: TwinItem }) {
  const h = item.size || 6;
  const mat = useRef<THREE.MeshStandardMaterial>(null);
  const phase = (item.pos[0] * 7.3 + item.pos[2] * 3.1) % Math.PI;
  useFrame(({ clock }) => {
    if (mat.current) mat.current.emissiveIntensity = 1.3 + Math.sin(clock.elapsedTime * 2.6 + phase) * 1.1;
  });
  return (
    <group>
      <mesh position={[0, h / 2, 0]} castShadow>
        <cylinderGeometry args={[0.12, 0.16, h, 8]} />
        <meshStandardMaterial color="#5f6b76" roughness={0.5} metalness={0.4} />
      </mesh>
      <mesh position={[0, h * 0.72, 0.22]} castShadow>
        <boxGeometry args={[0.7, 0.9, 0.4]} />
        <meshStandardMaterial color="#e8ebee" roughness={0.5} />
      </mesh>
      <mesh position={[0, h + 0.25, 0]}>
        <sphereGeometry args={[0.32, 12, 12]} />
        <meshStandardMaterial ref={mat} color="#0d9488" emissive="#14b8a6" emissiveIntensity={1.3} toneMapped={false} />
      </mesh>
    </group>
  );
}

/* ── evening lighting: street lamps + floodlight masts ──────────────────
   Pole visuals are always in the scene (a factory has them in daylight too);
   the warm point lights + glowing heads switch on only in dark mode. */
const STREET_LAMPS: [number, number][] = [
  [-104, 38.5], [-52, 38.5], [0, 38.5], [52, 38.5], [110, 38.5], [168, 38.5],
  [66, 62], [34, 52]
];
const FLOOD_MASTS: [number, number][] = [
  [-148, -70],   /* quarry */
  [-20, -62],    /* preheater / kiln feed */
  [10, -28],     /* pyro line apron */
  [96, -30],     /* mills */
  [150, -42],    /* silo battery */
  [192, -14],    /* packing */
  [224, 8],      /* warehouse dock */
  [-42, 50]      /* campus green */
];

function LampHead({ lit, size = [1.4, 0.35, 0.6] as [number, number, number] }: { lit: boolean; size?: [number, number, number] }) {
  return (
    <mesh castShadow={false}>
      <boxGeometry args={size} />
      {lit
        ? <meshStandardMaterial color="#fff3dc" emissive="#ffd9a0" emissiveIntensity={2.6} toneMapped={false} />
        : <meshStandardMaterial color="#aeb6bf" roughness={0.6} metalness={0.3} />}
    </mesh>
  );
}

function StreetLamp({ x, z, lit }: { x: number; z: number; lit: boolean }) {
  const h = 9;
  return (
    <group position={[x, 0, z]}>
      <mesh position={[0, h / 2, 0]} castShadow>
        <cylinderGeometry args={[0.12, 0.17, h, 8]} />
        <meshStandardMaterial color="#4c5662" roughness={0.6} metalness={0.35} />
      </mesh>
      <group position={[0, h, -0.9]}><LampHead lit={lit} /></group>
      {lit && <pointLight position={[0, h - 0.4, -0.9]} color="#ffcf8a" intensity={1100} distance={58} decay={1.8} />}
    </group>
  );
}

function FloodMast({ x, z, lit }: { x: number; z: number; lit: boolean }) {
  const h = 14;
  return (
    <group position={[x, 0, z]}>
      <mesh position={[0, h / 2, 0]} castShadow>
        <cylinderGeometry args={[0.2, 0.3, h, 8]} />
        <meshStandardMaterial color="#5f6b76" roughness={0.6} metalness={0.35} />
      </mesh>
      <mesh position={[0, h + 0.2, 0]} castShadow={false}>
        <boxGeometry args={[2.6, 0.25, 0.5]} />
        <meshStandardMaterial color="#5f6b76" roughness={0.6} />
      </mesh>
      <group position={[-0.8, h + 0.55, 0]}><LampHead lit={lit} size={[1.1, 0.5, 0.9]} /></group>
      <group position={[0.8, h + 0.55, 0]}><LampHead lit={lit} size={[1.1, 0.5, 0.9]} /></group>
      {lit && <pointLight position={[0, h - 0.8, 0]} color="#ffdba6" intensity={2600} distance={95} decay={1.8} />}
    </group>
  );
}

export function EveningLights({ lit }: { lit: boolean }) {
  return (
    <group>
      {STREET_LAMPS.map(([x, z], i) => <StreetLamp key={'s' + i} x={x} z={z} lit={lit} />)}
      {FLOOD_MASTS.map(([x, z], i) => <FloodMast key={'f' + i} x={x} z={z} lit={lit} />)}
    </group>
  );
}

export function Tree({ item }: { item: TwinItem }) {
  const s = item.size || 5;
  return (
    <group>
      <mesh position={[0, s * 0.18, 0]} castShadow>
        <cylinderGeometry args={[s * 0.05, s * 0.07, s * 0.36, 8]} />
        <meshStandardMaterial color="#7d6752" roughness={0.9} />
      </mesh>
      <mesh position={[0, s * 0.6, 0]} castShadow>
        <coneGeometry args={[s * 0.3, s * 0.85, 10]} />
        <meshStandardMaterial color="#6f8f5f" roughness={0.85} />
      </mesh>
    </group>
  );
}

export function Rock({ item }: { item: TwinItem }) {
  const s = item.size || 7;
  const seed = Math.abs(item.pos[0] * 13.7 + item.pos[2] * 7.1);
  return (
    <group rotation={[0, seed % 3.1, 0]}>
      {/* a pile of squashed irregular boulders, not one platonic solid */}
      {[[0, 0, 0, 1], [s * 0.32, 0, s * 0.2, 0.6], [-s * 0.28, 0, s * 0.26, 0.45]].map(([x, , z, f], i) => (
        <mesh key={i} position={[x, s * 0.16 * f, z]} rotation={[(seed + i) % 1.2, (seed * (i + 1)) % 3, 0]}
          scale={[1, 0.55, 0.85]} castShadow receiveShadow>
          <dodecahedronGeometry args={[s * 0.42 * f, 0]} />
          <meshStandardMaterial color={i % 2 ? '#9d9077' : '#a89a80'} roughness={0.95} flatShading />
        </mesh>
      ))}
    </group>
  );
}

/* preload the GLBs so first paint doesn't pop */
[
  '/models/excavator.glb', '/models/forklift.glb', '/models/truck.glb',
  '/models/k-block-office.glb', '/models/k-millhall.glb', '/models/k-packhouse.glb', '/models/k-warehouse.glb',
  '/models/k-house-chimney.glb', '/models/k-lab.glb', '/models/k-shed.glb', '/models/k-workshop.glb',
  '/models/k-storehouse.glb', '/models/k-substation.glb',
  '/models/k-chimney.glb', '/models/k-tank.glb',
  '/models/k-machine.glb', '/models/k-machine-window.glb', '/models/k-robot-arm.glb',
  '/models/k-conveyor-long.glb', '/models/k-conveyor.glb',
  '/models/k-crane.glb', '/models/k-box-large.glb', '/models/k-box-long.glb', '/models/k-box-wide.glb',
  '/models/car-1.glb', '/models/car-2.glb', '/models/car-suv.glb', '/models/car-taxi.glb',
  '/models/car-cop.glb', '/models/car-sport1.glb', '/models/car-sport2.glb'
].forEach((u) => useGLTF.preload(modelUrl(u)));
