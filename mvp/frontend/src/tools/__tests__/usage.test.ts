/* Pure-logic tests for AI spend accounting: ledger aggregation (the shape the
   dev server serves) and the CNY rate card applied on top of it. Both are the
   kind of arithmetic that is wrong silently, so they are covered directly. */

import { describe, expect, it } from 'vitest';
import {
  aggregate, bucketRange, bucketStart, normalizeRecord, providerNameFor, timeline,
  type UsageRecord
} from '../usageLedger';
import { niceTicks } from '../charts';
import {
  convertFromCny, costOf, currencyById, formatMoney, formatRate,
  QWEN36_RATES, rateFor, SELF_HOSTED_RATES
} from '../pricing';

const row = (over: Partial<UsageRecord> = {}): UsageRecord => ({
  ts: '2026-07-25T00:00:00.000Z',
  use_case: 'ask',
  provider: 'dashscope',
  model: 'qwen3.6-plus',
  outcome: 'ok',
  requests: 1,
  items: 1,
  latency_ms: 1_000,
  input_tokens: 1_000,
  cached_input_tokens: 0,
  output_tokens: 100,
  detail: null,
  ...over
});

describe('ledger normalization', () => {
  it('keeps a malformed row instead of dropping real spend', () => {
    const record = normalizeRecord({ input_tokens: 50, output_tokens: 5 });
    expect(record).not.toBeNull();
    expect(record?.use_case).toBe('unknown');
    expect(record?.requests).toBe(1);
  });

  it('clamps cached input to the input it is a subset of', () => {
    expect(normalizeRecord({ input_tokens: 10, cached_input_tokens: 99 })?.cached_input_tokens).toBe(10);
  });

  it('rejects non-objects', () => {
    expect(normalizeRecord('nonsense')).toBeNull();
  });

  it('canonicalizes the two writers ISO spellings to one comparable instant', () => {
    // Node writes `…Z`; Python's isoformat writes `…+00:00`. Lexical ordering
    // over the raw strings would put the later call first.
    const fromNode = normalizeRecord({ ts: '2026-07-25T00:27:54.903Z' })!;
    const fromPython = normalizeRecord({ ts: '2026-07-25T00:27:54.903+00:00' })!;
    expect(fromPython.ts).toBe(fromNode.ts);
  });

  it('does not let a corrupt timestamp poison the ordering', () => {
    expect(normalizeRecord({ ts: 'yesterday-ish' })!.ts).toBe(new Date(0).toISOString());
  });

  it('keeps first_ts and last_ts by instant across mixed writers', () => {
    const [bucket] = aggregate([
      normalizeRecord({ ...row(), ts: '2026-07-25T00:27:54.903+00:00' })!,
      normalizeRecord({ ...row(), ts: '2026-07-25T00:09:37.959Z' })!
    ]);
    expect(bucket.first_ts).toBe('2026-07-25T00:09:37.959Z');
    expect(bucket.last_ts).toBe('2026-07-25T00:27:54.903Z');
  });
});

describe('provider naming', () => {
  it('never files a loopback endpoint under a paid vendor', () => {
    expect(providerNameFor('http://127.0.0.1:11434/v1/embeddings')).toBe('local');
    expect(providerNameFor('http://localhost:11434/v1/embeddings')).toBe('local');
  });

  it('recognizes DashScope', () => {
    expect(providerNameFor('https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions'))
      .toBe('dashscope');
  });
});

describe('aggregation', () => {
  it('buckets by use case, provider and model', () => {
    const buckets = aggregate([
      row(),
      row({ output_tokens: 300 }),
      row({ use_case: 'semantic_card_summary', model: 'qwen-plus' })
    ]);
    expect(buckets).toHaveLength(2);
    const ask = buckets.find((b) => b.use_case === 'ask');
    expect(ask?.requests).toBe(2);
    expect(ask?.output_tokens).toBe(400);
  });

  it('counts a failed attempt as a request, because the provider billed it', () => {
    const [bucket] = aggregate([row(), row({ outcome: 'error' })]);
    expect(bucket.requests).toBe(2);
    expect(bucket.errors).toBe(1);
  });

  it('reports latency percentiles and the summed wall-clock', () => {
    const [bucket] = aggregate([100, 200, 300, 4_000].map((ms) => row({ latency_ms: ms })));
    expect(bucket.latency_ms_total).toBe(4_600);
    expect(bucket.latency_ms_max).toBe(4_000);
    expect(bucket.latency_ms_p50).toBe(200);
    expect(bucket.latency_ms_p95).toBe(4_000);
  });

  it('tracks the first and last call regardless of ledger order', () => {
    const [bucket] = aggregate([
      row({ ts: '2026-07-25T10:00:00.000Z' }),
      row({ ts: '2026-07-25T08:00:00.000Z' })
    ]);
    expect(bucket.first_ts).toBe('2026-07-25T08:00:00.000Z');
    expect(bucket.last_ts).toBe('2026-07-25T10:00:00.000Z');
  });
});

describe('time bucketing', () => {
  it('groups by local hour and by local day', () => {
    const at = new Date(2026, 6, 25, 14, 37, 12).toISOString();
    expect(new Date(bucketStart(at, 'hour')).getHours()).toBe(14);
    expect(new Date(bucketStart(at, 'hour')).getMinutes()).toBe(0);
    expect(new Date(bucketStart(at, 'day')).getHours()).toBe(0);
  });

  it('survives a corrupt timestamp instead of producing Invalid Date', () => {
    expect(new Date(bucketStart('not-a-date', 'day')).getTime()).toBe(0);
  });

  it('splits a bucket by use case, provider and model so each can be priced', () => {
    const rows = timeline([
      row({ ts: new Date(2026, 6, 25, 9, 5).toISOString() }),
      row({ ts: new Date(2026, 6, 25, 9, 50).toISOString(), output_tokens: 200 }),
      row({ ts: new Date(2026, 6, 25, 9, 55).toISOString(), use_case: 'semantic_card_summary', model: 'qwen-plus' })
    ], 'hour');
    expect(rows).toHaveLength(2);
    const ask = rows.find((r) => r.use_case === 'ask');
    expect(ask?.requests).toBe(2);
    expect(ask?.output_tokens).toBe(300);
  });

  it('fills quiet buckets, so an idle day is a visible zero not a missing column', () => {
    const from = new Date(2026, 6, 20, 12, 0);
    const to = new Date(2026, 6, 24, 12, 0);
    const buckets = bucketRange(from, to, 'day');
    expect(buckets).toHaveLength(5);
    expect(new Date(buckets[0]).getDate()).toBe(20);
    expect(new Date(buckets[4]).getDate()).toBe(24);
  });

  it('caps an unbounded span instead of minting thousands of columns', () => {
    const buckets = bucketRange(new Date(2020, 0, 1), new Date(2026, 0, 1), 'day');
    expect(buckets.length).toBe(400);
  });
});

describe('axis ticks', () => {
  it('always reaches the peak, so no mark is drawn outside the plot', () => {
    for (const peak of [0.00267, 1, 7, 12.5, 999, 0.4, 1234.5]) {
      const ticks = niceTicks(peak);
      expect(ticks[ticks.length - 1]).toBeGreaterThanOrEqual(peak);
      expect(ticks[0]).toBe(0);
    }
  });

  it('uses round steps a reader can do arithmetic with', () => {
    expect(niceTicks(0.00267)).toEqual([0, 0.001, 0.002, 0.003]);
    expect(niceTicks(80)).toEqual([0, 20, 40, 60, 80]);
  });

  it('degrades to a single zero tick rather than looping on bad input', () => {
    expect(niceTicks(0)).toEqual([0]);
    expect(niceTicks(Number.NaN)).toEqual([0]);
    expect(niceTicks(Number.POSITIVE_INFINITY)).toEqual([0]);
  });
});

describe('pricing', () => {
  it('charges 2 CNY per million input and 12 per million output', () => {
    const cost = costOf(
      { input_tokens: 1_000_000, cached_input_tokens: 0, output_tokens: 1_000_000 },
      QWEN36_RATES
    );
    expect(cost.input).toBeCloseTo(2);
    expect(cost.output).toBeCloseTo(12);
    expect(cost.total).toBeCloseTo(14);
  });

  it('bills cached prompt tokens at the cache-hit rate, not the input rate', () => {
    const cost = costOf(
      { input_tokens: 1_000_000, cached_input_tokens: 1_000_000, output_tokens: 0 },
      QWEN36_RATES
    );
    expect(cost.input).toBe(0);
    expect(cost.cachedInput).toBeCloseTo(0.2);
  });

  it('prices self-hosted models at zero and flags unpublished DashScope models', () => {
    expect(rateFor('local', 'qwen3-embedding:0.6b')).toEqual({
      card: SELF_HOSTED_RATES,
      estimated: false
    });
    expect(rateFor('dashscope', 'qwen3.6-plus').estimated).toBe(false);
    expect(rateFor('dashscope', 'qwen-plus')).toEqual({ card: QWEN36_RATES, estimated: true });
  });

  it('never renders a nonzero charge as free', () => {
    expect(formatMoney(0)).toBe('¥0');
    expect(formatMoney(0.00002)).toBe('< ¥0.0001');
    expect(formatMoney(0.0004)).toBe('¥0.0004');
    expect(formatMoney(12.5)).toBe('¥12.50');
  });
});

describe('display currency', () => {
  const inr = currencyById('INR');
  const gbp = currencyById('GBP');

  it('converts from the CNY base at the fixed rates', () => {
    expect(convertFromCny(1, currencyById('CNY'))).toBe(1);
    expect(convertFromCny(1, inr)).toBe(14);
    expect(convertFromCny(9, gbp)).toBeCloseTo(1);
  });

  it('falls back to CNY for an unknown or corrupted stored preference', () => {
    expect(currencyById('DOGE').id).toBe('CNY');
    expect(currencyById('').id).toBe('CNY');
  });

  it('renders each currency with its own symbol', () => {
    expect(formatMoney(12.5, inr)).toBe('₹175.00');
    expect(formatMoney(18, gbp)).toBe('£2.00');
  });

  it('switches to 4 decimals once converted below one unit', () => {
    // The same ¥0.9 is £0.10 — under a unit, so the extra places earn their space.
    expect(formatMoney(0.9, gbp)).toBe('£0.1000');
    expect(formatMoney(0.9, inr)).toBe('₹12.60');
  });

  it('applies the sub-unit threshold after conversion, not before', () => {
    // ¥0.0005 is above the CNY threshold but its GBP value is below it —
    // rounding before converting would print a misleading £0.0001.
    expect(formatMoney(0.0005, gbp)).toBe('< £0.0001');
    expect(formatMoney(0.0005, inr)).toBe('₹0.0070');
  });

  it('keeps rate-card precision so a small rate does not round to zero', () => {
    // ¥0.2 / M tokens is £0.022 / M — two decimals would show £0.02.
    expect(formatRate(0.2, gbp)).toBe('£0.022');
    expect(formatRate(2, currencyById('CNY'))).toBe('¥2');
    expect(formatRate(12, inr)).toBe('₹168');
  });
});
