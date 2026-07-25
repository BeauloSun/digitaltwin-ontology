/* AI usage dashboard: what the workspace spent on model calls, and where.

   Every row is a real metered call — the ledger is appended by the dev server
   for Ask (frontend/askServer.ts) and by the Python adapters for Semantic Card
   summaries and embeddings. Nothing here is estimated except the rate card
   applied to a model whose published price we do not have, which is labelled. */

import { useState } from 'react';
import { useAsync } from '../hooks';
import {
  clearUsage, fetchUsage, USE_CASE_LABELS, type UsageBucket
} from '../api/v1/usage';
import {
  costOf, formatCny, formatDuration, formatTokens, QWEN36_RATES, rateFor, TOOL_RATES
} from './pricing';

interface PricedBucket extends UsageBucket {
  cost: number;
  estimated: boolean;
  rateLabel: string;
}

const useCaseLabel = (id: string) => USE_CASE_LABELS[id]?.label ?? id;
const useCaseHint = (id: string) => USE_CASE_LABELS[id]?.hint ?? 'Metered call site.';

function price(buckets: UsageBucket[]): PricedBucket[] {
  return buckets.map((b) => {
    const { card, estimated } = rateFor(b.provider, b.model);
    return { ...b, cost: costOf(b, card).total, estimated, rateLabel: card.label };
  });
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="usagestat">
      <div className="usl">{label}</div>
      <div className="usv">{value}</div>
      {sub && <div className="uss">{sub}</div>}
    </div>
  );
}

/* One use case, with its models underneath — the grouping the question
   "what is costing me money?" is actually asked in. */
function UseCaseGroup({ id, rows }: { id: string; rows: PricedBucket[] }) {
  const requests = rows.reduce((n, r) => n + r.requests, 0);
  const cost = rows.reduce((n, r) => n + r.cost, 0);
  const time = rows.reduce((n, r) => n + r.latency_ms_total, 0);
  return (
    <div className="usagegroup">
      <div className="ughead">
        <div>
          <div className="ugname">{useCaseLabel(id)}</div>
          <div className="ughint">{useCaseHint(id)}</div>
        </div>
        <div className="ugtotals">
          <span>{requests} req</span>
          <span>{formatDuration(time)}</span>
          <b>{formatCny(cost)}</b>
        </div>
      </div>
      <div className="tablewrap">
        <table className="data">
          <thead>
            <tr>
              <th>Model</th>
              <th>Requests</th>
              <th>Input</th>
              <th>Cached</th>
              <th>Output</th>
              <th>Total time</th>
              <th>p50 / p95</th>
              <th>Cost</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.provider} ${r.model}`} className="nolink">
                <td>
                  <div className="usmodel">{r.model}</div>
                  <div className="usprov">
                    {r.provider}
                    {r.errors > 0 && <span className="userr" title="Failed attempts are billed too when the provider answered">{r.errors} failed</span>}
                  </div>
                </td>
                <td>{r.requests}</td>
                <td>{formatTokens(r.input_tokens - r.cached_input_tokens)}</td>
                <td>{r.cached_input_tokens ? formatTokens(r.cached_input_tokens) : '—'}</td>
                <td>{formatTokens(r.output_tokens)}</td>
                <td>{formatDuration(r.latency_ms_total)}</td>
                <td className="mono">
                  {formatDuration(r.latency_ms_p50)} / {formatDuration(r.latency_ms_p95)}
                </td>
                <td>
                  <b>{formatCny(r.cost)}</b>
                  {r.estimated && (
                    <span className="usest" title={`No published price for ${r.model}; charged at ${r.rateLabel}`}>est</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function RateCardTable() {
  const rows: [string, string][] = [
    ['Input', `¥${QWEN36_RATES.input} / M tokens`],
    ['Cache hit (显式缓存命中)', `¥${QWEN36_RATES.cachedInput} / M tokens`],
    ['Cache write (显式缓存创建)', `¥${QWEN36_RATES.cacheWrite} / M tokens`],
    ['Output', `¥${QWEN36_RATES.output} / M tokens`],
    ['Input · Batch File', `¥${QWEN36_RATES.batchFileInput} / M tokens`],
    ['Output · Batch File', `¥${QWEN36_RATES.batchFileOutput} / M tokens`],
    ['Input · Batch Chat', `¥${QWEN36_RATES.batchChatInput} / M tokens (50% off ¥2)`],
    ['Output · Batch Chat', `¥${QWEN36_RATES.batchChatOutput} / M tokens (50% off ¥12)`]
  ];
  return (
    <div className="usagerates">
      <div className="seclabel">Rate card · {QWEN36_RATES.label}</div>
      <div className="ratecols">
        <div>
          {rows.map(([k, v]) => (
            <div className="raterow" key={k}><span>{k}</span><b>{v}</b></div>
          ))}
        </div>
        <div>
          {TOOL_RATES.map((t) => (
            <div className="raterow" key={t.id}>
              <span>{t.label}</span>
              <b>{t.note ?? `¥${t.perThousandCalls} / 1k calls`}</b>
            </div>
          ))}
        </div>
      </div>
      <ul className="usagenotes">
        {QWEN36_RATES.notes.map((note) => <li key={note}>{note}</li>)}
        <li>Cache-write tokens are not reported by the OpenAI-compatible <code>usage</code> block, so they are listed but never auto-charged.</li>
        <li>Rates transcribed 2026-07-25 — edit <code>src/tools/pricing.ts</code> when Alibaba Cloud changes them.</li>
      </ul>
    </div>
  );
}

export function AiUsageDashboard() {
  const [reloadTick, setReloadTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const { data, loading, error } = useAsync(() => fetchUsage(), [reloadTick]);

  const priced = price(data?.buckets ?? []);
  const totalCost = priced.reduce((n, r) => n + r.cost, 0);
  const totalRequests = priced.reduce((n, r) => n + r.requests, 0);
  const totalTime = priced.reduce((n, r) => n + r.latency_ms_total, 0);
  const totalTokens = priced.reduce((n, r) => n + r.input_tokens + r.output_tokens, 0);
  const paid = priced.filter((r) => r.provider !== 'local');

  const useCases = [...new Set(priced.map((r) => r.use_case))]
    .sort((a, b) => {
      const cost = (id: string) => priced.filter((r) => r.use_case === id).reduce((n, r) => n + r.cost, 0);
      return cost(b) - cost(a);
    });

  const reset = async () => {
    if (!window.confirm('Clear the AI usage ledger? Past spend is deleted; billing at the provider is unaffected.')) return;
    setBusy(true);
    try {
      await clearUsage();
      setReloadTick((t) => t + 1);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="usagepanel">
      <div className="usagetotals">
        <Stat label="Total spend" value={formatCny(totalCost)} sub={`${paid.length} billed model${paid.length === 1 ? '' : 's'}`} />
        <Stat label="Requests" value={String(totalRequests)} sub={`${priced.reduce((n, r) => n + r.errors, 0)} failed`} />
        <Stat label="Inference time" value={formatDuration(totalTime)} sub="summed provider wall-clock" />
        <Stat label="Tokens" value={formatTokens(totalTokens)} sub="input + output" />
      </div>

      {error && (
        <div className="usageempty">
          Ledger unreachable: {error}. <code>/api/usage</code> is served by the Vite dev server, so this
          view needs <code>node mvp/start.mjs</code> (or <code>npm run dev</code>) rather than a static build.
        </div>
      )}
      {!error && loading && !data && <div className="usageempty">Reading the ledger…</div>}
      {!error && data && !priced.length && (
        <div className="usageempty">
          No model calls recorded yet. Ask a question, or let the Semantic Card worker generate summaries —
          both append to <code>{data.ledger_path}</code>.
        </div>
      )}

      {useCases.map((id) => (
        <UseCaseGroup key={id} id={id} rows={priced.filter((r) => r.use_case === id)} />
      ))}

      <RateCardTable />

      <div className="usagefoot">
        <button className="tbtn" onClick={() => setReloadTick((t) => t + 1)} disabled={loading}>↻ Refresh</button>
        <button className="tbtn" onClick={reset} disabled={busy || !priced.length}>Clear ledger</button>
        {data && <span className="usagepath" title={data.ledger_path}>{data.ledger_path}</span>}
        {data?.truncated && <span className="userr">ledger truncated — showing the first 200k rows</span>}
      </div>
    </div>
  );
}
