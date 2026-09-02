# PulseAI — Architecture Decision Record

**Version 1.1 · Approved 2026-09-01**

This file is the in-repository record of the binding architectural decisions.
The full narrative document — context diagrams, ER diagram, request lifecycle,
authentication sequences, analytics engine, and the module-by-module roadmap —
is maintained alongside the project and is exported here in full at M10, when
the documentation is finalised for submission.

Every decision below is binding. A change to any of them is a new ADR that
supersedes the old one; ADRs are never edited in place and never deleted,
because an architecture record that forgets what it used to say cannot be
audited.

---

## Decisions

| #       | Decision                              | Choice                                                                                                                                   | Rationale                                                                                                                                                                                                                                                                                                                                                               |
| ------- | ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ~~001~~ | ~~Monorepo + containerised dev~~      | **Superseded by ADR-013**                                                                                                                | Docker requirement removed at approval                                                                                                                                                                                                                                                                                                                                  |
| 002     | Token transport                       | httpOnly, Secure, SameSite cookies set by a Next.js BFF layer                                                                            | Immune to XSS token exfiltration; React Server Components can read the cookie and render authenticated pages on the server, which a `localStorage` bearer token makes impossible                                                                                                                                                                                        |
| 003     | Inference execution                   | Synchronous execution behind an asynchronous-shaped contract (`Prediction.status`)                                                       | Mock inference is instant; MentalBERT will not be. Modelling a prediction as a resource with lifecycle state from day one means moving to a worker queue later changes zero frontend code                                                                                                                                                                               |
| 004     | Backend architecture                  | Clean Architecture: Router → Service → Repository → Model, with dependency inversion at the Service↔Repository and Service↔AI boundaries | The AI swap is only safe if the domain never imports an implementation                                                                                                                                                                                                                                                                                                  |
| 005     | AI abstraction                        | Three `typing.Protocol` interfaces plus a provider registry selected by `AI_PROVIDER`                                                    | Swapping providers is a config change, not a code change. Both providers can coexist for A/B evaluation                                                                                                                                                                                                                                                                 |
| 006     | Primary keys                          | UUIDv7 (time-ordered), implemented in `app/core/ids.py`                                                                                  | Non-enumerable in URLs, index-friendly unlike UUIDv4, sortable by creation time                                                                                                                                                                                                                                                                                         |
| 007     | Deletion                              | Soft delete (`deleted_at`) on Persons, Sessions, Messages; hard delete only via admin purge                                              | Research data must be recoverable; the audit trail must never dangle                                                                                                                                                                                                                                                                                                    |
| 008     | Subject identity                      | Persons are pseudonymous by schema — no name, email, or contact field exists                                                             | Ethical requirement, and it removes the PII compliance surface entirely                                                                                                                                                                                                                                                                                                 |
| 009     | Prediction immutability               | Predictions are never updated; re-analysis inserts a new row bound to a new `model_version`                                              | Reproducibility — a report generated in October must still show what the model said in October                                                                                                                                                                                                                                                                          |
| 010     | API versioning                        | URL-prefixed `/api/v1/…` from the first commit                                                                                           | Freedom to evolve when real models change the response shape                                                                                                                                                                                                                                                                                                            |
| 011     | Styling                               | Tailwind + shadcn/ui over a CSS-variable token layer; dark mode is the default theme                                                     | Matches the Linear/Vercel target and keeps theming centralised                                                                                                                                                                                                                                                                                                          |
| 012     | Validation & contract                 | Zod on the frontend, Pydantic v2 on the backend, both checked against one OpenAPI schema; drift fails CI                                 | One contract, two runtimes, no drift                                                                                                                                                                                                                                                                                                                                    |
| **013** | **Repository layout & local runtime** | **Single monorepo, pnpm workspace. No Docker. `uvicorn --reload` and `next dev` as native processes**                                    | Docker is unavailable on the target machine. The monorepo still delivers what mattered — one PR per feature across web and api, and generated types in lockstep. Containers were only ever the delivery mechanism for the database, and ADR-014 replaces that                                                                                                           |
| **014** | **Database hosting**                  | **Managed serverless PostgreSQL (Neon). One branch per environment: `dev`, `test`, `preview/*`, `main`. No local install**               | Removes the hardest local-setup dependency and gives an isolated, instantly resettable database per environment. Consequence: every connection is remote and TLS-only, so `DATABASE_URL` (pooled, asyncpg) and `DIRECT_DATABASE_URL` (direct, psycopg) are separate, and asyncpg's statement caches are disabled because PgBouncer transaction pooling invalidates them |
| **015** | **Emotion vocabulary**                | **Frozen at eight labels — Despair, Anxiety, Anger, Sadness, Fear, Hope, Neutral, Joy — declared once in `app/ai/labels.py`**            | The mock emits exactly what MentalBERT will emit, so M12 needs no vocabulary migration, no backfill, and no palette rework. Because the labels are `Literal` types they reach TypeScript as a closed union                                                                                                                                                              |
| **016** | **Binary storage**                    | **`StorageBackend` Protocol with `local` (dev) and `s3` (production) implementations, selected by `STORAGE_BACKEND`**                    | Without Docker there is no MinIO container to stand in for object storage locally. Storage becomes the fourth swappable seam rather than a cloud dependency forced into local development                                                                                                                                                                               |
| **017** | **PDF rendering**                     | **Headless Chromium via Playwright, not WeasyPrint**                                                                                     | WeasyPrint needs GTK/Pango native libraries that do not install cleanly on Windows. Playwright ships a self-contained Chromium everywhere with one command, and gives better CSS support for the report layout                                                                                                                                                          |

---

## Invariants enforced in review

**Backend**

1. A router never imports a repository or an ORM model.
2. A service never imports `fastapi`.
3. A repository never contains business rules — it returns entities, it does not decide.
4. Nothing outside `app/ai/` imports `torch`, `transformers`, `captum`, or `lime`.
5. Nothing outside `app/storage/` imports `boto3` or touches a filesystem path.
6. Transactions are owned by the service layer, never by a repository.

**Frontend**

1. `app/` contains routing, layout, and data-fetch orchestration only.
2. Server data never enters Zustand.
3. Every list view ships loading, empty, error, and populated states.
4. Every `fetch` goes through `lib/api/`.
5. No component hard-codes a colour; every colour is a design token.

---

## The Semester-2 swap procedure

1. Write three classes in `apps/api/app/ai/mentalbert/` satisfying the three Protocols.
2. Register them in `ai/registry.py` — one dictionary entry each.
3. Set `AI_PROVIDER=mentalbert`.
4. Insert the new rows in `model_versions`.

That is the entire change. If a future change requires more than this, the
abstraction has been violated and the change is rejected in review.
