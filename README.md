# Salience

**Explainable AI Mental Health Conversation Analytics Platform**

Capstone project **CPG 2026-209**: _An Explainable BERT-Encoded Model for Mental Risk Identification_

Computer Science and Engineering Department, Thapar Institute of Engineering and Technology, Patiala · December 2026

| Team member         | Roll number |
| ------------------- | ----------- |
| Abhimanyuveer Singh | 102317072   |
| Abhay Goyal         | 102303098   |
| Ramandeep Singh     | 102317079   |
| Akshat Goyal        | 102303839   |
| Swaroop Vashisht    | 102303249   |

Mentor: **Dr. Ashutosh Aggarwal**, Assistant Professor

Salience analyses conversational text for distress and emotion signals, and shows
which words drove every prediction. It is a decision-support and research tool:
it does not diagnose, and it does not replace a clinician.

> Salience is a decision-support and research tool. Its output is not a diagnosis
> and must not be used as a substitute for professional clinical judgement.

![The conversation workspace: a message rated High risk, with Sadness and Despair, and the words that drove the rating highlighted](docs/screenshots/workspace.png)

---

## Results

Two fine-tuned `bert-base-uncased` models, one for suicide risk (High / Medium / Low)
and one for eight emotions, with word-level explanations by occlusion. Full method
and evaluation are in the project report.

| What was measured                                                     | Result                                                               |
| --------------------------------------------------------------------- | -------------------------------------------------------------------- |
| Risk, Kaggle test set (in-domain)                                     | ROC-AUC 0.991; BERT + CNN tied plain BERT, so plain BERT was shipped |
| Risk, 2,676 posts rated by clinicians (C-SSRS v2)                     | ROC-AUC 0.733 → **0.834** after contrastive training                 |
| Supportive posts wrongly rated High                                   | 41% → **16%**                                                        |
| Explanation check: risk drop when the 3 highlighted words are removed | **0.26**, against 0.01 for 3 random words                            |
| Despair score, suicidal vs supportive posts                           | ROC-AUC 0.795                                                        |
| Analysis time on a laptop CPU                                         | about 1.3 s for a 25-word message                                    |
| Automated checks                                                      | 1,199 back-end, 440 front-end, 280 end-to-end                        |

Known limits, also shown in the app's Model information page: negated sentences
("I'm not going to…"), danger to a third person, emoji-only messages and Hinglish
are handled poorly.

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

### Running with the trained models

The model weights are **not in this repository** (about 438 MB each). Without them
the app runs on the built-in mock (`AI_PROVIDER=mock`), which returns results in
the same format. To run the real models, download the `models` folder from **[Google Drive](https://drive.google.com/drive/folders/1n6p9gtyG6n7JKlIKCPnF48P5w29HRBtr?usp=sharing)** (about 0.9 GB) and place it as:

```
models/
├── risk_v3_aug/          config.json · model.safetensors · tokenizer files
├── emotion_v5/           config.json · model.safetensors · tokenizer files
├── model_card_v5.json    cut-offs (High ≥ 0.95, Medium ≥ 0.18), labels, limitations
└── model_info_v5.json    notes shown on the Model information page
```

then, in `apps/api`:

```powershell
pip install -e ".[dev,bert]" -c constraints.txt
```

and set in `apps/api/.env` (the path in single quotes):

```
AI_PROVIDER=bert
AI_BERT_MODEL_DIR='C:\path\to\models'
```

### Model training and evaluation

Method and results are in the project report (Chapters 3 and 5). The scripts are in
[`ml/`](ml/):

- `ml/data/`: data preparation, the contrastive-sentence generator and our own test sets
- `ml/evaluation/`: aggregate evaluation results and the explanation check
- `ml/model_demo.py`: runs both models on a sentence without the web app
  (`python ml/model_demo.py --models path/to/models`)

The public datasets (Kaggle Suicide_Detection, GoEmotions, EmpatheticDialogues,
DepressionEmo, SDCNL) are not included; see the report's references. The
clinician-labelled C-SSRS posts are restricted-access research data and must be
requested from their original source under its terms.

---

## Screenshots

| Dashboard                                                                            | Analytics                                                                        |
| ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------- |
| ![Dashboard: people awaiting review and rising risk](docs/screenshots/dashboard.png) | ![Analytics: risk levels over time and emotions](docs/screenshots/analytics.png) |

![PDF report generated for one person](docs/screenshots/report.png)

---

## Repository layout

```
salience/
├── apps/
│   ├── api/            FastAPI · Clean Architecture · SQLAlchemy 2.0 · Alembic
│   └── web/            Next.js 15 App Router · TypeScript · Tailwind · shadcn/ui
├── packages/
│   └── contracts/      TypeScript types generated from the API's OpenAPI schema
├── ml/                 Data preparation, model demo and evaluation results (no weights, no raw data)
├── scripts/            Cross-platform task runners
├── docs/               Architecture, setup, committed OpenAPI snapshot
└── .github/workflows/  Lint · type-check · test · contract-drift
```

---

## The four ideas that shape this codebase

**1. The AI is behind an interface, and only behind an interface.**
`apps/api/app/ai/` is the only package permitted to import a model. Everything
upstream depends on `AnalysisResult`, a Pydantic contract. The mock providers
were replaced by two fine-tuned bert-base-uncased models, one for risk and one
for emotion, with explanations by occlusion (ADR-078): one registry entry and
`AI_PROVIDER=bert`. No router, service or repository was touched.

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
**[`docs/00-architecture.md`](docs/00-architecture.md)** — the architecture
decision records (ADRs), covering token transport, the inference contract, the AI abstraction, primary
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

**Deployment** — runs locally on one laptop (`dev.ps1`) against a hosted Neon
database. A cloud deploy (Vercel + Render) was planned and left out of this
release: the two models need more memory than free hosting provides.

---

## Roadmap

|         | Module                                      | Status                        |
| ------- | ------------------------------------------- | ----------------------------- |
| M0      | Foundation                                  | ✅                            |
| M1      | Authentication & RBAC                       | ✅                            |
| M2      | App shell & navigation                      | ✅                            |
| M3      | Conversation manager                        | ✅                            |
| M4      | AI service layer                            | ✅                            |
| M5      | Conversation analysis (M5a backend, M5b UI) | ✅                            |
| M6      | Analytics & dashboard (M6a backend, M6b UI) | ✅                            |
| M7      | Reports (M7a backend, M7b UI)               | ✅                            |
| M8      | Search & filters                            | ✅                            |
| M9      | Model information, audit log                | ✅                            |
| M10     | Hardening & cloud deploy                    | Out of scope for this release |
| M11–M16 | Models, explanations, evaluation, report    | ✅                            |

---

## Ethics

Subjects are **pseudonymous by schema**: the database has no name, email, or
contact field anywhere. The privacy surface is removed rather than managed.
Every analysis surface and every export carries the decision-support disclaimer,
and the word "diagnosis" appears nowhere in the interface.
