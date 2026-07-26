/* AI usage — every model call this workspace makes, and what it cost.

   Three call sites are metered, and they are all of them:
     · Semantic Card summaries — the "✦ AI card" on every resource panel
     · Ask answers
     · Search embeddings (self-hosted, so ¥0 but still timed)
   The coverage is enforced by tests/test_usage_meter.py rather than by memory:
   an OpenAI-compatible adapter that does not accept a UsageMeter fails there.

   Everything below the filter row is scoped by the selected range, computed
   from the same normalized records, so the KPI row, the charts and the table
   can never disagree. */

import { useMemo, useState } from 'react';
import { useAsync } from '../hooks';
import { clearUsage, fetchUsage } from '../api/v1/usage';
import {
  aggregate, bucketRange, timeline,
  type Granularity, type UsageBucket, type UsageRecord
} from './usageLedger';
import {
  ChartFrame, Legend, RangeBars, StackedColumns, ValueBars, seriesColor, useCountUp, useIsDark,
  type RangeBar, type StackedPoint, type ValueBar
} from './charts';
import {
  CURRENCIES, costOf, currencyById, formatDuration, formatMoney, formatRate, formatTokens,
  QWEN36_RATES, rateFor, TOOL_RATES, type Currency
} from './pricing';

const CURRENCY_KEY = 'manju-usage-currency';

/* Fixed order = fixed colour slots. A use case keeps its hue no matter how the
   charts are filtered or sorted. */
const USE_CASE_ORDER = ['semantic_card_summary', 'ask', 'resource_embedding'];

const USE_CASES: Record<string, { label: string; hint: string }> = {
  semantic_card_summary: {
    label: 'Entity descriptions',
    hint: 'Semantic Card summaries — the ✦ AI card on every resource panel. One per resource, per source version.'
  },
  ask: {
    label: 'Ask',
    hint: 'Answering a workspace question over retrieved resources.'
  },
  resource_embedding: {
    label: 'Search embeddings',
    hint: 'Vectors for the semantic search fallback. Self-hosted, so no metered charge.'
  }
};

const labelOf = (id: string) => USE_CASES[id]?.label ?? id;
const hintOf = (id: string) => USE_CASES[id]?.hint ?? 'Metered model call site.';

const RANGES = [
  { id: '24h', label: 'Last 24 hours', ms: 86_400_000, granularity: 'hour' as Granularity },
  { id: '7d', label: 'Last 7 days', ms: 7 * 86_400_000, granularity: 'day' as Granularity },
  { id: '30d', label: 'Last 30 days', ms: 30 * 86_400_000, granularity: 'day' as Granularity },
  { id: 'all', label: 'All time', ms: Infinity, granularity: 'day' as Granularity }
];

interface Priced extends UsageBucket {
  cost: number;
  estimated: boolean;
  rateLabel: string;
}

const priceBucket = (bucket: UsageBucket): Priced => {
  const { card, estimated } = rateFor(bucket.provider, bucket.model);
  return { ...bucket, cost: costOf(bucket, card).total, estimated, rateLabel: card.label };
};

function Stat({ label, value, sub, hero }: {
  label: string; value: string; sub: string; hero?: boolean;
}) {
  return (
    <div className={'usagestat' + (hero ? ' hero' : '')}>
      <div className="usl">{label}</div>
      <div className="usv">{value}</div>
      <div className="uss">{sub}</div>
    </div>
  );
}

function MoneyStat({ label, amount, sub, format }: {
  label: string; amount: number; sub: string; format: (cny: number) => string;
}) {
  const shown = useCountUp(amount);
  return <Stat hero label={label} value={format(shown)} sub={sub} />;
}

function CountStat({ label, amount, sub, format }: {
  label: string; amount: number; sub: string; format: (n: number) => string;
}) {
  const shown = useCountUp(amount);
  return <Stat label={label} value={format(shown)} sub={sub} />;
}

export function AiUsagePage() {
  const [reloadTick, setReloadTick] = useState(0);
  const [rangeId, setRangeId] = useState('7d');
  const [showTable, setShowTable] = useState(false);
  const [busy, setBusy] = useState(false);
  const dark = useIsDark();
  const { data, loading, error } = useAsync(() => fetchUsage(), [reloadTick]);

  /* Display currency is a preference, so it survives a reload like the theme. */
  const [currencyId, setCurrencyId] = useState(() => {
    try { return localStorage.getItem(CURRENCY_KEY) ?? 'CNY'; } catch { return 'CNY'; }
  });
  const currency: Currency = currencyById(currencyId);
  const pickCurrency = (id: string) => {
    try { localStorage.setItem(CURRENCY_KEY, id); } catch { /* private mode */ }
    setCurrencyId(id);
  };
  /* Amounts are stored and summed in CNY; only the rendering converts. */
  const money = (cny: number) => formatMoney(cny, currency);

  const range = RANGES.find((r) => r.id === rangeId) ?? RANGES[1];

  const scoped: UsageRecord[] = useMemo(() => {
    const records = data?.records ?? [];
    if (!Number.isFinite(range.ms)) return records;
    const floor = Date.now() - range.ms;
    return records.filter((r) => new Date(r.ts).getTime() >= floor);
  }, [data, range.ms]);

  const priced = useMemo(() => aggregate(scoped).map(priceBucket), [scoped]);
  const colorOf = (useCase: string) => seriesColor(USE_CASE_ORDER, useCase, dark);

  const totals = useMemo(() => ({
    cost: priced.reduce((n, r) => n + r.cost, 0),
    requests: priced.reduce((n, r) => n + r.requests, 0),
    errors: priced.reduce((n, r) => n + r.errors, 0),
    time: priced.reduce((n, r) => n + r.latency_ms_total, 0),
    tokens: priced.reduce((n, r) => n + r.input_tokens + r.output_tokens, 0)
  }), [priced]);

  /* Use cases present in the ledger, ordered by spend — the reader's first
     question is "what is costing me money", not "what is alphabetically first". */
  const useCases = useMemo(() => {
    const spend = new Map<string, number>();
    priced.forEach((r) => spend.set(r.use_case, (spend.get(r.use_case) ?? 0) + r.cost));
    return [...spend.entries()].sort((a, b) => b[1] - a[1]).map(([id]) => id);
  }, [priced]);

  /* Spend over time, gaps filled: a quiet day is a real zero. */
  const columns: StackedPoint[] = useMemo(() => {
    if (!scoped.length) return [];
    const rows = timeline(scoped, range.granularity);
    /* A named window shows the whole window: "last 7 days" with one busy day
       must read as one busy day out of seven, not as a single lonely column. */
    const from = new Date(Number.isFinite(range.ms)
      ? Date.now() - range.ms
      : Math.min(...scoped.map((r) => new Date(r.ts).getTime())));
    const byBucket = new Map<string, Map<string, number>>();
    for (const row of rows) {
      const { card } = rateFor(row.provider, row.model);
      const cost = costOf(row, card).total;
      const slot = byBucket.get(row.bucket) ?? new Map<string, number>();
      slot.set(row.use_case, (slot.get(row.use_case) ?? 0) + cost);
      byBucket.set(row.bucket, slot);
    }
    return bucketRange(from, new Date(), range.granularity).map((bucket) => {
      const at = new Date(bucket);
      return {
        bucket,
        label: range.granularity === 'hour'
          ? `${String(at.getHours()).padStart(2, '0')}:00`
          : at.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
        values: useCases.map((id) => ({
          id,
          label: labelOf(id),
          value: byBucket.get(bucket)?.get(id) ?? 0,
          color: colorOf(id)
        }))
      };
    });
  }, [scoped, range, useCases, dark]);

  const spendBars: ValueBar[] = useMemo(() => priced
    .filter((r) => r.cost > 0)
    .sort((a, b) => b.cost - a.cost)
    .map((r) => ({
      id: `${r.use_case} ${r.model}`,
      label: labelOf(r.use_case),
      sub: r.model,
      value: r.cost,
      color: colorOf(r.use_case),
      tooltip: [
        { color: colorOf(r.use_case), label: 'cost', value: money(r.cost) },
        { color: 'transparent', label: 'billed input', value: formatTokens(r.input_tokens - r.cached_input_tokens) },
        { color: 'transparent', label: 'output', value: formatTokens(r.output_tokens) },
        { color: 'transparent', label: 'requests', value: String(r.requests) }
      ]
    })), [priced, dark]);

  const latencyRows: RangeBar[] = useMemo(() => priced
    .filter((r) => r.latency_ms_max > 0)
    .sort((a, b) => b.latency_ms_p95 - a.latency_ms_p95)
    .map((r) => ({
      id: `${r.use_case} ${r.model}`,
      label: labelOf(r.use_case),
      sub: `${r.model} · ${r.requests} call${r.requests === 1 ? '' : 's'}`,
      p50: r.latency_ms_p50,
      p95: r.latency_ms_p95,
      max: r.latency_ms_max,
      color: colorOf(r.use_case)
    })), [priced, dark]);

  const legend = useCases.map((id) => ({ color: colorOf(id), label: labelOf(id) }));
  const paidModels = new Set(priced.filter((r) => r.provider !== 'local').map((r) => r.model));

  const reset = async () => {
    if (!window.confirm('Clear the AI usage ledger? Past spend is deleted here; provider billing is unaffected.')) return;
    setBusy(true);
    try {
      await clearUsage();
      setReloadTick((t) => t + 1);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="usagepage">
      <div className="usageinner">
        <header className="usagehead">
          <div>
            <h1 className="uptitle">AI usage</h1>
            <p className="upsub">
              Every model call this workspace makes — entity descriptions, Ask answers and search
              embeddings — with what it cost at Alibaba Cloud list prices.
            </p>
          </div>
          <div className="upactions">
            <button className="tbtn" onClick={() => setReloadTick((t) => t + 1)} disabled={loading}>
              ↻ Refresh
            </button>
            <button className="tbtn" onClick={reset} disabled={busy || !data?.records.length}>
              Clear ledger
            </button>
          </div>
        </header>

        {/* One filter row, above everything it scopes. */}
        <div className="usagefilters">
          <div className="segmented" role="group" aria-label="Time range">
            {RANGES.map((option) => (
              <button
                key={option.id}
                className={option.id === rangeId ? 'on' : ''}
                onClick={() => setRangeId(option.id)}
                aria-pressed={option.id === rangeId}
              >
                {option.label}
              </button>
            ))}
          </div>
          <div className="segmented" role="group" aria-label="Display currency">
            {CURRENCIES.map((option) => (
              <button
                key={option.id}
                className={option.id === currency.id ? 'on' : ''}
                onClick={() => pickCurrency(option.id)}
                aria-pressed={option.id === currency.id}
                title={option.id === 'CNY'
                  ? 'Provider billing currency'
                  : `Converted from CNY at a fixed rate (${option.rateNote})`}
              >
                {option.label}
              </button>
            ))}
          </div>
          <button
            className={'tbtn' + (showTable ? ' on' : '')}
            onClick={() => setShowTable((v) => !v)}
            aria-pressed={showTable}
          >
            {showTable ? '▦ Hide table' : '▦ Table view'}
          </button>
        </div>

        {error && (
          <div className="usageempty">
            Ledger unreachable: {error}. <code>/api/usage</code> is served by the Vite dev server, so
            this page needs <code>node mvp/start.mjs</code> (or <code>npm run dev</code>) rather than a
            static build.
          </div>
        )}

        <div className={'usagebody' + (loading && data ? ' reloading' : '')}>
          <div className="usagetotals">
            <MoneyStat
              label="Spend"
              format={money}
              amount={totals.cost}
              sub={`${paidModels.size} billed model${paidModels.size === 1 ? '' : 's'} · ${range.label.toLowerCase()}`}
            />
            <CountStat
              label="Requests"
              amount={totals.requests}
              format={(n) => String(Math.round(n))}
              sub={totals.errors ? `${totals.errors} failed attempt${totals.errors === 1 ? '' : 's'}` : 'no failures'}
            />
            <CountStat
              label="Inference time"
              amount={totals.time}
              format={formatDuration}
              sub="summed provider wall-clock"
            />
            <CountStat
              label="Tokens"
              amount={totals.tokens}
              format={formatTokens}
              sub="input + output"
            />
          </div>

          {!error && !priced.length && (
            <div className="usageempty">
              {loading
                ? 'Reading the ledger…'
                : <>No model calls recorded in this range. Ask a question, or add data and let the
                  Semantic Card worker write entity descriptions — both append to{' '}
                  <code>{data?.ledger_path}</code>.</>}
            </div>
          )}

          {priced.length > 0 && (
            <>
              <ChartFrame
                title="Spend over time"
                hint={`Stacked by use case, ${range.granularity === 'hour' ? 'per hour' : 'per day'}.`}
                /* One series needs no legend box — the title and the hint name it. */
                right={legend.length > 1 ? <Legend items={legend} /> : undefined}
              >
                <StackedColumns
                  points={columns}
                  format={money}
                  emptyNote="No billable calls in this range — only self-hosted embeddings."
                />
              </ChartFrame>

              <div className="chartrow">
                <ChartFrame title="Where the money goes" hint="Cost per use case and model.">
                  <ValueBars
                    bars={spendBars}
                    format={money}
                    emptyNote="Nothing billable yet in this range."
                  />
                </ChartFrame>

                <ChartFrame
                  title="Inference time"
                  hint="Median to p95 per model; the tick marks the slowest call."
                >
                  <RangeBars
                    rows={latencyRows}
                    format={formatDuration}
                    emptyNote="No timed calls in this range."
                  />
                </ChartFrame>
              </div>

              {showTable && (
                <ChartFrame title="All metered calls" hint="The same numbers, exactly.">
                  <div className="tablewrap">
                    <table className="data">
                      <thead>
                        <tr>
                          <th>Use case</th><th>Model</th><th>Requests</th><th>Input</th>
                          <th>Cached</th><th>Output</th><th>Total time</th><th>p50 / p95</th><th>Cost</th>
                        </tr>
                      </thead>
                      <tbody>
                        {priced.sort((a, b) => b.cost - a.cost).map((r) => (
                          <tr key={`${r.use_case} ${r.provider} ${r.model}`} className="nolink">
                            <td>
                              <span className="uctag" style={{ background: colorOf(r.use_case) }} />
                              {labelOf(r.use_case)}
                            </td>
                            <td>
                              <div className="usmodel">{r.model}</div>
                              <div className="usprov">
                                {r.provider}
                                {r.errors > 0 && <span className="userr">{r.errors} failed</span>}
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
                              <b>{money(r.cost)}</b>
                              {r.estimated && (
                                <span className="usest" title={`No published price for ${r.model}; charged at ${r.rateLabel}`}>est</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </ChartFrame>
              )}
            </>
          )}

          <ChartFrame
            title="What is metered"
            hint="Every model call site in the workspace. Nothing else calls a model."
          >
            <div className="coverage">
              {USE_CASE_ORDER.map((id) => {
                const rows = priced.filter((r) => r.use_case === id);
                const seen = rows.reduce((n, r) => n + r.requests, 0);
                return (
                  <div className="covrow" key={id}>
                    <span className="uctag" style={{ background: colorOf(id) }} />
                    <div>
                      <div className="covname">{labelOf(id)}</div>
                      <div className="covhint">{hintOf(id)}</div>
                    </div>
                    <span className={'covcount' + (seen ? ' on' : '')}>
                      {seen ? `${seen} call${seen === 1 ? '' : 's'}` : 'none in range'}
                    </span>
                  </div>
                );
              })}
            </div>
          </ChartFrame>

          <ChartFrame title={`Rate card · ${QWEN36_RATES.label}`} hint="Edit src/tools/pricing.ts when Alibaba Cloud changes these.">
            <div className="ratecols">
              <div>
                {([
                  ['Input', `${formatRate(QWEN36_RATES.input, currency)} / M tokens`],
                  ['Cache hit (显式缓存命中)', `${formatRate(QWEN36_RATES.cachedInput, currency)} / M tokens`],
                  ['Cache write (显式缓存创建)', `${formatRate(QWEN36_RATES.cacheWrite, currency)} / M tokens`],
                  ['Output', `${formatRate(QWEN36_RATES.output, currency)} / M tokens`],
                  ['Input · Batch File', `${formatRate(QWEN36_RATES.batchFileInput, currency)} / M tokens`],
                  ['Output · Batch File', `${formatRate(QWEN36_RATES.batchFileOutput, currency)} / M tokens`],
                  ['Input · Batch Chat', `${formatRate(QWEN36_RATES.batchChatInput, currency)} / M (50% off ${formatRate(2, currency)})`],
                  ['Output · Batch Chat', `${formatRate(QWEN36_RATES.batchChatOutput, currency)} / M (50% off ${formatRate(12, currency)})`]
                ] as [string, string][]).map(([k, v]) => (
                  <div className="raterow" key={k}><span>{k}</span><b>{v}</b></div>
                ))}
              </div>
              <div>
                {TOOL_RATES.map((tool) => (
                  <div className="raterow" key={tool.id}>
                    <span>{tool.label}</span>
                    <b>{tool.note ?? `${formatRate(tool.perThousandCalls, currency)} / 1k calls`}</b>
                  </div>
                ))}
              </div>
            </div>
            <ul className="usagenotes">
              {QWEN36_RATES.notes.map((note) => <li key={note}>{note}</li>)}
              <li>Cache-write tokens are not reported by the OpenAI-compatible <code>usage</code> block, so they are listed but never auto-charged.</li>
              <li>Rates transcribed 2026-07-25.</li>
              {currency.id !== 'CNY' && (
                <li>
                  Alibaba Cloud publishes and bills in CNY. Amounts here are converted at a
                  fixed <b>{currency.rateNote}</b> — not live FX — so figures stay comparable
                  between sessions. Reconcile an invoice against the ¥ CNY view.
                </li>
              )}
            </ul>
          </ChartFrame>

          <footer className="usagefoot">
            {data && <span className="usagepath" title={data.ledger_path}>{data.ledger_path}</span>}
            {data?.truncated && (
              <span className="userr">ledger truncated — showing the first 20,000 rows</span>
            )}
          </footer>
        </div>
      </div>
    </div>
  );
}

export const AI_USAGE_ROUTE = '/ai-usage';
