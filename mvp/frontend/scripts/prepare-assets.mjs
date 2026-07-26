/* Manju asset pipeline: download/ (raw packs, git-ignored) → public/models/ (optimized, git-ignored).
   - Hero GLBs (Sketchfab-sourced): dedup + prune + weld + texture compress (webp, ≤1024px).
   - Kenney kit pieces (CC0): copied as-is (already tiny).
   - Quaternius cars (CC0, OBJ): converted to GLB.
   Failures fall back to a straight copy so one bad asset never blocks the build. */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, prune, weld, textureCompress, quantize, simplify } from '@gltf-transform/functions';
import { MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';

const require = createRequire(import.meta.url);
const obj2gltf = require('obj2gltf');

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DL = path.join(ROOT, 'download');
const OUT = path.join(ROOT, 'public', 'models');
fs.mkdirSync(OUT, { recursive: true });

const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);

/* [src, dst, decimate?] — decimate applies mesh simplification for very heavy geometry.
   Dropped after visual review: rotary_kiln_lowpoly (a mislabeled brick kit),
   cement_storage_tank (photogrammetry scan with baked ground), corperate_office
   (out-of-place glass skyscraper), quarry_conveyor_system_kit (unassembled parts
   sprue) — those roles are procedural or Kenney pieces instead. */
const HEROES = [
  ['excavator.glb', 'excavator.glb', true],
  ['forklift_with_rig.glb', 'forklift.glb', false],
  ['volvo truck.glb', 'truck.glb', false]
];

const KENNEY_CITY = { dir: 'kenney_city-kit-industrial_1.0/Models/GLB format', files: {
  'building-a.glb': 'k-block-office.glb',
  'building-d.glb': 'k-substation.glb',
  'building-e.glb': 'k-millhall.glb',
  'building-g.glb': 'k-packhouse.glb',
  'building-h.glb': 'k-warehouse.glb',
  'building-m.glb': 'k-house-chimney.glb',
  'building-n.glb': 'k-lab.glb',
  'building-q.glb': 'k-storehouse.glb',
  'building-s.glb': 'k-shed.glb',
  'building-t.glb': 'k-workshop.glb',
  'chimney-large.glb': 'k-chimney.glb',
  'detail-tank.glb': 'k-tank.glb'
} };

const KENNEY_FACTORY = { dir: 'kenney_factory-kit_3.0/Models/GLB format', files: {
  'machine.glb': 'k-machine.glb',
  'machine-window.glb': 'k-machine-window.glb',
  'robot-arm-a.glb': 'k-robot-arm.glb',
  'conveyor-long.glb': 'k-conveyor-long.glb',
  'conveyor.glb': 'k-conveyor.glb',
  'crane.glb': 'k-crane.glb',
  'box-large.glb': 'k-box-large.glb',
  'box-long.glb': 'k-box-long.glb',
  'box-wide.glb': 'k-box-wide.glb'
} };

const CARS = { dir: 'car pack/OBJ', files: {
  'NormalCar1.obj': 'car-1.glb',
  'NormalCar2.obj': 'car-2.glb',
  'SUV.obj': 'car-suv.glb',
  'Taxi.obj': 'car-taxi.glb',
  'Cop.obj': 'car-cop.glb',
  'SportsCar.obj': 'car-sport1.glb',
  'SportsCar2.obj': 'car-sport2.glb'
} };

const mb = (p) => (fs.statSync(p).size / 1024 / 1024).toFixed(2) + ' MB';

async function optimizeGlb(inPath, outPath, decimate) {
  try {
    const doc = await io.read(inPath);
    const steps = [dedup(), prune(), weld()];
    if (decimate) {
      await MeshoptSimplifier.ready;
      steps.push(simplify({ simplifier: MeshoptSimplifier, ratio: 0.4, error: 0.001 }));
    }
    steps.push(textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [1024, 1024] }), quantize());
    await doc.transform(...steps);
    await io.write(outPath, doc);
    console.log(`  ✓ ${path.basename(inPath)}  ${mb(inPath)} → ${mb(outPath)}`);
  } catch (e) {
    fs.copyFileSync(inPath, outPath);
    console.warn(`  ⚠ ${path.basename(inPath)} optimization failed (${e.message}) — copied as-is (${mb(outPath)})`);
  }
}

console.log('Hero models (optimize):');
for (const [src, dst, decimate] of HEROES) {
  const inPath = path.join(DL, src);
  if (!fs.existsSync(inPath)) { console.warn(`  ✗ missing ${src}`); continue; }
  await optimizeGlb(inPath, path.join(OUT, dst), !!decimate);
}

console.log('Kenney kits (embed textures):');
for (const pack of [KENNEY_CITY, KENNEY_FACTORY]) {
  for (const [src, dst] of Object.entries(pack.files)) {
    const inPath = path.join(DL, pack.dir, src);
    const outPath = path.join(OUT, dst);
    if (!fs.existsSync(inPath)) { console.warn(`  ✗ missing ${pack.dir}/${src}`); continue; }
    try {
      /* Kenney GLBs reference ../Textures/colormap.png externally — a read→write
         round-trip through gltf-transform embeds the texture into the GLB. */
      const doc = await io.read(inPath);
      await io.write(outPath, doc);
      console.log(`  ✓ ${src} → ${dst} (${mb(outPath)})`);
    } catch (e) {
      fs.copyFileSync(inPath, outPath);
      console.warn(`  ⚠ ${src} embed failed (${e.message}) — copied as-is`);
    }
  }
}

console.log('Quaternius cars (OBJ → GLB):');
for (const [src, dst] of Object.entries(CARS.files)) {
  const inPath = path.join(DL, CARS.dir, src);
  if (!fs.existsSync(inPath)) { console.warn(`  ✗ missing ${src}`); continue; }
  try {
    const glb = await obj2gltf(inPath, { binary: true });
    fs.writeFileSync(path.join(OUT, dst), glb);
    console.log(`  ✓ ${src} → ${dst} (${mb(path.join(OUT, dst))})`);
  } catch (e) {
    console.warn(`  ⚠ ${src} conversion failed: ${e.message}`);
  }
}

/* company logo: asset/company_logo.png → trimmed square → public/ (favicon + topbar) */
const LOGO_SRC = path.join(ROOT, 'asset', 'company_logo.png');
if (fs.existsSync(LOGO_SRC)) {
  try {
    const meta = await sharp(LOGO_SRC).metadata();
    await sharp(LOGO_SRC)
      .trim({ threshold: 25 })
      .resize(512, 512, { fit: 'contain', background: { r: 0, g: 0, b: 0, alpha: 0 } })
      .png()
      .toFile(path.join(ROOT, 'public', 'company_logo.png'));
    console.log(`Logo: asset/company_logo.png (${meta.width}×${meta.height}, alpha=${meta.hasAlpha}) → public/company_logo.png (512² trimmed)`);
  } catch (e) {
    console.warn(`  ⚠ logo processing failed: ${e.message}`);
  }
} else {
  console.warn('  ✗ asset/company_logo.png not found — skipping logo');
}

console.log('Done → public/models/');
