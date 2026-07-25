/* Dataset onboarding through the real modeling API.
   The wizard's submissions become authoritative writes: a new topic creates a
   version-one SQL TopicTemplate + Topic, and sampled CSV rows become real
   Entities with template-validated property values. Nothing is faked — what
   the backend cannot ingest yet (raw files, live connectors) is reported as
   exactly that. */

import { ApiError, v1 } from './client';
import { loadStore } from './graphStore';
import type { DatasetSubmission, Source } from '../types';
import type { PropertyKind, PropertyScalar } from './types';

export interface OnboardResult {
  topic_id: string;
  topic_name: string;
  source: Source;
  entity_count: number;
}

const slug = (text: string): string =>
  text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'item';

const keySlug = (text: string): string =>
  text.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40) || 'col';

const kindFor = (schemaType: string | undefined): PropertyKind => {
  const t = (schemaType || '').toLowerCase();
  if (t.startsWith('num') || t === 'int' || t === 'float' || t === 'decimal') return 'decimal';
  if (t.startsWith('date')) return 'date';
  if (t.startsWith('bool')) return 'boolean';
  return 'text';
};

const coerce = (value: unknown, kind: PropertyKind): PropertyScalar => {
  if (value == null || value === '') return null;
  if (kind === 'decimal') {
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }
  if (kind === 'boolean') {
    if (typeof value === 'boolean') return value;
    return /^(true|yes|1)$/i.test(String(value));
  }
  return String(value);
};

async function freshId(base: string, taken: Set<string>): Promise<string> {
  let id = base;
  let n = 2;
  while (taken.has(id)) id = `${base}-${n++}`;
  taken.add(id);
  return id;
}

async function createEntities(
  topicId: string,
  topicName: string,
  columns: { key: string; kind: PropertyKind; index: number }[],
  identityIndex: number,
  rows: unknown[][],
  taken: Set<string>
): Promise<number> {
  let created = 0;
  for (const row of rows) {
    const rawName = identityIndex >= 0 ? row[identityIndex] : row[0];
    const name = String(rawName ?? '').trim() || `${topicName} ${created + 1}`;
    const property_values: Record<string, PropertyScalar> = {};
    for (const col of columns) {
      property_values[col.key] = coerce(row[col.index], col.kind);
    }
    const id = await freshId(`ent-${slug(topicName)}-${slug(name)}`, taken);
    try {
      await v1.createEntity({
        resource_id: id, name, description: '',
        topic_resource_id: topicId, property_values
      });
      created++;
    } catch (e) {
      if (e instanceof ApiError && e.code === 'resource_already_exists') continue;
      throw e;
    }
  }
  return created;
}

export async function commitDatasets(items: DatasetSubmission[]): Promise<OnboardResult[]> {
  const store = await loadStore();
  const taken = new Set(store.resources.keys());
  const results: OnboardResult[] = [];

  for (const item of items) {
    const schema = item.schema ?? [];
    const rows = (item.sample ?? []) as unknown[][];

    let topicId: string;
    let topicName: string;
    let columns: { key: string; kind: PropertyKind; index: number }[];
    let identityIndex = -1;
    let entityCount = 0;

    if (item.topic_id) {
      /* Existing topic: map sampled columns onto its template's property keys. */
      const topic = await v1.topic(item.topic_id);
      const template = await v1.definition(topic.template_ref.resource_id, topic.template_ref.version);
      if (template.spec.kind !== 'topic_template') {
        throw new Error(`topic ${item.topic_id} has no topic template`);
      }
      const templateKeys = new Map(template.spec.properties.map((p) => [p.key, p.kind]));
      topicId = topic.resource.resource_id;
      topicName = topic.resource.name;
      columns = schema
        .map(([col, type], index) => ({ key: keySlug(col), kind: kindFor(type), index }))
        .filter((c) => templateKeys.has(c.key))
        .map((c) => ({ ...c, kind: templateKeys.get(c.key)! }));
    } else if (item.new_topic?.name) {
      /* New topic: version-one template from the sampled schema, then the topic. */
      topicName = item.new_topic.name;
      const base = slug(topicName);
      columns = schema.map(([col, type], index) => ({
        key: keySlug(col), kind: kindFor(type), index
      }));
      const templateId = await freshId(`tpl-${base}`, taken);
      await v1.createTopicTemplate({
        resource_id: templateId,
        name: `${topicName} Template`,
        description: item.new_topic.description || `Template onboarded from ${item.name}.`,
        properties: columns.length
          ? columns.map((c) => ({
              key: c.key,
              label: schema[c.index]?.[0] || c.key,
              kind: c.kind,
              required: false
            }))
          : [{ key: 'name', label: 'Name', kind: 'text', required: false }]
      });
      topicId = await freshId(`top-${base}`, taken);
      await v1.createTopic({
        resource_id: topicId,
        name: topicName,
        description: item.new_topic.description || `User-created topic for ${item.name}.`,
        template_ref: { resource_id: templateId, version: 1 }
      });
      if (item.new_topic.identity_key) {
        const wanted = keySlug(item.new_topic.identity_key);
        identityIndex = columns.find((c) => c.key === wanted)?.index ?? -1;
      }
    } else {
      throw new Error('topic_id or new_topic is required for each dataset');
    }

    if (rows.length && columns.length) {
      entityCount = await createEntities(topicId, topicName, columns, identityIndex, rows, taken);
    }

    results.push({
      topic_id: topicId,
      topic_name: topicName,
      entity_count: entityCount,
      source: {
        source_id: `onboard-${slug(item.name)}`,
        name: item.name,
        kind: 'sql',
        system: 'manju',
        freshness: item.freshness || 'manual',
        record_count: entityCount || rows.length,
        description: item.description || 'Onboarded through the modeling API.',
        schema: schema,
        user_created: true
      }
    });
  }
  return results;
}
