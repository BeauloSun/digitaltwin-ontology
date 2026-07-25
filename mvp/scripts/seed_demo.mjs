#!/usr/bin/env node
/* Seed the real backend with the "Mock Cement Factory" demo dataset by
   replaying the fixtures through the public modeling API (/api/v1) in
   dependency order:

     topic-templates → topics → connection-types → projects → entities → connections

   - resource_ids are preserved from the fixtures, so the frontend's Digital
     Twin scene bindings (sceneConfig.ts) keep working unchanged.
   - Idempotent: 409 resource_already_exists (and connection already_exists)
     count as success, so the script is safely re-runnable.
   - The API has no delete surface; a full reset means wiping the Docker
     volumes (docker compose -f mvp/manju_database/compose.yaml down -v).
   - Property provenance, topic sources and candidates exist only in the mock
     fixtures; they are deliberately NOT seeded (ingestion + enrichment are
     deferred backend tracks).

   Usage: node mvp/scripts/seed_demo.mjs [--api http://127.0.0.1:8000]
   (also invoked by `node mvp/start.mjs --real --seed`) */

import process from 'node:process';
import { buildSeed } from './cement_factory_fixture.mjs';

const argIndex = process.argv.indexOf('--api');
const API = (argIndex > 0 && process.argv[argIndex + 1])
  || process.env.MANJU_API_URL
  || 'http://127.0.0.1:8000';

const MEMBER_TYPE_ID = 'ct-member-of';
const stats = { created: 0, existing: 0, failed: 0 };
const failures = [];

async function call(method, path, body) {
  const res = await fetch(API + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (res.ok) return res.json();
  let error = { code: `http_${res.status}`, message: res.statusText };
  try {
    error = (await res.json()).error ?? error;
  } catch { /* non-JSON body */ }
  const err = new Error(`${method} ${path} → ${res.status} ${error.code}: ${error.message}`);
  err.code = error.code;
  throw err;
}

async function ensure(label, method, path, body) {
  try {
    await call(method, path, body);
    stats.created++;
  } catch (e) {
    if (e.code === 'resource_already_exists') {
      stats.existing++;
      return;
    }
    stats.failed++;
    failures.push(`${label}: ${e.message}`);
  }
}

async function mapLimit(items, limit, fn) {
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (next < items.length) await fn(items[next++]);
  }));
}

/* ---- derive template schemas from the entities that use them ---- */

function templateFor(topic, entities) {
  const props = new Map();
  for (const entity of entities) {
    if (entity.topic_id !== topic.resource_id) continue;
    for (const p of entity.properties ?? []) {
      const kind = typeof p.value === 'number' ? 'decimal'
        : typeof p.value === 'boolean' ? 'boolean' : 'text';
      const seen = props.get(p.key);
      /* a key that is numeric in one row and text in another stays text */
      if (!seen) props.set(p.key, { key: p.key, label: p.label || p.key, kind });
      else if (seen.kind !== kind) seen.kind = 'text';
    }
  }
  if (!props.size) props.set('name', { key: 'name', label: 'Name', kind: 'text' });
  return {
    resource_id: `tpl-${topic.resource_id}`,
    name: `${topic.name} Template`,
    description: `Version-one SQL template for ${topic.name}. ${topic.description}`,
    properties: [...props.values()].map((p) => ({ ...p, required: false }))
  };
}

const coerce = (value, kind) => {
  if (value == null) return null;
  if (kind === 'decimal') {
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }
  if (kind === 'boolean') return Boolean(value);
  return String(value);
};

async function main() {
  const started = Date.now();
  const seed = buildSeed();
  console.log(`Seeding "${seed.org.name}" into ${API} …`);

  const health = await call('GET', '/health').catch(() => null);
  if (!health || health.status !== 'ok') {
    console.error(`Backend at ${API} is not healthy — start it first (node mvp/start.mjs --real).`);
    process.exit(1);
  }

  /* 1. topic templates */
  const templates = seed.topics.map((t) => templateFor(t, seed.entities));
  for (const template of templates) {
    await ensure(`template ${template.resource_id}`, 'POST', '/api/v1/topic-templates', template);
  }

  /* 2. topics */
  for (const topic of seed.topics) {
    await ensure(`topic ${topic.resource_id}`, 'POST', '/api/v1/topics', {
      resource_id: topic.resource_id,
      name: topic.name,
      description: topic.description,
      template_ref: { resource_id: `tpl-${topic.resource_id}`, version: 1 }
    });
  }

  /* 3. connection types (governed structure keys) */
  const businessTypes = [...new Set(
    seed.connections.map((c) => c.connection_type).filter((t) => t !== 'connected_to_project')
  )];
  for (const type of businessTypes) {
    await ensure(`connection-type ${type}`, 'POST', '/api/v1/connection-types', {
      resource_id: `ct-${type.replace(/_/g, '-')}`,
      name: type,
      description: `Business connection: ${type.replace(/_/g, ' ')}.`,
      structure_key: 'directed_entity_to_entity'
    });
  }
  await ensure('connection-type member-of', 'POST', '/api/v1/connection-types', {
    resource_id: MEMBER_TYPE_ID,
    name: 'member of',
    description: 'Project membership: this Domain participates in the Project.',
    structure_key: 'directed_entity_to_project'
  });

  /* 4. projects */
  for (const project of seed.projects) {
    await ensure(`project ${project.resource_id}`, 'POST', '/api/v1/projects', {
      resource_id: project.resource_id,
      name: project.name,
      description: project.description
    });
  }

  /* 5. entities (batched; property values coerced to the template's kinds) */
  const templateKinds = new Map(templates.map((t) => [
    t.resource_id, new Map(t.properties.map((p) => [p.key, p.kind]))
  ]));
  let entityCount = 0;
  await mapLimit(seed.entities, 4, async (entity) => {
    const kinds = templateKinds.get(`tpl-${entity.topic_id}`) ?? new Map();
    const property_values = {};
    for (const p of entity.properties ?? []) {
      property_values[p.key] = coerce(p.value, kinds.get(p.key) ?? 'text');
    }
    await ensure(`entity ${entity.resource_id}`, 'POST', '/api/v1/entities', {
      resource_id: entity.resource_id,
      name: entity.name,
      description: entity.description ?? '',
      topic_resource_id: entity.topic_id,
      property_values
    });
    if (++entityCount % 25 === 0) console.log(`  entities: ${entityCount}/${seed.entities.length}`);
  });

  /* 6. connections (business + membership) */
  const connectionKeys = seed.connections.map((c) => c.connection_type === 'connected_to_project'
    ? { source_resource_id: c.source, connection_type_resource_id: MEMBER_TYPE_ID, target_resource_id: c.target }
    : { source_resource_id: c.source, connection_type_resource_id: `ct-${c.connection_type.replace(/_/g, '-')}`, target_resource_id: c.target });
  let connCount = 0;
  await mapLimit(connectionKeys, 4, async (key) => {
    try {
      const res = await call('POST', '/api/v1/connections', key);
      if (res.status === 'created') stats.created++;
      else stats.existing++;
    } catch (e) {
      stats.failed++;
      failures.push(`connection ${key.source_resource_id}→${key.target_resource_id}: ${e.message}`);
    }
    if (++connCount % 50 === 0) console.log(`  connections: ${connCount}/${connectionKeys.length}`);
  });

  /* summary + quick verification reads */
  const seconds = ((Date.now() - started) / 1000).toFixed(1);
  console.log(`\nDone in ${seconds}s — created ${stats.created}, already existed ${stats.existing}, failed ${stats.failed}`);
  for (const f of failures.slice(0, 12)) console.log(`  ✗ ${f}`);
  if (failures.length > 12) console.log(`  … and ${failures.length - 12} more`);

  for (const type of ['project', 'topic', 'entity', 'connection_type']) {
    let count = 0;
    let cursor;
    do {
      const page = await call('GET', `/api/v1/resources?resource_type=${type}&limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`);
      count += page.items.length;
      cursor = page.next_cursor;
    } while (cursor);
    console.log(`  ${type}: ${count}`);
  }
  process.exit(stats.failed ? 1 : 0);
}

main().catch((e) => {
  console.error(`seed_demo failed: ${e.message}`);
  process.exit(1);
});
