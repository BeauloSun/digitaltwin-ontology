/* Manju mock backend — throwaway Express server implementing the contract in openapi.yaml.
   State: seeded from seed.js, persisted to fixtures/state.json on every mutation so wizard
   commits and confirmed candidates survive restarts. `npm run reset` returns to seed. */

import express from 'express';
import cors from 'cors';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildSeed } from './seed.js';

const DIR = path.dirname(fileURLToPath(import.meta.url));
const STATE_PATH = path.join(DIR, 'fixtures', 'state.json');
const PORT = process.env.PORT || 4000;

/* ------------------------------- state -------------------------------- */
let state;
if (fs.existsSync(STATE_PATH)) {
  state = JSON.parse(fs.readFileSync(STATE_PATH, 'utf8'));
  console.log('[mock] loaded persisted state from fixtures/state.json');
} else {
  state = buildSeed();
  console.log('[mock] seeded fresh state from seed.js');
}
function persist() {
  fs.mkdirSync(path.dirname(STATE_PATH), { recursive: true });
  fs.writeFileSync(STATE_PATH, JSON.stringify(state, null, 1));
}

/* ------------------------------ helpers ------------------------------- */
const byId = (list, id) => list.find(x => x.resource_id === id);
const err = (res, code, message) => res.status(code).json({ error: { code, message } });

function degree(id) {
  return state.connections.reduce((n, c) => n + (c.source === id || c.target === id ? 1 : 0), 0);
}
function entitySummary(e) {
  return { resource_id: e.resource_id, resource_type: 'entity', name: e.name, description: e.description, topic_id: e.topic_id, salience: degree(e.resource_id) };
}
function resolveRef(id) {
  const r = byId(state.projects, id) || byId(state.topics, id) || byId(state.entities, id);
  return r ? { resource_id: r.resource_id, resource_type: r.resource_type, name: r.name, topic_id: r.topic_id } : { resource_id: id, resource_type: 'unknown', name: id };
}
function connectionsOf(id) {
  return state.connections
    .filter(c => c.source === id || c.target === id)
    .map(c => ({ ...c, direction: c.source === id ? 'out' : 'in', peer: resolveRef(c.source === id ? c.target : c.source) }));
}
function projectMemberIds(projectId) {
  return state.connections.filter(c => c.connection_type === 'connected_to_project' && c.target === projectId).map(c => c.source);
}
function topicEntityCount(topicId) {
  return state.entities.filter(e => e.topic_id === topicId).length;
}
function projectSummary(p) {
  const members = projectMemberIds(p.resource_id);
  const memberSet = new Set(members);
  const topicIds = [...new Set(state.entities.filter(e => memberSet.has(e.resource_id)).map(e => e.topic_id))];
  return { ...p, member_count: members.length, topic_ids: topicIds };
}

/* ------------------------------- server ------------------------------- */
const app = express();
app.use(cors());
app.use(express.json({ limit: '5mb' }));

app.get('/', (_req, res) => res.json({
  service: 'manju-mock-backend', org: state.org,
  docs: 'openapi.yaml / BACKEND_INTEGRATION.md in mvp/mock_backend',
  endpoints: ['/api/projects', '/api/topics', '/api/topics/{id}/entities', '/api/entities/{id}', '/api/entities/{id}/connections',
    '/api/graph', '/api/resources/search', 'POST /api/ask', '/api/candidates', 'POST /api/candidates/{id}/confirm|reject',
    'POST /api/datasets', '/api/views/{resource_id}']
}));

/* -- org / bootstrap -- */
app.get('/api/org', (_req, res) => res.json(state.org));

/* -- projects -- */
app.get('/api/projects', (_req, res) => res.json({ items: state.projects.map(projectSummary) }));
app.get('/api/projects/:id', (req, res) => {
  const p = byId(state.projects, req.params.id);
  if (!p) return err(res, 404, 'project not found');
  const members = projectMemberIds(p.resource_id);
  const memberSet = new Set(members);
  const memberEntities = state.entities.filter(e => memberSet.has(e.resource_id));
  const topics = [...new Set(memberEntities.map(e => e.topic_id))].map(tid => {
    const t = byId(state.topics, tid);
    return { resource_id: tid, name: t?.name || tid, color: t?.color, member_entity_count: memberEntities.filter(e => e.topic_id === tid).length, entity_count: topicEntityCount(tid) };
  });
  res.json({ ...projectSummary(p), topics, members: memberEntities.map(entitySummary) });
});

/* -- topics -- */
app.get('/api/topics', (req, res) => {
  let list = state.topics;
  if (req.query.project) {
    const memberSet = new Set(projectMemberIds(req.query.project));
    const tids = new Set(state.entities.filter(e => memberSet.has(e.resource_id)).map(e => e.topic_id));
    list = list.filter(t => tids.has(t.resource_id));
  }
  res.json({ items: list.map(t => ({ ...t, entity_count: topicEntityCount(t.resource_id) })) });
});
app.get('/api/topics/:id', (req, res) => {
  const t = byId(state.topics, req.params.id);
  if (!t) return err(res, 404, 'topic not found');
  res.json({ ...t, entity_count: topicEntityCount(t.resource_id) });
});
app.get('/api/topics/:id/entities', (req, res) => {
  const t = byId(state.topics, req.params.id);
  if (!t) return err(res, 404, 'topic not found');
  const q = String(req.query.search || '').toLowerCase().trim();
  const limit = Math.min(500, parseInt(req.query.limit) || 50);
  const offset = parseInt(req.query.offset) || 0;
  const sort = req.query.sort === 'name' ? 'name' : 'salience';
  let items = state.entities.filter(e => e.topic_id === t.resource_id).map(entitySummary);
  if (q) items = items.filter(e =>
    e.name.toLowerCase().includes(q) || (e.description || '').toLowerCase().includes(q) ||
    byId(state.entities, e.resource_id).properties.some(p => String(p.value).toLowerCase().includes(q)));
  items.sort(sort === 'name' ? (a, b) => a.name.localeCompare(b.name) : (a, b) => b.salience - a.salience || a.name.localeCompare(b.name));
  res.json({ total: items.length, items: items.slice(offset, offset + limit) });
});

/* -- entities -- */
app.get('/api/entities/:id', (req, res) => {
  const e = byId(state.entities, req.params.id);
  if (!e) return err(res, 404, 'entity not found');
  const t = byId(state.topics, e.topic_id);
  res.json({ ...e, salience: degree(e.resource_id), topic: { resource_id: t.resource_id, name: t.name, color: t.color }, projects: connectionsOf(e.resource_id).filter(c => c.connection_type === 'connected_to_project' && c.direction === 'out').map(c => c.peer) });
});
app.get('/api/entities/:id/connections', (req, res) => {
  if (!byId(state.entities, req.params.id)) return err(res, 404, 'entity not found');
  res.json({ items: connectionsOf(req.params.id) });
});

/* -- graph -- */
app.get('/api/graph', (req, res) => {
  const level = req.query.level === 'entity' ? 'entity' : 'topic';
  const projectId = req.query.project;
  const expand = req.query.expand === '1';
  let ents = state.entities;
  let memberSet = null;
  if (projectId && projectId !== 'all') {
    memberSet = new Set(projectMemberIds(projectId));
    if (expand) {
      /* include 1-hop neighbors of members so cross-topic context (e.g. what a sensor monitors) is visible */
      const hop = new Set(memberSet);
      state.connections.forEach(c => {
        if (c.connection_type === 'connected_to_project') return;
        if (memberSet.has(c.source)) hop.add(c.target);
        if (memberSet.has(c.target)) hop.add(c.source);
      });
      ents = ents.filter(e => hop.has(e.resource_id));
    } else {
      ents = ents.filter(e => memberSet.has(e.resource_id));
    }
  }
  const entSet = new Set(ents.map(e => e.resource_id));
  const biz = state.connections.filter(c => c.connection_type !== 'connected_to_project' && entSet.has(c.source) && entSet.has(c.target));
  if (level === 'entity') {
    return res.json({
      level, nodes: ents.map(e => ({ ...entitySummary(e), member: memberSet ? memberSet.has(e.resource_id) : true })),
      edges: biz.map(c => ({ a: c.source, b: c.target, connection_type: c.connection_type, provenance: c.provenance, confidence: c.confidence }))
    });
  }
  const topicOf = id => state.entities.find(e => e.resource_id === id)?.topic_id;
  const agg = {};
  biz.forEach(c => {
    const ta = topicOf(c.source), tb = topicOf(c.target);
    if (!ta || !tb || ta === tb) return;
    const key = `${ta}|${tb}|${c.connection_type}`;
    agg[key] = (agg[key] || 0) + 1;
  });
  const tids = [...new Set(ents.map(e => e.topic_id))];
  res.json({
    level,
    nodes: tids.map(tid => {
      const t = byId(state.topics, tid);
      return { resource_id: tid, resource_type: 'topic', name: t?.name || tid, color: t?.color, entity_count: ents.filter(e => e.topic_id === tid).length };
    }),
    edges: Object.entries(agg).map(([key, count]) => {
      const [a, b, connection_type] = key.split('|');
      return { a, b, connection_type, count };
    })
  });
});

/* -- search -- */
function searchResources(q, types, limit = 12) {
  const tokens = q.toLowerCase().split(/\W+/).filter(w => w.length > 1 || /^\d$/.test(w));
  if (!tokens.length) return [];
  const pool = [
    ...state.projects.map(p => ({ r: p, text: `${p.name} ${p.description}`, boost: 1.5 })),
    ...state.topics.map(t => ({ r: t, text: `${t.name} ${t.description} ${t.sources.map(s => s.name + ' ' + s.description).join(' ')}`, boost: 1.3 })),
    ...state.entities.map(e => ({ r: e, text: `${e.name} ${e.description} ${e.properties.map(p => p.key + ' ' + p.value).join(' ')}`, boost: 1 }))
  ].filter(x => !types || types.includes(x.r.resource_type));
  const scored = pool.map(x => {
    const lo = x.text.toLowerCase();
    const name = x.r.name.toLowerCase();
    let score = 0;
    tokens.forEach(tok => {
      if (name === tok) score += 6;
      else if (name.includes(tok)) score += 3;
      if (lo.includes(tok)) score += 1;
    });
    return { x, score: score * x.boost };
  }).filter(s => s.score > 0);
  scored.sort((a, b) => b.score - a.score);
  return scored.slice(0, limit).map(({ x, score }) => ({
    resource_id: x.r.resource_id, resource_type: x.r.resource_type, name: x.r.name,
    topic_id: x.r.topic_id, snippet: (x.r.description || '').slice(0, 140), score: Number(score.toFixed(2))
  }));
}
app.get('/api/resources/search', (req, res) => {
  const q = String(req.query.q || '');
  const types = req.query.types ? String(req.query.types).split(',') : null;
  const limit = Math.min(50, parseInt(req.query.limit) || 12);
  res.json({ items: searchResources(q, types, limit) });
});

/* -- ask (mock retrieval; the real backend replaces this with the AI loop) -- */
app.post('/api/ask', (req, res) => {
  const q = String(req.body?.question || '').trim();
  if (!q) return err(res, 400, 'question is required');
  const scopeProject = req.body?.scope?.project_id;
  let hits = searchResources(q, null, 8);
  if (scopeProject && scopeProject !== 'all') {
    const memberSet = new Set(projectMemberIds(scopeProject));
    const scoped = hits.filter(h => h.resource_type !== 'entity' || memberSet.has(h.resource_id));
    if (scoped.length) hits = scoped;
  }
  if (!hits.length) {
    return res.json({ question: q, answer: 'No resources in the current scope match that question. Try different terms, or broaden the project scope.', citations: [], view_hint: null, engine: 'mock-retrieval' });
  }
  const top = hits[0];
  const ql = q.toLowerCase();
  const allConns = top.resource_type === 'entity' ? connectionsOf(top.resource_id).filter(c => c.connection_type !== 'connected_to_project') : [];
  /* surface connections whose type is mentioned in the question first (e.g. "monitors", "operates") */
  allConns.sort((a, b) => (ql.includes(b.connection_type.split('_')[0]) ? 1 : 0) - (ql.includes(a.connection_type.split('_')[0]) ? 1 : 0));
  const conns = allConns.slice(0, 3);
  const connTxt = conns.length ? ` It is connected to ${conns.map(c => `${c.peer.name} (${c.connection_type.replace(/_/g, ' ')})`).join(', ')}.` : '';
  const others = hits.slice(1, 4).map(h => h.name).join(', ');
  const answer = `Best match: ${top.name} (${top.resource_type}). ${top.snippet}${connTxt}${others ? ` Other relevant resources: ${others}.` : ''} — mock retrieval answer; the real backend will generate an evidence-grounded response over the same citation contract.`;
  res.json({ question: q, answer, citations: hits, view_hint: { resource_id: top.resource_id, resource_type: top.resource_type }, engine: 'mock-retrieval' });
});

/* -- candidates -- */
app.get('/api/candidates', (req, res) => {
  const status = req.query.status || 'pending';
  const items = state.candidates.filter(c => status === 'all' || c.status === status)
    .map(c => ({ ...c, source_ref: resolveRef(c.source), target_ref: resolveRef(c.target) }));
  res.json({ items });
});
app.post('/api/candidates/:id/confirm', (req, res) => {
  const c = state.candidates.find(x => x.candidate_id === req.params.id);
  if (!c) return err(res, 404, 'candidate not found');
  if (c.status !== 'pending') return err(res, 409, `candidate already ${c.status}`);
  c.status = 'confirmed';
  state.connections.push({ source: c.source, connection_type: c.connection_type, target: c.target, provenance: 'ai_confirmed', confidence: c.confidence });
  persist();
  res.json({ candidate: c, connection: state.connections[state.connections.length - 1] });
});
app.post('/api/candidates/:id/reject', (req, res) => {
  const c = state.candidates.find(x => x.candidate_id === req.params.id);
  if (!c) return err(res, 404, 'candidate not found');
  if (c.status !== 'pending') return err(res, 409, `candidate already ${c.status}`);
  c.status = 'rejected';
  persist();
  res.json({ candidate: c });
});

/* -- onboarding: datasets -- */
let dsSeq = 100;
app.post('/api/datasets', (req, res) => {
  const items = Array.isArray(req.body?.items) ? req.body.items : null;
  if (!items || !items.length) return err(res, 400, 'items[] is required');
  const created = [];
  for (const item of items) {
    if (!['sql', 'document', 'object'].includes(item.kind)) return err(res, 400, `invalid kind "${item.kind}" — must be sql | document | object`);
    if (!item.name) return err(res, 400, 'dataset name is required');
    let topic = item.topic_id ? byId(state.topics, item.topic_id) : null;
    if (!topic && item.new_topic?.name) {
      topic = {
        resource_id: 'top-user-' + (dsSeq), resource_type: 'topic', name: item.new_topic.name, color: '#0891b2',
        description: item.new_topic.description || `User-created topic for ${item.name}.`,
        template: { kind: item.new_topic.template_kind || item.kind, identity_key: item.new_topic.identity_key || null },
        sources: [], user_created: true
      };
      state.topics.push(topic);
    }
    if (!topic) return err(res, 400, 'topic_id or new_topic is required for each dataset');
    const source = {
      source_id: 'ds-user-' + (dsSeq++),
      name: item.name, kind: item.kind,
      system: item.kind === 'sql' ? 'snowflake' : item.kind === 'document' ? 'mongodb' : 's3',
      freshness: item.freshness || 'manual',
      record_count: item.record_count ?? (item.sample?.length || (item.files?.length ?? 0)),
      description: item.description || `Onboarded via wizard (${item.kind}).`,
      schema: item.schema || [],
      files: item.files || undefined,
      user_created: true
    };
    topic.sources.push(source);
    created.push({ topic_id: topic.resource_id, topic_name: topic.name, source });
  }
  persist();
  res.status(201).json({ created });
});

/* -- views (default View Definitions, mechanically generated) -- */
app.get('/api/views/:resourceId', (req, res) => {
  const id = req.params.resourceId;
  const r = byId(state.projects, id) || byId(state.topics, id) || byId(state.entities, id);
  if (!r) return err(res, 404, 'resource not found');
  const sections = {
    project: [{ type: 'summary' }, { type: 'topics', title: 'Topics in this project' }, { type: 'members', title: 'Connected resources' }],
    topic: [{ type: 'summary' }, { type: 'sources', title: 'Source datasets' }, { type: 'entities', title: 'Entities', display: 'table' }],
    entity: [{ type: 'summary' }, { type: 'properties', title: 'Properties', provenance: true }, { type: 'connections', title: 'Connections' }, { type: 'sources', title: 'Source bindings' }]
  }[r.resource_type];
  res.json({
    view_id: `view-default-${r.resource_type}`, kind: 'detail', generated: true,
    applies_to: r.resource_type, resource_id: id, title: r.name, sections
  });
});

/* -- dev-only helper: the frontend can POST a canvas frame here so the twin
      can be visually inspected without OS-level screenshots. Not part of the
      contract; the real backend does not implement this. -- */
app.post('/api/debug/frame', express.json({ limit: '30mb' }), (req, res) => {
  const png = String(req.body?.png || '');
  const m = png.match(/^data:image\/png;base64,(.+)$/);
  if (!m) return err(res, 400, 'expected {png: dataURL}');
  const name = String(req.body?.name || 'frame').replace(/[^a-z0-9-]/gi, '').slice(0, 24) || 'frame';
  const file = path.join(DIR, `debug-${name}.png`);
  fs.writeFileSync(file, Buffer.from(m[1], 'base64'));
  res.json({ saved: file, bytes: m[1].length });
});

app.use((_req, res) => err(res, 404, 'unknown endpoint — see openapi.yaml'));

app.listen(PORT, () => console.log(`[mock] Manju mock backend listening on http://localhost:${PORT}`));
