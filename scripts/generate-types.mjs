#!/usr/bin/env node
/**
 * Salience — contract generation pipeline (ADR-012).
 *
 *   FastAPI app  ->  docs/api/openapi.json  ->  packages/contracts/src/generated/api.ts
 *
 * The schema is exported by importing the FastAPI application in-process, so
 * this works without a running server and without a database connection.
 *
 *   node scripts/generate-types.mjs           regenerate
 *   node scripts/generate-types.mjs --check    fail if the committed schema is stale (CI)
 *
 * The TypeScript step calls openapi-typescript's Node API rather than shelling
 * out to its CLI through pnpm. That is not a style preference — see the comment
 * above generateTypes().
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import openapiTS, { COMMENT_HEADER, astToString } from 'openapi-typescript';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const API_DIR = join(ROOT, 'apps', 'api');
const SCHEMA_PATH = join(ROOT, 'docs', 'api', 'openapi.json');
const TYPES_PATH = join(ROOT, 'packages', 'contracts', 'src', 'generated', 'api.ts');
const CHECK_ONLY = process.argv.includes('--check');

const BANNER = [
  '/**',
  ' * Salience API contract — GENERATED FILE, DO NOT EDIT.',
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

  // Spawning python is safe without a shell on every platform: the venv path
  // resolves to a real .exe on Windows, not a .cmd shim.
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

  // Normalise line endings. Python's stdout is in text mode, so on Windows it
  // translates every \n into \r\n; on Linux it does not. Without this the
  // committed schema would flip line endings depending on who regenerated it,
  // and `--check` would fail forever on Windows — comparing CRLF output against
  // a checkout that .gitattributes pins to LF.
  return `${result.stdout.replace(/\r\n/g, '\n')}\n`;
}

/**
 * Render the schema to TypeScript, in this process.
 *
 * This used to run `pnpm exec openapi-typescript` with `cwd` set to the
 * repository root — but `openapi-typescript` was a dependency of
 * `packages/contracts`, not of the root. pnpm does not hoist a workspace
 * package's dependencies to the root bin directory, so the binary was not on
 * the path `pnpm exec` searches and the command failed before it ever saw the
 * schema. The root now declares the dependency, because this file imports it.
 *
 * The failure was invisible for a second reason worth keeping in mind: the old
 * code tested only `result.status !== 0` and reported a fixed string, throwing
 * away `result.stderr` and `result.error`. Every possible cause — a missing
 * binary, an invalid schema, a spawn that never started — produced the same
 * five words. Errors are now reported with what actually happened.
 *
 * Calling the Node API rather than the CLI removes the subprocess entirely,
 * along with the shell quoting and platform differences that come with it. It
 * is what the CLI does internally — including `COMMENT_HEADER`, re-used here
 * rather than retyped — so the emitted file is byte-identical to the CLI's.
 */
async function generateTypes() {
  const ast = await openapiTS(pathToFileURL(SCHEMA_PATH), { rootTypes: true });
  writeFileSync(TYPES_PATH, BANNER + COMMENT_HEADER + astToString(ast), 'utf8');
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

try {
  await generateTypes();
} catch (error) {
  // Surface what actually went wrong. The previous version collapsed every
  // failure into one sentence, which is how a spawn error spent an evening
  // looking like a schema error.
  fail(`openapi-typescript failed:\n${error?.stack ?? error}`);
}

console.log(`wrote ${TYPES_PATH.replace(ROOT, '.')}`);
