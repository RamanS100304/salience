# PulseAI — Local Setup

From a clean machine to a running stack. Budget 15 minutes, most of it waiting
on installs.

There is **no Docker and no local PostgreSQL** in this project (ADR-013,
ADR-014). The backend and frontend run as ordinary processes, and the database
is a managed Neon branch in the cloud. Local development and production
therefore use the same kind of database, which removes an entire category of
"works on my machine" bug.

---

## 1. Prerequisites

| Tool    | Version    | Check                                                 |
| ------- | ---------- | ----------------------------------------------------- |
| Python  | 3.12.x     | `python --version`                                    |
| Node.js | 20.11+     | `node --version`                                      |
| pnpm    | 9+         | `pnpm --version` — install with `npm install -g pnpm` |
| Git     | any recent | `git --version`                                       |

On Windows, use **PowerShell** (not cmd). If `python` opens the Microsoft Store,
install Python from python.org and tick _Add python.exe to PATH_.

---

## 2. Provision the database (once)

1. Create a free account at <https://neon.tech> and create a project named
   **`pulseai`**. Choose the region closest to you.
2. Neon creates a `main` branch. In **Branches → New branch**, create a branch
   called **`dev`** from `main`. This is the branch your machine will use;
   `main` is reserved for the deployed application.

   > A Neon branch is a copy-on-write fork created in seconds. Resetting a
   > broken development database is a branch reset, not a data-loss event — this
   > is strictly better than the single shared local database it replaces.

3. Open the **`dev`** branch → **Connect** and copy **two** connection strings:

   | Which      | Where to find it                                                                   | What it is for          |
   | ---------- | ---------------------------------------------------------------------------------- | ----------------------- |
   | **Pooled** | "Connection string" with _Connection pooling_ **on** — the host contains `-pooler` | The FastAPI runtime     |
   | **Direct** | The same panel with pooling **off** — no `-pooler` in the host                     | Alembic migrations only |

   Two URLs is deliberate, not redundant. PgBouncer's transaction pooling
   mishandles DDL, so migrations must bypass it (ADR-014).

You do **not** need to enable any extensions by hand — migration `0001` does it.

---

## 3. Configure the project

```powershell
cd $HOME\Desktop\pulseai
.\scripts\bootstrap.ps1
```

The bootstrap script creates the Python virtual environment, installs both
dependency sets, copies the `.env` templates, and prints a freshly generated
`JWT_SECRET_KEY`.

On macOS or Linux, run `make bootstrap` instead.

Now open **`apps/api/.env`** and set three values:

```ini
# Pooled endpoint — note the "-pooler" in the host and the +asyncpg driver.
DATABASE_URL=postgresql+asyncpg://neondb_owner:PASSWORD@ep-xxxx-pooler.REGION.aws.neon.tech/neondb

# Direct endpoint — no "-pooler", and the +psycopg driver.
DIRECT_DATABASE_URL=postgresql+psycopg://neondb_owner:PASSWORD@ep-xxxx.REGION.aws.neon.tech/neondb

JWT_SECRET_KEY=<the value bootstrap printed>
```

**Rewriting the URLs Neon gives you.** Neon hands you something like
`postgresql://user:pass@host/db?sslmode=require&channel_binding=require`. Two
edits per URL:

|              | `DATABASE_URL`          | `DIRECT_DATABASE_URL`   |
| ------------ | ----------------------- | ----------------------- |
| Scheme       | `postgresql+asyncpg://` | `postgresql+psycopg://` |
| Query string | **delete it entirely**  | keep it as-is           |

The query string has to go from the asyncpg URL because asyncpg is not libpq:
it rejects `sslmode` and `channel_binding` as connection arguments and raises a
`TypeError` at startup. TLS is enforced instead in `app/core/config.py`, which
passes `ssl="require"` directly to the driver. psycopg _is_ libpq-based, so it
takes both parameters happily.

Get either scheme wrong and the application refuses to start, naming the
variable at fault. That is intentional.

`apps/web/.env.local` needs no edits for local development.

---

## 4. Create the schema

```powershell
.\scripts\migrate.ps1        # or:  make migrate
```

Expected output ends with:

```
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, Enable the PostgreSQL extensions the schema depends on
```

---

## 5. Run it

```powershell
.\scripts\dev.ps1            # or:  make dev
```

Two windows open:

|     | URL                          |                                   |
| --- | ---------------------------- | --------------------------------- |
| API | <http://127.0.0.1:8000/docs> | Interactive OpenAPI documentation |
| Web | <http://localhost:3000>      | The PulseAI landing page          |

**How to tell it worked.** Open <http://localhost:3000>. The page renders the
eight emotion swatches — which it fetched from FastAPI on the server — and a
**System checks** table showing `database: ok` and `migrations: at head 0001`.
If both are green, the entire M0 seam is working: Next.js, the API, the shared
contract, and Neon.

---

## 6. Everyday commands

| Task                          | PowerShell                                                                          | make                             |
| ----------------------------- | ----------------------------------------------------------------------------------- | -------------------------------- |
| Run both servers              | `.\scripts\dev.ps1`                                                                 | `make dev`                       |
| Apply migrations              | `.\scripts\migrate.ps1`                                                             | `make migrate`                   |
| New migration                 | `cd apps\api; .\.venv\Scripts\alembic.exe revision --autogenerate -m "add persons"` | `make migration m="add persons"` |
| Regenerate API types          | `pnpm generate:types`                                                               | `make types`                     |
| Backend tests                 | `cd apps\api; .\.venv\Scripts\pytest.exe`                                           | `make test`                      |
| Everything CI runs            | —                                                                                   | `make check`                     |
| Diagnose a broken environment | `.\scripts\doctor.ps1`                                                              | —                                |

**Regenerate the types after every backend schema change.** CI fails the pull
request otherwise (ADR-012).

---

## 7. Troubleshooting

**Start here.** `.\scripts\doctor.ps1` runs every startup step in order —
toolchain, files, port 8000, application import, resolved settings, a live
`SELECT 1` against Neon, `alembic current` vs `heads`, and a real uvicorn boot
with an HTTP probe — and writes one redacted report to `logs\doctor.log`.
Credentials are replaced with `***` before anything is written, so the log is
safe to share.

`.\scripts\dev.ps1` also tees each server's output to `logs\api.log` and
`logs\web.log`, and refuses to report success until both services actually
answer. If one does not, it prints the tail of that service's log.

**`DATABASE_URL must use the async driver`**
The scheme is `postgresql://` or `postgresql+psycopg://`. It must be
`postgresql+asyncpg://`.

**`prepared statement "__asyncpg_stmt_1__" already exists`**
`DATABASE_URL` points at the direct endpoint instead of the pooled one, or the
`statement_cache_size` setting was removed from `app/core/config.py`. Use the
`-pooler` host.

**Alembic hangs or reports a lock timeout**
`DIRECT_DATABASE_URL` is pointing at the pooled endpoint. Migrations must use
the direct one.

**The first request after a break takes several seconds**
Neon suspends idle compute on the free plan. `pool_pre_ping` reconnects
transparently; the delay is the cold start, not a bug.

**`/health/ready` returns 503 with `no migrations applied`**
Run `make migrate`. The probe is telling you the schema is behind the code, and
that is exactly what it is for.

**The landing page says "The API could not be reached"**
The backend is not running, or it is on a different port than
`API_INTERNAL_URL` in `apps/web/.env.local`.

**`ERR_PNPM_IGNORED_BUILDS: Ignored build scripts: esbuild, unrs-resolver`**
pnpm blocks dependency lifecycle scripts by default and asks a human to approve
them. Newer versions write an `allowBuilds:` block into `pnpm-workspace.yaml`
with `set this to true or false` placeholders, then refuse to install until
those are real booleans. The committed file already answers both with `true`;
if pnpm rewrites it with placeholders again, replace them with `true` — or run
`pnpm approve-builds` and accept `esbuild` and `unrs-resolver`. Nothing else in
the tree is permitted to run scripts.

**PowerShell refuses to run the scripts**
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then retry. This
affects only the current terminal.

---

## 8. What is deliberately not here

- **Docker.** Removed at approval (ADR-013).
- **A local PostgreSQL install.** Replaced by Neon branches (ADR-014).
- **Redis.** Optional, and switched on only if the analytics endpoints in M6
  measurably need it. Adding a cache before a measured cache miss is how systems
  acquire debt.
- **Authentication.** Module 1.
