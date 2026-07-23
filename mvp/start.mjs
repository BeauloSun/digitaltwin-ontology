#!/usr/bin/env node
/* Manju MVP one-shot launcher.

   Usage (from anywhere):
     node mvp/start.mjs            frontend (:5173) + mock backend (:4000) — the working demo
     node mvp/start.mjs --real     the above PLUS the real backend stack:
                                   Docker PostgreSQL + Neo4j, schema migrations,
                                   FastAPI on :8000 and Resource/Connection projection workers
     node mvp/start.mjs --down     stop the Docker database containers (data volumes are kept)

   Requirements: Node 18+ and npm. For --real: Docker (running) and uv (https://docs.astral.sh/uv/).
   The real API serves a DIFFERENT contract (/api/v1) than the frontend consumes (/api/*, see
   mock_backend/openapi.yaml) — the frontend keeps talking to the mock until an adapter or client
   migration lands. --real exists so backend and frontend development can run side by side.

   Windows note: psycopg async cannot run on the Proactor event loop that Windows Python
   defaults to. Every embedded Python entry below therefore forces a Selector event loop —
   without this the migrations, the API, and the workers all fail with
   "Psycopg cannot use the 'ProactorEventLoop'". */

import { spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import net from 'node:net';
import { dirname, join } from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

const MVP_DIR = dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = join(MVP_DIR, 'frontend');
const MOCK_DIR = join(MVP_DIR, 'mock_backend');
const DB_DIR = join(MVP_DIR, 'manju_database');
const COMPOSE_FILE = join(DB_DIR, 'compose.yaml');
const DB_CONFIG = join(DB_DIR, 'config.local.toml');
const IS_WIN = process.platform === 'win32';

const MOCK_PORT = 4000;   // fixed: frontend/vite.config.ts proxies /api -> :4000
const FRONTEND_PORT = 5173;
const API_PORT = Number(process.env.MANJU_API_PORT || 8000);

// Dev-only defaults, overridable via environment. First run initializes the Docker
// volumes with this password; changing it later requires `docker compose down -v`.
const PG_USER = process.env.MANJU_POSTGRES_USERNAME || 'manju';
const PG_PASSWORD = process.env.MANJU_POSTGRES_PASSWORD || 'manju-dev-password';
const PG_DATABASE = process.env.MANJU_POSTGRES_DATABASE || 'manju';
const NEO4J_USER = process.env.MANJU_NEO4J_USERNAME || 'neo4j';
const NEO4J_PASSWORD = process.env.MANJU_NEO4J_PASSWORD || 'manju-dev-password';
const NEO4J_DATABASE = process.env.MANJU_NEO4J_DATABASE || 'neo4j';
const VECTOR_DIMENSIONS =
  process.env.MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS ||
  process.env.MANJU_EMBEDDING_DIMENSIONS ||
  '3';

const COLORS = {
  mock: 36,
  frontend: 35,
  api: 32,
  worker: 33,
  'connection-worker': 93,
  'semantic-worker': 94,
  docker: 34,
  setup: 90,
};
const children = [];
let shuttingDown = false;

const tag = (name, line) => `\x1b[${COLORS[name] || 37}m[${name}]\x1b[0m ${line}`;
const log = (name, line) => console.log(tag(name, line));

// ---------------------------------------------------------------- process utils

const stripAnsi = (line) => line.replace(/\x1b\[[0-9;]*m/g, '');

function pipeTagged(child, name, onLine) {
  for (const stream of [child.stdout, child.stderr]) {
    if (!stream) continue;
    let buffer = '';
    stream.on('data', (chunk) => {
      buffer += chunk.toString();
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        log(name, line);
        onLine?.(stripAnsi(line));
      }
    });
  }
}

function supervise(name, command, args, options = {}) {
  const { onLine, ...spawnOptions } = options;
  const child = spawn(command, args, { stdio: ['ignore', 'pipe', 'pipe'], ...spawnOptions });
  pipeTagged(child, name, onLine);
  children.push({ name, child });
  child.on('exit', (code) => {
    if (shuttingDown) return;
    log(name, `exited unexpectedly (code ${code}) — stopping everything`);
    shutdown(1);
  });
  return child;
}

function killTree(child) {
  if (child.exitCode !== null || child.signalCode) return;
  if (IS_WIN) spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  else child.kill('SIGTERM');
}

function shutdown(code) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log('\nStopping dev processes… (database containers keep running; use --down to stop them)');
  for (const { child } of children) killTree(child);
  setTimeout(() => process.exit(code), 500).unref();
}

process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));

async function run(name, command, args, options = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { stdio: ['ignore', 'pipe', 'pipe'], ...options });
    pipeTagged(child, name);
    child.on('error', reject);
    child.on('exit', (code) =>
      code === 0 ? resolve() : reject(new Error(`${name}: ${command} exited with code ${code}`)));
  });
}

// ---------------------------------------------------------------- probing utils

// Local servers may bind IPv4 loopback, IPv6 loopback, or both (vite on Windows
// often ends up on [::1] only) — every port/HTTP probe must try both families.

function hostConnects(port, host) {
  return new Promise((resolve) => {
    const socket = net.connect({ port, host });
    socket.once('connect', () => { socket.destroy(); resolve(true); });
    socket.once('error', () => resolve(false));
    socket.setTimeout(1000, () => { socket.destroy(); resolve(false); });
  });
}

async function portFree(port) {
  const [v4, v6] = await Promise.all([hostConnects(port, '127.0.0.1'), hostConnects(port, '::1')]);
  return !v4 && !v6;
}

async function firstFreePort(candidates, label) {
  for (const port of candidates) if (await portFree(port)) return port;
  throw new Error(`no free port for ${label} among ${candidates.join(', ')}`);
}

async function fetchText(url, timeoutMs = 2000) {
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return null;
    return await res.text();
  } catch {
    return null;
  }
}

async function probe(port, path, timeoutMs = 2000) {
  return (await fetchText(`http://127.0.0.1:${port}${path}`, timeoutMs)) ??
    (await fetchText(`http://[::1]:${port}${path}`, timeoutMs));
}

async function waitFor(label, port, path, predicate, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (shuttingDown) throw new Error('shutdown requested');
    const body = await probe(port, path);
    if (body !== null && predicate(body)) return;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`${label} did not become ready within ${timeoutMs / 1000}s (port ${port}${path})`);
}

// ---------------------------------------------------------------- tool checks

function commandWorks(command, args) {
  return spawnSync(command, args, { stdio: 'ignore' }).status === 0;
}

async function ensureNodeModules(dir, name) {
  if (existsSync(join(dir, 'node_modules'))) return;
  log('setup', `${name}: node_modules missing — running npm install`);
  // Single command string + shell: npm is a .cmd on Windows and can't be spawned directly.
  await run('setup', 'npm install', [], { cwd: dir, shell: true });
}

// ---------------------------------------------------------------- docker helpers

function containerMappedPort(container, containerPort) {
  const result = spawnSync('docker', ['port', container, `${containerPort}/tcp`], { encoding: 'utf8' });
  if (result.status !== 0) return null;
  const match = result.stdout.match(/:(\d+)\s*$/m);
  return match ? Number(match[1]) : null;
}

async function resolveDatabasePorts() {
  // Reuse the ports of already-running containers so DSNs always match reality;
  // otherwise pick free host ports (5432 is often taken by a native PostgreSQL).
  const pg = containerMappedPort('manju-mvp-postgresql-1', 5432) ??
    await firstFreePort([5432, 5433, 5434, 5435], 'postgresql');
  const bolt = containerMappedPort('manju-mvp-neo4j-1', 7687) ??
    await firstFreePort([7687, 7688, 7689], 'neo4j bolt');
  const http = containerMappedPort('manju-mvp-neo4j-1', 7474) ??
    await firstFreePort([7474, 7475, 7476], 'neo4j http');
  return { pg, bolt, http };
}

function composeEnv(ports) {
  return {
    ...process.env,
    MANJU_POSTGRES_PORT: String(ports.pg),
    MANJU_NEO4J_BOLT_PORT: String(ports.bolt),
    MANJU_NEO4J_HTTP_PORT: String(ports.http),
    MANJU_POSTGRES_DATABASE: PG_DATABASE,
    MANJU_POSTGRES_USERNAME: PG_USER,
    MANJU_POSTGRES_PASSWORD: PG_PASSWORD,
    MANJU_NEO4J_USERNAME: NEO4J_USER,
    MANJU_NEO4J_PASSWORD: NEO4J_PASSWORD,
  };
}

function backendEnv(ports) {
  return {
    ...process.env,
    MANJU_DATABASE_CONFIG: DB_CONFIG,
    MANJU_POSTGRES_DSN:
      `postgresql://${PG_USER}:${PG_PASSWORD}@127.0.0.1:${ports.pg}/${PG_DATABASE}`,
    MANJU_NEO4J_URI: `bolt://127.0.0.1:${ports.bolt}`,
    MANJU_NEO4J_DATABASE: NEO4J_DATABASE,
    MANJU_NEO4J_USERNAME: NEO4J_USER,
    MANJU_NEO4J_PASSWORD: NEO4J_PASSWORD,
  };
}

// ------------------------------------------------- embedded Python entry points
// (see the Windows note at the top of this file)

const SELECTOR_LOOP_SHIM =
  'import asyncio, sys\n' +
  "if sys.platform == 'win32':\n" +
  '    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())\n';

const migratePy = (database, extra = []) =>
  SELECTOR_LOOP_SHIM +
  'from manju_database.__main__ import main\n' +
  `sys.exit(main(['migrate', '--database', '${database}', '--config', r'${DB_CONFIG}'` +
  extra.map((a) => `, '${a}'`).join('') + ']))\n';

const workerPy = (module) =>
  SELECTOR_LOOP_SHIM +
  `from manju_backend.${module} import main\n` +
  "sys.exit(main(['run']))\n";

const apiPy = (port) =>
  'import asyncio, selectors, sys\n' +
  'import uvicorn\n' +
  'from manju_backend.api.app import create_app\n' +
  `config = uvicorn.Config(create_app(), host='127.0.0.1', port=${port}, log_level='info')\n` +
  'server = uvicorn.Server(config)\n' +
  "loop_factory = (lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())) if sys.platform == 'win32' else None\n" +
  'asyncio.run(server.serve(), loop_factory=loop_factory)\n';

// ---------------------------------------------------------------- start phases

async function startMockAndFrontend() {
  const mockBody = await probe(MOCK_PORT, '/api/org');
  if (mockBody !== null) {
    log('mock', `already running on :${MOCK_PORT} — reusing`);
  } else if (!(await portFree(MOCK_PORT))) {
    throw new Error(`port ${MOCK_PORT} is occupied by something that is not the Manju mock; ` +
      'free it first (the vite proxy hardcodes :4000)');
  } else {
    await ensureNodeModules(MOCK_DIR, 'mock backend');
    supervise('mock', process.execPath, ['server.js'], { cwd: MOCK_DIR });
    await waitFor('mock backend', MOCK_PORT, '/api/org', () => true, 15000);
    log('mock', `ready on http://localhost:${MOCK_PORT}`);
  }

  const frontBody = await probe(FRONTEND_PORT, '/');
  if (frontBody !== null && /manju/i.test(frontBody)) {
    log('frontend', `already running on :${FRONTEND_PORT} — reusing`);
    return FRONTEND_PORT;
  }
  await ensureNodeModules(FRONTEND_DIR, 'frontend');
  const viteBin = join(FRONTEND_DIR, 'node_modules', 'vite', 'bin', 'vite.js');
  // vite auto-bumps the port when 5173 is taken — read the port it actually chose.
  let actualPort = null;
  supervise('frontend', process.execPath, [viteBin], {
    cwd: FRONTEND_DIR,
    onLine: (line) => {
      const match = line.match(/Local:\s+http:\/\/localhost:(\d+)\//);
      if (match) actualPort = Number(match[1]);
    },
  });
  const deadline = Date.now() + 30000;
  while (actualPort === null && Date.now() < deadline && !shuttingDown) {
    await new Promise((r) => setTimeout(r, 250));
  }
  if (actualPort === null) throw new Error('frontend (vite) did not report a local URL within 30s');
  await waitFor('frontend', actualPort, '/', (b) => /manju/i.test(b), 30000);
  log('frontend', `ready on http://localhost:${actualPort}`);
  return actualPort;
}

async function startRealBackend() {
  if (!commandWorks('docker', ['info'])) {
    throw new Error('Docker daemon is not reachable — start Docker Desktop and retry');
  }
  if (!commandWorks('uv', ['--version'])) {
    throw new Error('uv is required for the real backend — install it from https://docs.astral.sh/uv/');
  }

  const ports = await resolveDatabasePorts();
  log('docker', `postgresql -> 127.0.0.1:${ports.pg}, neo4j -> bolt :${ports.bolt} / browser :${ports.http}`);
  await run('docker', 'docker', ['compose', '-f', COMPOSE_FILE, 'up', '-d', '--wait'],
    { cwd: DB_DIR, env: composeEnv(ports) });

  const env = backendEnv(ports);
  const uvRun = ['run', '--project', MVP_DIR, 'python', '-c'];
  log('setup', 'migrating PostgreSQL schema…');
  await run('setup', 'uv', [...uvRun, migratePy('postgresql')], { cwd: MVP_DIR, env });
  log('setup', `migrating Neo4j schema (vector dimensions: ${VECTOR_DIMENSIONS})…`);
  await run('setup', 'uv',
    [...uvRun, migratePy('neo4j', ['--vector-dimensions', VECTOR_DIMENSIONS])],
    { cwd: MVP_DIR, env });

  const health = await probe(API_PORT, '/health');
  if (health !== null && health.includes('"ok"')) {
    log('api', `already running on :${API_PORT} — reusing`);
  } else if (!(await portFree(API_PORT))) {
    throw new Error(`port ${API_PORT} is occupied by something that is not the Manju API ` +
      '(set MANJU_API_PORT to use another port)');
  } else {
    supervise('api', 'uv', [...uvRun, apiPy(API_PORT)], { cwd: MVP_DIR, env });
    await waitFor('real API', API_PORT, '/health', (b) => b.includes('"ok"'), 60000);
    log('api', `ready on http://127.0.0.1:${API_PORT} (Swagger: /docs)`);
  }

  supervise('worker', 'uv', [...uvRun, workerPy('resource_projection_cli')], { cwd: MVP_DIR, env });
  log('worker', 'resource projection worker polling');
  supervise('connection-worker', 'uv',
    [...uvRun, workerPy('connection_projection_cli')], { cwd: MVP_DIR, env });
  log('connection-worker', 'connection projection worker polling');
  if (process.env.MANJU_EMBEDDING_ENDPOINT) {
    supervise('semantic-worker', 'uv', [...uvRun, workerPy('semantic_projection_cli')], { cwd: MVP_DIR, env });
    log('semantic-worker', 'semantic projection worker polling (embedding endpoint configured)');
  }
  return ports;
}

async function down() {
  const ports = await resolveDatabasePorts();
  await run('docker', 'docker', ['compose', '-f', COMPOSE_FILE, 'down'],
    { cwd: DB_DIR, env: composeEnv(ports) });
  console.log('Database containers stopped. Data volumes are preserved ' +
    '(remove with: docker compose -f mvp/manju_database/compose.yaml down -v).');
}

// ---------------------------------------------------------------- entry

async function main() {
  const args = new Set(process.argv.slice(2));
  if (args.has('--help') || args.has('-h')) {
    console.log('node start.mjs [--real | --down]\n' +
      '  (no flag)  frontend :5173 + mock backend :4000\n' +
      '  --real     also start Docker databases, run migrations, real API :8000 + projection workers\n' +
      '  --down     stop the Docker database containers');
    return;
  }
  if (args.has('--down')) {
    await down();
    return;
  }

  const real = args.has('--real');
  const frontendPort = await startMockAndFrontend();
  const ports = real ? await startRealBackend() : null;

  console.log('\n──────────────────────────────────────────────');
  console.log(`  Frontend       http://localhost:${frontendPort}`);
  console.log(`  Mock API       http://localhost:${MOCK_PORT}/api/org`);
  if (ports) {
    console.log(`  Real API       http://127.0.0.1:${API_PORT}/docs`);
    console.log(`  Neo4j browser  http://localhost:${ports.http}  (user: ${NEO4J_USER})`);
    console.log(`  PostgreSQL     127.0.0.1:${ports.pg}  (db: ${PG_DATABASE}, user: ${PG_USER})`);
  }
  console.log('──────────────────────────────────────────────');
  if (children.length === 0) {
    console.log('Everything was already running — nothing to supervise, exiting.');
    process.exit(0);
  }
  console.log('Ctrl+C stops the dev processes (database containers stay up; --down stops them).\n');
}

main().catch((error) => {
  console.error(`\nstart.mjs failed: ${error.message}`);
  shutdown(1);
  setTimeout(() => process.exit(1), 600);
});
