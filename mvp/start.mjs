#!/usr/bin/env node
/* Manju MVP one-shot launcher — the real stack IS the demo.

   Usage (from anywhere):
     node mvp/start.mjs            everything: Docker PostgreSQL + MongoDB + MinIO +
                                   Neo4j + Ollama embeddings, storage checks, schema
                                   migrations, FastAPI on :8000, the four projection
                                   workers, and the frontend on :5173 (vite proxies
                                   /api/v1 and /health to the API — same origin, no CORS)
     node mvp/start.mjs --seed     the above, then seed the "Mock Cement Factory" demo
                                   dataset through the public modeling API (idempotent)
     node mvp/start.mjs --down     stop the Docker database containers (data volumes are kept)

LLM Credential setup:
      1. mvp/.env — the one secret:
      DASHSCOPE_API_KEY=<their own DashScope key>
      
      2. mvp/manju_database/.env — non-secret LLM/search config (exact content of yours):

      MANJU_EMBEDDING_ENDPOINT=http://127.0.0.1:11434/v1/embeddings
      MANJU_EMBEDDING_MODEL=qwen3-embedding:0.6b
      MANJU_EMBEDDING_DIMENSIONS=1024
      MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS=1024
      MANJU_SUMMARY_ENDPOINT=https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions
      MANJU_SUMMARY_MODEL=qwen3.6-plus

   (--real is accepted as a no-op for muscle memory; the split no longer exists —
   mvp/mock_backend was retired once the frontend moved onto /api/v1.)

   Requirements: Node 18+, npm, Docker (running) and uv (https://docs.astral.sh/uv/).
   Secrets: put DASHSCOPE_API_KEY in mvp/.env to enable Semantic Card summaries
   (mapped onto MANJU_SUMMARY_API_KEY below); embeddings run locally via Ollama.

   Windows note: psycopg async cannot run on the Proactor event loop that Windows Python
   defaults to. Every embedded Python entry below therefore forces a Selector event loop —
   without this the migrations, the API, and the workers all fail with
   "Psycopg cannot use the 'ProactorEventLoop'". */

import { spawn, spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import net from 'node:net';
import { dirname, join, resolve } from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

const MVP_DIR = dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = join(MVP_DIR, 'frontend');
const DB_DIR = join(MVP_DIR, 'manju_database');
const COMPOSE_FILE = join(DB_DIR, 'compose.yaml');
const DB_CONFIG = join(DB_DIR, 'config.local.toml');
const DB_ENV = join(DB_DIR, '.env');
const IS_WIN = process.platform === 'win32';

export function loadLocalEnvironment(path) {
  if (!existsSync(path)) return;
  const lines = readFileSync(path, 'utf8').split(/\r?\n/);
  for (const [index, line] of lines.entries()) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const separator = line.indexOf('=');
    const key = line.slice(0, separator).trim();
    if (separator < 1 || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(key)) {
      throw new Error(`invalid environment assignment in ${path} at line ${index + 1}`);
    }
    if (process.env[key] !== undefined) continue;
    const raw = line.slice(separator + 1).trim();
    process.env[key] = parseEnvironmentValue(raw, path, index + 1);
  }
}

export function parseEnvironmentValue(raw, path, lineNumber) {
  if (!raw) return '';
  const quote = raw[0];
  if (quote !== "'" && quote !== '"') return parseUnquotedEnvironmentValue(raw);

  const parsed = parseQuotedEnvironmentValue(raw, quote);
  if (parsed === null) {
    throw new Error(`unterminated environment value in ${path} at line ${lineNumber}`);
  }
  const remainder = raw.slice(parsed.endIndex + 1).trim();
  if (remainder && !remainder.startsWith('#')) {
    throw new Error(`invalid quoted environment value in ${path} at line ${lineNumber}`);
  }
  return parsed.value;
}

function parseUnquotedEnvironmentValue(raw) {
  for (let index = 0; index < raw.length; index += 1) {
    if (raw[index] === '#' && index > 0 && /\s/.test(raw[index - 1])) {
      return raw.slice(0, index).trimEnd();
    }
  }
  return raw.trimEnd();
}

function parseQuotedEnvironmentValue(raw, quote) {
  let value = '';
  for (let index = 1; index < raw.length; index += 1) {
    const character = raw[index];
    if (character === quote) return { value, endIndex: index };
    if (character !== '\\') {
      value += character;
      continue;
    }

    const next = raw[index + 1];
    if (next === undefined) {
      value += character;
      continue;
    }
    if (quote === "'") {
      if (next === "'") {
        value += next;
        index += 1;
      } else {
        // Compose treats single-quoted values literally. In particular, `\\`
        // remains two backslashes instead of being folded to one.
        value += character;
      }
      continue;
    }

    const escaped = {
      '"': '"',
      '\\': '\\',
      n: '\n',
      r: '\r',
      t: '\t',
    }[next];
    if (escaped === undefined) {
      value += character + next;
    } else {
      value += escaped;
    }
    index += 1;
  }
  return null;
}

// Parent-process values take precedence, while the ignored local files make the
// documented one-shot launcher use the same credentials as manual uv/Compose commands.
// mvp/.env holds user secrets (e.g. DASHSCOPE_API_KEY); manju_database/.env holds
// the stack configuration.
loadLocalEnvironment(join(MVP_DIR, '.env'));
loadLocalEnvironment(DB_ENV);

// The Semantic Card summary provider takes an OpenAI-compatible bearer key via
// MANJU_SUMMARY_API_KEY. Map the user's DASHSCOPE_API_KEY onto it so the key
// lives in exactly one file.
if (!process.env.MANJU_SUMMARY_API_KEY && process.env.DASHSCOPE_API_KEY) {
  process.env.MANJU_SUMMARY_API_KEY = process.env.DASHSCOPE_API_KEY;
}

// One AI spend ledger for the whole workspace: the API, every worker, and the
// frontend dev server append to it, and the topbar AI usage dashboard reads it.
// Absolute so each child process resolves the same file regardless of its cwd.
if (!process.env.MANJU_USAGE_LEDGER_PATH) {
  process.env.MANJU_USAGE_LEDGER_PATH = join(MVP_DIR, '.manju', 'ai-usage.jsonl');
}

const FRONTEND_PORT = 5173;
const API_PORT = Number(process.env.MANJU_API_PORT || 8000);

// Dev-only defaults, overridable via environment. First run initializes the Docker
// volumes with this password; changing it later requires `docker compose down -v`.
const PG_USER = process.env.MANJU_POSTGRES_USERNAME || 'manju';
const PG_PASSWORD = process.env.MANJU_POSTGRES_PASSWORD || 'manju-dev-password';
const PG_DATABASE = process.env.MANJU_POSTGRES_DATABASE || 'manju';
const MONGODB_USER = process.env.MANJU_MONGODB_USERNAME || 'manju';
const MONGODB_PASSWORD = process.env.MANJU_MONGODB_PASSWORD || 'manju-dev-password';
const MONGODB_DATABASE = process.env.MANJU_MONGODB_DATABASE || 'manju';
const S3_ACCESS_KEY_ID = process.env.MANJU_S3_ACCESS_KEY_ID || 'manju-local';
const S3_SECRET_ACCESS_KEY =
  process.env.MANJU_S3_SECRET_ACCESS_KEY || 'manju-dev-object-password';
const S3_BUCKET = process.env.MANJU_S3_BUCKET || 'manju-content';
const S3_REGION = process.env.MANJU_S3_REGION || 'us-east-1';
const NEO4J_USER = process.env.MANJU_NEO4J_USERNAME || 'neo4j';
const NEO4J_PASSWORD = process.env.MANJU_NEO4J_PASSWORD || 'manju-dev-password';
const NEO4J_DATABASE = process.env.MANJU_NEO4J_DATABASE || 'neo4j';
const VECTOR_DIMENSIONS =
  process.env.MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS ||
  process.env.MANJU_EMBEDDING_DIMENSIONS ||
  '3';

const COLORS = {
  seed: 36,
  frontend: 35,
  api: 32,
  worker: 33,
  'connection-worker': 93,
  'card-worker': 95,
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
  const mongodb = containerMappedPort('manju-mvp-mongodb-1', 27017) ??
    await firstFreePort([27017, 27018, 27019, 27020], 'mongodb');
  const minioApi = containerMappedPort('manju-mvp-minio-1', 9000) ??
    await firstFreePort([9000, 9010, 9020, 9030], 'minio api');
  const minioConsole = containerMappedPort('manju-mvp-minio-1', 9001) ??
    await firstFreePort([9001, 9011, 9021, 9031], 'minio console');
  const bolt = containerMappedPort('manju-mvp-neo4j-1', 7687) ??
    await firstFreePort([7687, 7688, 7689], 'neo4j bolt');
  const http = containerMappedPort('manju-mvp-neo4j-1', 7474) ??
    await firstFreePort([7474, 7475, 7476], 'neo4j http');
  const pgweb = containerMappedPort('manju-mvp-pgweb-1', 8081) ??
    await firstFreePort([8081, 8082, 8083, 8084], 'pgweb');
  return { pg, mongodb, minioApi, minioConsole, bolt, http, pgweb };
}

function composeEnv(ports) {
  return {
    ...process.env,
    MANJU_POSTGRES_PORT: String(ports.pg),
    MANJU_MONGODB_PORT: String(ports.mongodb),
    MANJU_MINIO_API_PORT: String(ports.minioApi),
    MANJU_MINIO_CONSOLE_PORT: String(ports.minioConsole),
    MANJU_NEO4J_BOLT_PORT: String(ports.bolt),
    MANJU_NEO4J_HTTP_PORT: String(ports.http),
    MANJU_PGWEB_PORT: String(ports.pgweb),
    MANJU_POSTGRES_DATABASE: PG_DATABASE,
    MANJU_POSTGRES_USERNAME: PG_USER,
    MANJU_POSTGRES_PASSWORD: PG_PASSWORD,
    MANJU_MONGODB_DATABASE: MONGODB_DATABASE,
    MANJU_MONGODB_USERNAME: MONGODB_USER,
    MANJU_MONGODB_PASSWORD: MONGODB_PASSWORD,
    MANJU_S3_BUCKET: S3_BUCKET,
    MANJU_S3_REGION: S3_REGION,
    MANJU_S3_ACCESS_KEY_ID: S3_ACCESS_KEY_ID,
    MANJU_S3_SECRET_ACCESS_KEY: S3_SECRET_ACCESS_KEY,
    MANJU_NEO4J_USERNAME: NEO4J_USER,
    MANJU_NEO4J_PASSWORD: NEO4J_PASSWORD,
  };
}

const uriComponent = (value) => encodeURIComponent(value)
  .replace(/[!'()*]/g, (character) =>
    `%${character.charCodeAt(0).toString(16).toUpperCase()}`);

function backendEnv(ports) {
  return {
    ...process.env,
    MANJU_DATABASE_CONFIG: DB_CONFIG,
    MANJU_POSTGRES_DSN:
      `postgresql://${PG_USER}:${PG_PASSWORD}@127.0.0.1:${ports.pg}/${PG_DATABASE}`,
    MANJU_MONGODB_URI:
      `mongodb://${uriComponent(MONGODB_USER)}:${uriComponent(MONGODB_PASSWORD)}` +
      `@127.0.0.1:${ports.mongodb}/${uriComponent(MONGODB_DATABASE)}?authSource=admin`,
    MANJU_MONGODB_DATABASE: MONGODB_DATABASE,
    MANJU_S3_ENDPOINT_URL: `http://127.0.0.1:${ports.minioApi}`,
    MANJU_S3_BUCKET: S3_BUCKET,
    MANJU_S3_REGION: S3_REGION,
    MANJU_S3_ACCESS_KEY_ID: S3_ACCESS_KEY_ID,
    MANJU_S3_SECRET_ACCESS_KEY: S3_SECRET_ACCESS_KEY,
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

const checkPy = (database) =>
  SELECTOR_LOOP_SHIM +
  'from manju_database.__main__ import main\n' +
  `sys.exit(main(['check', '--database', '${database}', '--config', r'${DB_CONFIG}']))\n`;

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

async function startFrontend() {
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
  log(
    'docker',
    `postgresql :${ports.pg}, mongodb :${ports.mongodb}, ` +
    `minio api :${ports.minioApi} / console :${ports.minioConsole}, ` +
    `neo4j bolt :${ports.bolt} / browser :${ports.http}`,
  );
  await run('docker', 'docker', ['compose', '-f', COMPOSE_FILE, 'up', '-d', '--wait'],
    { cwd: DB_DIR, env: composeEnv(ports) });
  await run(
    'docker',
    'docker',
    ['compose', '-f', COMPOSE_FILE, 'run', '--rm', 'minio-bucket-init'],
    { cwd: DB_DIR, env: composeEnv(ports) },
  );
  await run(
    'docker',
    'docker',
    ['compose', '-f', COMPOSE_FILE, 'run', '--rm', 'embedding-model-init'],
    { cwd: DB_DIR, env: composeEnv(ports) },
  );

  const env = backendEnv(ports);
  const uvRun = ['run', '--project', MVP_DIR, 'python', '-c'];
  log('setup', 'checking MongoDB document storage…');
  await run('setup', 'uv', [...uvRun, checkPy('mongodb')], { cwd: MVP_DIR, env });
  log('setup', 'checking MinIO/S3 object storage and bucket…');
  await run('setup', 'uv', [...uvRun, checkPy('s3')], { cwd: MVP_DIR, env });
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
  if (process.env.MANJU_SUMMARY_ENDPOINT || process.env.MANJU_SUMMARY_MODEL) {
    supervise('card-worker', 'uv',
      [...uvRun, workerPy('semantic_card_cli')], { cwd: MVP_DIR, env });
    log('card-worker', 'Semantic Card generation/projection polling (Summary endpoint configured)');
  }
  if (process.env.MANJU_EMBEDDING_ENDPOINT) {
    supervise('semantic-worker', 'uv', [...uvRun, workerPy('semantic_projection_cli')], { cwd: MVP_DIR, env });
    log('semantic-worker', 'semantic projection worker polling (embedding endpoint configured)');
  }
  return ports;
}

async function seedDemo() {
  log('seed', 'replaying the demo dataset through the modeling API…');
  await run('seed', process.execPath, [join(MVP_DIR, 'scripts', 'seed_demo.mjs')], {
    cwd: MVP_DIR,
    env: { ...process.env, MANJU_API_URL: `http://127.0.0.1:${API_PORT}` },
  });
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
    console.log('node start.mjs [--seed | --down]\n' +
      '  (no flag)  Docker storage, migrations/checks, API :8000, projection workers, frontend :5173\n' +
      '  --seed     the above, then seed the demo dataset through the modeling API (idempotent)\n' +
      '  --down     stop the Docker database containers');
    return;
  }
  if (args.has('--down')) {
    await down();
    return;
  }

  const frontendPort = await startFrontend();
  const ports = await startRealBackend();
  if (args.has('--seed')) await seedDemo();

  console.log('\n──────────────────────────────────────────────');
  console.log(`  Frontend       http://localhost:${frontendPort}`);
  console.log(`  API            http://127.0.0.1:${API_PORT}/docs`);
  console.log(`  Neo4j browser  http://localhost:${ports.http}  (user: ${NEO4J_USER})`);
  console.log(`  PostgreSQL     127.0.0.1:${ports.pg}  (db: ${PG_DATABASE}, user: ${PG_USER})`);
  console.log(`  SQL worksheet  http://localhost:${ports.pgweb}  (pgweb, read/write)`);
  console.log(`  MongoDB        127.0.0.1:${ports.mongodb}  (db: ${MONGODB_DATABASE})`);
  console.log(`  MinIO API      http://127.0.0.1:${ports.minioApi}  (bucket: ${S3_BUCKET})`);
  console.log(`  MinIO console  http://127.0.0.1:${ports.minioConsole}`);
  console.log('──────────────────────────────────────────────');
  if (children.length === 0) {
    console.log('Everything was already running — nothing to supervise, exiting.');
    process.exit(0);
  }
  console.log('Ctrl+C stops the dev processes (database containers stay up; --down stops them).\n');
}

const invokedPath = process.argv[1] ? resolve(process.argv[1]) : null;
if (invokedPath === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(`\nstart.mjs failed: ${error.message}`);
    shutdown(1);
    setTimeout(() => process.exit(1), 600);
  });
}
