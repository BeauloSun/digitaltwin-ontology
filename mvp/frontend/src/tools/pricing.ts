/* Alibaba Cloud Model Studio (DashScope) rate cards, in CNY.

   Transcribed 2026-07-25 from the qwen3.6 price page. Published prices change
   and several lines below are explicitly limited-time promotions, so this file
   is the single place to correct them — nothing else in the app hardcodes a
   number, and the dashboard renders this table so a stale rate is visible
   rather than buried.

   Two caveats the dashboard states out loud:
   · The page is 阶梯计费 (tiered by context length). Only the base tier was
     published to us, so long-context calls are UNDER-estimated here.
   · Only qwen3.6 rates were published. Any other DashScope model falls back to
     this card and is labelled as an estimate, because a wrong-but-labelled
     number beats a blank cell when you are watching spend. */

export type RateBasis = 'per_million_tokens' | 'per_thousand_calls';

export interface RateCard {
  /* Display name for the rate card itself, not the model using it. */
  label: string;
  currency: 'CNY';
  /* CNY per 1M tokens. */
  input: number;
  /* Explicit cache hit — billed instead of `input` for cached prompt tokens. */
  cachedInput: number;
  /* Explicit cache creation. Not chargeable from the OpenAI-compatible
     `usage` block, so it is displayed but never auto-applied. */
  cacheWrite: number;
  output: number;
  /* Batch lines, shown for planning. The workspace makes no batch calls yet. */
  batchFileInput: number;
  batchFileOutput: number;
  batchChatInput: number;
  batchChatOutput: number;
  notes: string[];
}

export const QWEN36_RATES: RateCard = {
  label: 'qwen3.6 · DashScope 阶梯计费 (base tier)',
  currency: 'CNY',
  input: 2,
  cachedInput: 0.2,
  cacheWrite: 2.5,
  output: 12,
  batchFileInput: 1,
  batchFileOutput: 6,
  /* Batch Chat is a limited-time 50% off the ¥2 / ¥12 list prices. */
  batchChatInput: 1,
  batchChatOutput: 6,
  notes: [
    'Tiered billing: only the base tier was published, so long-context calls cost more than shown.',
    'Batch Chat input/output are a limited-time 50% discount on ¥2 / ¥12.'
  ]
};

export const SELF_HOSTED_RATES: RateCard = {
  label: 'Self-hosted (Ollama) · no metered charge',
  currency: 'CNY',
  input: 0,
  cachedInput: 0,
  cacheWrite: 0,
  output: 0,
  batchFileInput: 0,
  batchFileOutput: 0,
  batchChatInput: 0,
  batchChatOutput: 0,
  notes: ['Runs on this machine — electricity and latency, no per-token invoice.']
};

/* Responses API tool calls, CNY per 1000 invocations. Nothing in the MVP calls
   these yet; they are listed so the cost of turning one on is already known. */
export const TOOL_RATES: { id: string; label: string; perThousandCalls: number; note?: string }[] = [
  { id: 'web_search', label: 'web_search', perThousandCalls: 4 },
  { id: 'i2i_search', label: 'i2i_search', perThousandCalls: 48 },
  { id: 't2i_search', label: 't2i_search', perThousandCalls: 24 },
  { id: 'code_interpreter', label: 'code_interpreter', perThousandCalls: 0, note: 'free (limited time)' },
  { id: 'web_extractor', label: 'web_extractor', perThousandCalls: 0, note: 'free (limited time)' }
];

/* Model id → rate card. A model absent here is priced by provider (below). */
const MODEL_RATES: Record<string, RateCard> = {
  'qwen3.6-plus': QWEN36_RATES,
  'qwen3.6': QWEN36_RATES
};

export interface ResolvedRate {
  card: RateCard;
  /* True when the card was inferred rather than published for this exact model. */
  estimated: boolean;
}

export function rateFor(provider: string, model: string): ResolvedRate {
  const exact = MODEL_RATES[model];
  if (exact) return { card: exact, estimated: false };
  if (provider === 'local') return { card: SELF_HOSTED_RATES, estimated: false };
  /* Any other DashScope model: qwen3.6's card, clearly flagged. */
  return { card: QWEN36_RATES, estimated: true };
}

export interface CostBreakdown {
  input: number;
  cachedInput: number;
  output: number;
  total: number;
}

export function costOf(
  tokens: { input_tokens: number; cached_input_tokens: number; output_tokens: number },
  card: RateCard
): CostBreakdown {
  const fresh = Math.max(0, tokens.input_tokens - tokens.cached_input_tokens);
  const input = (fresh * card.input) / 1_000_000;
  const cachedInput = (tokens.cached_input_tokens * card.cachedInput) / 1_000_000;
  const output = (tokens.output_tokens * card.output) / 1_000_000;
  return { input, cachedInput, output, total: input + cachedInput + output };
}

/* ─── display currency ───────────────────────────────────────────────────
   CNY is the unit of account: the provider bills in it, the rate card is
   published in it, and every stored amount stays in it. The other currencies
   are a display conversion at a FIXED rate — deliberately not live FX, so a
   number quoted today still reconciles with the same number tomorrow. Anyone
   comparing against a real invoice should read the CNY column. */

export type CurrencyId = 'CNY' | 'INR' | 'GBP';

export interface Currency {
  id: CurrencyId;
  /* Segmented-control label. */
  label: string;
  symbol: string;
  /* Units of this currency per 1 CNY. */
  perCny: number;
  /* How the fixed rate was specified, for the footnote. */
  rateNote: string;
}

export const CURRENCIES: Currency[] = [
  { id: 'CNY', label: '¥ CNY', symbol: '¥', perCny: 1, rateNote: 'base currency' },
  { id: 'INR', label: '₹ INR', symbol: '₹', perCny: 14, rateNote: '¥1 = ₹14' },
  { id: 'GBP', label: '£ GBP', symbol: '£', perCny: 1 / 9, rateNote: '¥9 = £1' }
];

export const CNY = CURRENCIES[0];

export const currencyById = (id: string): Currency =>
  CURRENCIES.find((currency) => currency.id === id) ?? CNY;

export const convertFromCny = (cny: number, currency: Currency): number => cny * currency.perCny;

/* Sub-fen amounts are the norm here (one summary costs ~¥0.0004), so round to
   4 decimals and never to a bare "¥0.00" that reads as free. The threshold
   applies after conversion, so a GBP amount nine times smaller does not
   silently collapse to zero. */
export function formatMoney(cny: number, currency: Currency = CNY): string {
  const value = convertFromCny(cny, currency);
  if (value === 0) return `${currency.symbol}0`;
  if (value < 0.0001) return `< ${currency.symbol}0.0001`;
  return `${currency.symbol}${value.toFixed(value < 1 ? 4 : 2)}`;
}

/* Rate-card lines are quoted per million tokens, so they keep more precision
   than a spend total: ¥0.2/M becomes £0.022/M, not £0.02/M. */
export function formatRate(cnyPerMillion: number, currency: Currency): string {
  const value = convertFromCny(cnyPerMillion, currency);
  if (value === 0) return `${currency.symbol}0`;
  const digits = value >= 1 ? 2 : 3;
  return `${currency.symbol}${Number(value.toFixed(digits))}`;
}

export function formatTokens(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  return String(value);
}

export function formatDuration(ms: number): string {
  if (ms < 1_000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1_000).toFixed(1)} s`;
  const minutes = Math.floor(ms / 60_000);
  return `${minutes}m ${Math.round((ms % 60_000) / 1_000)}s`;
}
