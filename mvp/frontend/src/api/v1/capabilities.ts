/* Capability probe: what is the connected backend actually able to do right
   now? Drives the status HUD and honest gating (integration_analysis.md §7.4).
   Probed once per session and on demand after configuration changes. */

import { v1 } from './client';
import { storeSnapshot } from './graphStore';
import type { DegradedReason } from './types';

export interface Capabilities {
  /* GET /health reachable */
  online: boolean;
  /* semantic vector fallback configured and reachable (finder probe) */
  semanticAvailable: boolean;
  degradedReason: DegradedReason | null;
  /* any Semantic Card summary observed in graph projections */
  cardsSeen: boolean;
  /* deliberately disconnected engines in this milestone */
  askEngine: 'simulated';
}

let cached: Capabilities | null = null;

export async function probeCapabilities(force = false): Promise<Capabilities> {
  if (cached && !force) return withCards(cached);
  let online = false;
  let semanticAvailable = false;
  let degradedReason: DegradedReason | null = null;
  /* A nonsense-token query walks the staged finder to its semantic stage,
     revealing embedding availability without touching real data. It also
     proves the API is reachable, so /health (unprefixed; not guaranteed to be
     proxied) is only a bonus signal, never the deciding one. */
  try {
    const probe = await v1.searchResources('capability availability probe', { limit: 1 });
    online = true;
    semanticAvailable = probe.semantic_available;
    degradedReason = probe.degraded_reason;
  } catch {
    try {
      const health = await v1.health();
      online = health.status === 'ok';
    } catch {
      online = false;
    }
  }
  cached = { online, semanticAvailable, degradedReason, cardsSeen: false, askEngine: 'simulated' };
  return withCards(cached);
}

function withCards(base: Capabilities): Capabilities {
  return { ...base, cardsSeen: (storeSnapshot?.summaries.size ?? 0) > 0 };
}
