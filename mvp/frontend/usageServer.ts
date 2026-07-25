/* Dev-server AI usage ledger: GET/POST/DELETE /api/usage.

   Every model call this workspace makes is appended as one JSON line to
   mvp/.manju/ai-usage.jsonl — by askServer.ts here, and by the Python backend's
   JsonlUsageMeter (manju_backend/adapters/jsonl_usage_meter.py) for Semantic
   Card summaries and embeddings. A short line written to an O_APPEND handle is
   atomic on POSIX, so the API process, four workers and this dev server share
   one file without coordination.

   Record shape and aggregation live in src/tools/usageLedger.ts, shared with
   the dashboard and its tests. Pricing is deliberately NOT applied here: the
   rate cards live in src/tools/pricing.ts, next to the dashboard that explains
   them.

   This is development-grade accounting. When the backend grows a real metering
   surface, repoint src/api/v1/usage.ts at it — the envelope is the contract,
   not this file. */

import { appendFileSync, createReadStream, existsSync, mkdirSync, rmSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Connect, Plugin } from 'vite';
import { normalizeRecord, type UsageRecord, type UsageReport } from './src/tools/usageLedger';

export { providerNameFor } from './src/tools/usageLedger';

const HERE = dirname(fileURLToPath(import.meta.url));
export const LEDGER_PATH =
  process.env.MANJU_USAGE_LEDGER_PATH || resolve(HERE, '..', '.manju', 'ai-usage.jsonl');

const MAX_BODY_BYTES = 8_192;
/* Records are served un-aggregated so the page's time filter can scope
   percentiles too (see UsageReport). That makes the cap a transfer-size
   decision: ~20k lines is a few MB and far past any real dev-loop volume. A
   ledger past it is reported as truncated rather than silently clipped. */
const MAX_LINES = 20_000;

async function readLedger(path: string): Promise<{ records: UsageRecord[]; truncated: boolean }> {
  if (!existsSync(path)) return { records: [], truncated: false };
  const records: UsageRecord[] = [];
  let truncated = false;
  const lines = createInterface({ input: createReadStream(path, 'utf8'), crlfDelay: Infinity });
  for await (const line of lines) {
    if (!line.trim()) continue;
    if (records.length >= MAX_LINES) {
      truncated = true;
      break;
    }
    try {
      const record = normalizeRecord(JSON.parse(line));
      if (record) records.push(record);
    } catch {
      /* A torn final line (writer killed mid-append) must not blank the report. */
    }
  }
  lines.close();
  return { records, truncated };
}

/* Shared with askServer.ts so the Ask path and the Python workers write the
   same record shape into the same file. Metering never fails the metered call. */
export function recordUsage(event: {
  use_case: string;
  provider: string;
  model: string;
  outcome: 'ok' | 'error';
  latency_ms: number;
  input_tokens?: number;
  cached_input_tokens?: number;
  output_tokens?: number;
  items?: number;
  detail?: string | null;
}): void {
  try {
    const record = normalizeRecord({ ...event, requests: 1, ts: new Date().toISOString() });
    if (!record) return;
    mkdirSync(dirname(LEDGER_PATH), { recursive: true });
    appendFileSync(LEDGER_PATH, JSON.stringify(record) + '\n');
  } catch {
    /* An unwritable ledger is not a reason to fail an answered question. */
  }
}

const readBody = (req: Connect.IncomingMessage): Promise<string> =>
  new Promise((resolvePromise, reject) => {
    let raw = '';
    req.on('data', (chunk) => {
      raw += chunk;
      if (raw.length > MAX_BODY_BYTES) reject(new Error('request too large'));
    });
    req.on('end', () => resolvePromise(raw));
    req.on('error', reject);
  });

export function usageEndpoint(): Plugin {
  return {
    name: 'manju-usage-endpoint',
    configureServer(server) {
      server.middlewares.use('/api/usage', async (req, res) => {
        const send = (status: number, body: unknown) => {
          res.statusCode = status;
          res.setHeader('Content-Type', 'application/json');
          res.setHeader('Cache-Control', 'no-store');
          res.end(JSON.stringify(body));
        };
        try {
          if (req.method === 'GET') {
            const { records, truncated } = await readLedger(LEDGER_PATH);
            const report: UsageReport = { records, truncated, ledger_path: LEDGER_PATH };
            send(200, report);
            return;
          }
          if (req.method === 'POST') {
            /* Ingest from the browser is intentionally supported: a future
               client-side model call meters through the same door. */
            const parsed = JSON.parse(await readBody(req)) as Record<string, unknown>;
            const record = normalizeRecord(parsed);
            if (!record) {
              send(400, {
                error: { code: 'invalid_request', message: 'expected a usage event object' }
              });
              return;
            }
            recordUsage(record);
            send(202, { accepted: true });
            return;
          }
          if (req.method === 'DELETE') {
            rmSync(LEDGER_PATH, { force: true });
            send(200, { cleared: true });
            return;
          }
          send(405, { error: { code: 'method_not_allowed', message: 'GET, POST or DELETE' } });
        } catch (error) {
          const message = error instanceof Error ? error.message : String(error);
          server.config.logger.warn(`[usage] ${message}`);
          send(500, { error: { code: 'usage_ledger_unavailable', message } });
        }
      });
    }
  };
}
