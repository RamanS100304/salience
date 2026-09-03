#!/usr/bin/env bash
# Starts the FastAPI backend and the Next.js frontend together (macOS / Linux / WSL).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

[ -x apps/api/.venv/bin/uvicorn ] || { echo "Backend virtualenv missing. Run: make bootstrap"; exit 1; }
[ -f apps/api/.env ]              || { echo "apps/api/.env missing. Copy apps/api/.env.example."; exit 1; }

cleanup() { echo; echo "Shutting down…"; kill 0; }
trap cleanup EXIT INT TERM

( cd apps/api && ./.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 ) &
pnpm --filter @salience/web dev &
wait
