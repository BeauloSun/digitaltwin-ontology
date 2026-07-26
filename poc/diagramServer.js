/* Dev-server endpoint: POST/GET /api/diagram.

   The POC is a static app, so the browser cannot write to the repo on its own.
   This middleware gives the Save button somewhere to put the edited system
   diagram — `poc/src/data/diagram.json`, which the app imports as its baseline.
   That file is a normal tracked file: commit it and the diagram travels with the
   repo instead of living in one person's browser.

   Same shape as the MVP's usage/ask dev plugins: dev-only, no build output. */

import { readFile, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const DIAGRAM_FILE = resolve(HERE, 'src', 'data', 'diagram.json');
const REL = 'poc/src/data/diagram.json';

/* the only keys that may be written — anything else in the body is dropped */
const SHAPE = {
  positions: 'object', customNodes: 'array', nodeEdits: 'object',
  removedNodes: 'object', customEdges: 'array', removedEdges: 'object'
};
const MAX_BODY = 4_000_000;

const send = (res, status, body) => {
  res.statusCode = status;
  res.setHeader('content-type', 'application/json');
  res.end(JSON.stringify(body));
};

/* keep only known keys, and only when they carry the expected container type */
function clean(input) {
  const out = {};
  for (const [key, kind] of Object.entries(SHAPE)) {
    const v = input[key];
    if (kind === 'array') out[key] = Array.isArray(v) ? v : [];
    else out[key] = v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  }
  return out;
}

export function diagramServer() {
  return {
    name: 'manju-diagram-store',
    config() {
      /* src/data/diagram.json is imported by the app, so letting the watcher see
         our own write would bounce the page on every save */
      return { server: { watch: { ignored: ['**/src/data/diagram.json'] } } };
    },
    configureServer(server) {
      server.middlewares.use('/api/diagram', (req, res) => {
        if (req.method === 'GET') {
          readFile(DIAGRAM_FILE, 'utf8')
            .then((text) => send(res, 200, JSON.parse(text)))
            .catch(() => send(res, 404, { ok: false, error: 'no saved diagram' }));
          return;
        }
        if (req.method !== 'POST') { send(res, 405, { ok: false, error: 'use GET or POST' }); return; }

        let body = '';
        let overflow = false;
        req.on('data', (chunk) => {
          body += chunk;
          if (body.length > MAX_BODY) { overflow = true; req.destroy(); }
        });
        req.on('end', async () => {
          if (overflow) { send(res, 413, { ok: false, error: 'diagram too large' }); return; }
          let payload;
          try {
            const parsed = JSON.parse(body);
            if (!parsed || typeof parsed !== 'object') throw new Error('expected an object');
            payload = { manju: 'system-design', version: 1, savedAt: new Date().toISOString(), ...clean(parsed) };
          } catch (e) {
            send(res, 400, { ok: false, error: String((e && e.message) || e) });
            return;
          }
          try {
            await writeFile(DIAGRAM_FILE, JSON.stringify(payload, null, 2) + '\n', 'utf8');
            server.config.logger.info(`  diagram saved → ${REL}`, { timestamp: true });
            send(res, 200, { ok: true, savedAt: payload.savedAt, file: REL });
          } catch (e) {
            send(res, 500, { ok: false, error: String((e && e.message) || e) });
          }
        });
      });
    }
  };
}
