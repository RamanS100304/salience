# Salience

**Explainable AI Mental Health Conversation Analytics Platform**

Salience analyses conversational text for distress and emotion signals, and shows
which words drove every prediction. It is a decision-support and research tool:
it does not diagnose, and it does not replace a clinician.

> Salience is a decision-support and research tool. Its output is not a diagnosis
> and must not be used as a substitute for professional clinical judgement.

---

## Status

|                    |                                                                                   |
| ------------------ | --------------------------------------------------------------------------------- |
| **Current module** | M7 — Reports (M7a API, M7b web), delivered for acceptance                         |
| **Next module**    | M8 — Search & filters                                                             |
| **AI provider**    | `mock` (deterministic). MentalBERT lands in Semester 2 behind the same interface. |

---

## Quick start

Full walkthrough, including the Neon database: **[`docs/SETUP.md`](docs/SETUP.md)**.

```powershell
.\scripts\bootstrap.ps1     # install everything, generate a JWT secret
# → fill in the two Neon URLs in apps/api/.env
.\scripts\migrate.ps1       # create the schema
.\scripts\seed.ps1          # three demo accounts, one per role (-Demo: and a dataset)
.\scripts\dev.ps1           # API on :8000, web on :3000
```

Sign in at <http://localhost:3000/login> with any of the seeded accounts —
`admin@salience.example.com`, `researcher@salience.example.com`, or
`reviewer@salience.example.com` — using the password `seed.ps1` prints.

macOS / Linux: `make bootstrap`, `make migrate`, `make dev`.

If anything refuses to start, run `.\scripts\doctor.ps1`. It exercises every
startup step and writes a redacted report to `logs\doctor.log`.

---

## Repository layout

```
salience/
├── apps/
│   ├── api/            FastAPI · Clean Architecture · SQLAlchemy 2.0 · Alembic
│   └── web/            Next.js 15 App Router · TypeScript · Tailwind · shadcn/ui
├── packages/
│   └── contracts/      TypeScript types generated from the API's OpenAPI schema
├── scripts/            Cross-platform task runners
├── docs/               Architecture, setup, committed OpenAPI snapshot
└── .github/workflows/  Lint · type-check · test · contract-drift
```

---

## The three ideas that shape this codebase

**1. The AI is behind an interface, and only behind an interface.**
`apps/api/app/ai/` is the only package permitted to import a model. Everything
upstream depends on `AnalysisResult`, a Pydantic contract. Swapping the mock
providers for fine-tuned MentalBERT in Semester 2 means writing three classes,
adding three registry entries, and changing one environment variable. No router,
service, repository, component, hook, or chart is touched.

**2. One contract, two languages.**
The FastAPI schema generates `packages/contracts`, which the frontend imports.
The eight approved emotion labels are declared once, in
`apps/api/app/ai/labels.py`, and arrive in TypeScript as a closed union — so a
chart palette that forgets an emotion is a compile error, not a blank slice. CI
fails any pull request where the two have drifted.

**3. A stolen session dies on first reuse.**
Every login opens a refresh-token _family_; each refresh revokes the token it
was given and issues a successor in the same family. Presenting an
already-revoked token therefore means it was replayed, so the whole family is
revoked and the audit trail records it. That turns a stolen refresh token from
indefinite access into one successful use followed by a forced sign-out.

**4. Predictions are immutable and attributed.**
A prediction is never updated. Re-analysis inserts a new row bound to a new
model version, so a report generated in October still shows what the model said
in October. Every prediction surface names the model that produced it.

---

## Architecture

The binding decisions live in
**[`docs/00-architecture.md`](docs/00-architecture.md)** — seventeen ADRs
covering token transport, the inference contract, the AI abstraction, primary
keys, deletion, the database topology, storage, and PDF rendering. Read the ADR
table before changing anything structural.

Layering, enforced in review:

```
Router  →  Service  →  Repository  →  Model
   ↓         ↓
 HTTP    domain logic, authorization, transactions, audit
```

- A router never imports a repository or an ORM model.
- A service never imports `fastapi`.
- A repository never contains business rules.
- Nothing outside `app/ai/` imports `torch`, `transformers`, `captum`, or `lime`.
- Transactions belong to the service layer.

On the frontend: `app/` is routing and data-fetch orchestration only; real UI
lives in `features/` and `components/`. React Query owns server state, Zustand
owns UI state, and the two never mix. Every list view ships four states —
loading, empty, error, populated.

---

## Tech stack

**Backend** — Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2.0 (async) ·
Alembic · asyncpg + psycopg · structlog · pytest · ruff · mypy `--strict`

**Frontend** — Next.js 15 (App Router, RSC) · React 19 · TypeScript (strict,
`noUncheckedIndexedAccess`) · Tailwind CSS · shadcn/ui · Framer Motion · React
Query · Zustand · Zod · Recharts

**Data** — Neon PostgreSQL 16, one branch per environment

**Deployment** — Vercel (web) · Render native Python runtime (API) · no
containers

---

## Roadmap

|         | Module                                      | Status     |
| ------- | ------------------------------------------- | ---------- |
| M0      | Foundation                                  | ✅         |
| M1      | Authentication & RBAC                       | ✅         |
| M2      | App shell & navigation                      | ✅         |
| M3      | Conversation manager                        | ✅         |
| M4      | AI service layer                            | ✅         |
| M5      | Conversation analysis (M5a backend, M5b UI) | ✅         |
| M6      | Analytics & dashboard (M6a backend, M6b UI) | ✅         |
| M7      | Reports (M7a backend, M7b UI)               | 🟡         |
| M8      | Search & filters                            |            |
| M9      | Settings & governance                       |            |
| M10     | Hardening & deploy                          |            |
| M11–M16 | MentalBERT, Captum/LIME, evaluation, thesis | Semester 2 |

---

## Ethics

Subjects are **pseudonymous by schema**: the database has no name, email, or
contact field anywhere. The privacy surface is removed rather than managed.
Every analysis surface and every export carries the decision-support disclaimer,
and the word "diagnosis" appears nowhere in the interface.
