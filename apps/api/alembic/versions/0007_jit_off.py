"""Turn off PostgreSQL's JIT compilation for the application's database.

Revision ID: 0007
Revises: 0006
Created: 2026-10-08

**Why** (ADR-061). PostgreSQL JIT-compiles any statement whose *estimated* cost
passes ``jit_above_cost`` (100,000 by default). JIT pays off on scans that run
for seconds; every statement this application makes runs in milliseconds to a
few hundred. Measured on 99,000 turns in the M6 review, the dashboard's one
statement (ADR-054) ran in 104 ms and spent a further 280 ms compiling, and an
earlier draft of it compiled for 3 s. The estimate, not the work, decides: the
planner cannot see that each subject has only two recent conversations to
score, so a cheap query looked expensive. With JIT off the same statement costs
what it does.

**How.** ``ALTER DATABASE … SET jit = off`` stores the setting on the server,
so it applies to every new session on this database, including those opened
through Neon's PgBouncer pooler, which would refuse it as a client startup
parameter. It changes nothing on a server where JIT is already off.

**If the role may not alter the database**, the migration warns and carries on
rather than fail a deploy over a tuning setting.
``tests/integration/test_round_trips.py`` asserts the setting, so a database
where it did not apply is caught there rather than in production.
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _set(value: str) -> None:
    clause = "SET jit = off" if value == "off" else "RESET jit"
    op.execute(
        f"""
        DO $$
        BEGIN
            EXECUTE format('ALTER DATABASE %I {clause}', current_database());
        EXCEPTION WHEN insufficient_privilege THEN
            RAISE WARNING 'Could not change jit on %: % (ADR-061)', current_database(), SQLERRM;
        END
        $$;
        """
    )


def upgrade() -> None:
    _set("off")


def downgrade() -> None:
    _set("reset")
