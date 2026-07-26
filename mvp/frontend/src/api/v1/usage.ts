/* AI usage ledger client.

   Served today by the frontend dev server (frontend/usageServer.ts), which
   aggregates the JSONL file that this dev server and the Python workers both
   append to. The envelope is the contract: when the backend grows a metering
   surface, repoint BASE + the paths at /api/v1 and nothing above changes. */

import type { UsageBucket, UsageReport } from '../../tools/usageLedger';

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

export type { UsageBucket, UsageReport };

/* Human-facing names for the use cases the workspace meters. An unlisted key
   is shown verbatim rather than hidden — a new metered call site should be
   visible in the dashboard before anyone remembers to label it. */
export const USE_CASE_LABELS: Record<string, { label: string; hint: string }> = {
  ask: {
    label: 'Ask',
    hint: 'Answering a workspace question over retrieved resources (AskDock).'
  },
  semantic_card_summary: {
    label: 'Semantic Cards',
    hint: 'One bounded summary per Resource, generated once per source version.'
  },
  resource_embedding: {
    label: 'Search embeddings',
    hint: 'Vectors for semantic search fallback and card projection.'
  }
};

export async function fetchUsage(): Promise<UsageReport> {
  const res = await fetch(`${BASE}/api/usage`, { headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(`usage ledger unavailable (${res.status})`);
  return (await res.json()) as UsageReport;
}

export async function clearUsage(): Promise<void> {
  const res = await fetch(`${BASE}/api/usage`, { method: 'DELETE' });
  if (!res.ok) throw new Error(`could not clear the ledger (${res.status})`);
}
