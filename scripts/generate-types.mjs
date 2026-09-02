#!/usr/bin/env node
/**
 * PulseAI — contract generation pipeline (ADR-012).
 *
 *   FastAPI app  ->  docs/api/openapi.json  ->  packages/contracts/src/generated/api.ts
 *
 * The schema is exported by importing the FastAPI application in-process, so
 * this works without a running server and without a database connection.
 *
 *   node scripts/generate-types.mjs           regenerate
 *   node scripts/generate-types.mjs --check    fail if the committed schema is stale (CI)
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const API_DIR = join(ROOT, 'apps', 'api');
const SCHEMA_PATH = join(ROOT, 'docs', 'api', 'openapi.json');
const TYPES_PATH = join(ROOT, 'packages', 'contracts', 'src', 'generated', 'api.ts');
const CHECK_ONLY = process.argv.includes('--check');

const BANNER = [
  '/**',
  ' * PulseAI API contract — GENERATED FILE, DO NOT EDIT.',
  ' *',
  ' * Regenerate with:  pnpm generate:types',
  ' * Source of truth:  apps/api (FastAPI + Pydantic v2)',
  ' */',
  '',
].join('\n');

function fail(message) {
  console.error(`\x1b[31merror\x1b[0m  ${message}`);
  process.exit(1);
}

function pythonExecutable() {
  const candidates =
    process.platform === 'win32'
      ? [join(API_DIR, '.venv', 'Scripts', 'python.exe'), 'python']
      : [join(API_DIR, '.venv', 'bin', 'python'), 'python3', 'python'];
  return candidates.find((c) => !c.includes('venv') || existsSync(c)) ?? 'python';
}

/** Import the FastAPI app and dump its OpenAPI document to stdout. */
function exportSchema() {
  const python = pythonExecutable();
  const program = [
    'import json, sys',
    'from app.main import create_app',
    'sys.stdout.write(json.dumps(create_app().openapi(), indent=2, sort_keys=True))',
  ].join('; ');

  const result = spawnSync(python, ['-c', program], {
    cwd: API_DIR,
    encoding: 'utf8',
    // Placeholders keep fail-fast config validation happy without touching a real database.
    env: {
      ...process.env,
      ENVIRONMENT: 'local',
      DATABASE_URL: 'postgresql+asyncpg://schema:schema@localhost:5432/schema',
      DIRECT_DATABASE_URL: 'postgresql+psycopg://schema:schema@localhost:5432/schema',
      JWT_SECRET_KEY: 'schema-generation-placeholder-secret-value-not-used',
    },
  });

  if (result.error) fail(`could not run "${python}": ${result.error.message}`);
  if (result.status !== 0) fail(`schema export failed:\n${result.stderr}`);
  return `${result.stdout}\n`;
}

function generateTypes() {
  const result = spawnSync(
    process.platform === 'win32' ? 'pnpm.cmd' : 'pnpm',
    ['exec', 'openapi-typescript', SCHEMA_PATH, '--output', TYPES_PATH, '--root-types'],
    { cwd: ROOT, encoding: 'utf8', stdio: 'inherit' },
  );
  if (result.status !== 0) fail('openapi-typescript failed');
  writeFileSync(TYPES_PATH, BANNER + readFileSync(TYPES_PATH, 'utf8'), 'utf8');
}

const schema = exportSchema();

if (CHECK_ONLY) {
  const committed = existsSync(SCHEMA_PATH) ? readFileSync(SCHEMA_PATH, 'utf8') : '';
  if (committed !== schema) {
    fail(
      'docs/api/openapi.json is out of date with apps/api.\n' +
        '       Run "pnpm generate:types" and commit the result.',
    );
  }
  console.log('\x1b[32mok\x1b[0m     API contract is in sync.');
  process.exit(0);
}

mkdirSync(dirname(SCHEMA_PATH), { recursive: true });
mkdirSync(dirname(TYPES_PATH), { recursive: true });
writeFileSync(SCHEMA_PATH, schema, 'utf8');
console.log(`wrote ${SCHEMA_PATH.replace(ROOT, '.')}`);
generateTypes();
console.log(`wrote ${TYPES_PATH.replace(ROOT, '.')}`);
