/* Pure-logic tests for AI spend accounting: ledger aggregation (the shape the
   dev server serves) and the CNY rate card applied on top of it. Both are the
   kind of arithmetic that is wrong silently, so they are covered directly. */

import { describe, expect, it } from 'vitest';
import { aggregate, normalizeRecord, providerNameFor, type UsageRecord } from '../usageLedger';
import { costOf, formatCny, QWEN36_RATES, rateFor, SELF_HOSTED_RATES } from '../pricing';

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
    expect(formatCny(0)).toBe('¥0');
    expect(formatCny(0.00002)).toBe('< ¥0.0001');
    expect(formatCny(0.0004)).toBe('¥0.0004');
    expect(formatCny(12.5)).toBe('¥12.50');
  });
});
