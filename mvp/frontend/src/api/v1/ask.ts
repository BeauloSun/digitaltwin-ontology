/* Ask: real retrieval + real generation.

   Retrieval is genuine (staged Resource Finder + the live connection graph +
   authoritative property values). Generation is a Qwen call made server-side
   by the dev server (see frontend/askServer.ts) so the API key never reaches
   the browser.

   The backend's own Retrieval Gateway is still out of its current slice; when
   it lands, replace `generate()` with one POST to /api/v1/ask — the envelope
   here already matches. If no key is configured the composer degrades to an
   on-device template and the UI labels it SIMULATED rather than pretending. */

import { entityConnectionsOf, searchReal } from '../adapters';
import { ORG } from '../../config';
import { loadStore, memberEntityIds, StoreData } from './graphStore';
import type { AskResponse, SearchHit } from '../types';

const MAX_CITED = 6;
const MAX_CONNECTIONS_PER_RESOURCE = 8;

/* One retrieved resource, rendered for the model: identity + authoritative
   properties + its typed connections. */
function renderResource(data: StoreData, hit: SearchHit): string {
  const lines = [`- ${hit.resource_type.toUpperCase()} "${hit.name}" (id: ${hit.resource_id})`];
  const resource = data.resources.get(hit.resource_id);
  if (resource?.description) lines.push(`  description: ${resource.description}`);
  const card = data.summaries.get(hit.resource_id);
  if (card) lines.push(`  ai_card: ${card}`);

  const props = data.entityProps.get(hit.resource_id) ?? [];
  const set = props.filter((p) => p.value != null && p.value !== '');
  if (set.length) {
    lines.push(`  properties: ${set.map((p) => `${p.key}=${String(p.value)}`).join(', ')}`);
  }
  const topicId = data.topicOf.get(hit.resource_id);
  if (topicId) lines.push(`  topic: ${data.resources.get(topicId)?.name ?? topicId}`);

  const conns = entityConnectionsOf(data, hit.resource_id).slice(0, MAX_CONNECTIONS_PER_RESOURCE);
  if (conns.length) {
    lines.push(`  connections: ${conns
      .map((c) => `${c.direction === 'out' ? '→' : '←'} ${c.connection_type.replace(/_/g, ' ')} ${c.peer.name}`)
      .join('; ')}`);
  }
  return lines.join('\n');
}

function buildContext(data: StoreData, hits: SearchHit[], scopeName: string | null): string {
  const header = scopeName
    ? `Workspace scope: project "${scopeName}". Retrieved resources:`
    : 'Workspace scope: whole organization. Retrieved resources:';
  return [header, ...hits.map((hit) => renderResource(data, hit))].join('\n');
}

/* On-device fallback used only when generation is unavailable. */
function templateAnswer(data: StoreData, question: string, hits: SearchHit[]): string {
  const top = hits[0];
  const ql = question.toLowerCase();
  const conns = entityConnectionsOf(data, top.resource_id)
    .filter((c) => c.peer.resource_type !== 'project')
    .sort((a, b) =>
      (ql.includes(b.connection_type.split('_')[0]) ? 1 : 0) -
      (ql.includes(a.connection_type.split('_')[0]) ? 1 : 0))
    .slice(0, 3);
  const connTxt = conns.length
    ? ` It is connected to ${conns.map((c) => `${c.peer.name} (${c.connection_type.replace(/_/g, ' ')})`).join(', ')}.`
    : '';
  const others = hits.slice(1, 4).map((h) => h.name).join(', ');
  const gist = data.summaries.get(top.resource_id) ?? top.snippet;
  return `Best match: ${top.name} (${top.resource_type}). ${gist}${connTxt}` +
    `${others ? ` Other relevant resources: ${others}.` : ''}` +
    ' — simulated answer composed on-device from real search hits and the live connection graph;' +
    ' no answer model is connected.';
}

async function generate(question: string, context: string): Promise<{ answer: string; engine: string } | null> {
  try {
    const res = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      /* Tell the model which business it is answering for — the two scenarios are a cement
         plant and a bank, and a prompt fixed to one of them mis-frames the other. */
      body: JSON.stringify({
        question,
        context,
        organization: `${ORG.name} (${ORG.tagline})`
      })
    });
    if (!res.ok) return null;
    const body = await res.json() as { answer?: string; engine?: string };
    if (!body.answer) return null;
    return { answer: body.answer, engine: body.engine || 'qwen' };
  } catch {
    return null;
  }
}

export async function askSimulated(question: string, projectId?: string): Promise<AskResponse> {
  const q = question.trim();
  const data = await loadStore();
  let { items: hits } = await searchReal(data, q, undefined, MAX_CITED + 4);

  let scopeName: string | null = null;
  if (projectId && projectId !== 'all') {
    scopeName = data.resources.get(projectId)?.name ?? null;
    const members = memberEntityIds(data, projectId);
    const scoped = hits.filter((h) => h.resource_type !== 'entity' || members.has(h.resource_id));
    if (scoped.length) hits = scoped;
  }
  hits = hits.slice(0, MAX_CITED);

  if (!hits.length) {
    return {
      question: q,
      answer: 'No resources in the current scope match that question. Try different terms, or broaden the project scope.',
      citations: [],
      view_hint: null,
      engine: 'no-match'
    };
  }

  const generated = await generate(q, buildContext(data, hits, scopeName));
  const top = hits[0];
  return {
    question: q,
    answer: generated ? generated.answer : templateAnswer(data, q, hits),
    citations: hits,
    view_hint: { resource_id: top.resource_id, resource_type: top.resource_type },
    engine: generated ? generated.engine : 'simulated'
  };
}
