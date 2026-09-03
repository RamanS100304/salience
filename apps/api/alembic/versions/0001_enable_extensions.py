"""Enable the PostgreSQL extensions the schema depends on.

Revision ID: 0001
Revises:
Created: 2026-09-01

Running this as migration 0001 rather than as a manual setup step means a fresh
Neon branch becomes a working Salience database with one command, and CI can
create and destroy branches without a checklist.

    citext   case-insensitive email uniqueness on users.email
    pg_trgm  trigram index backing fuzzy message search (M8)
    pgcrypto gen_random_uuid(), available as a database-side fallback
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXTENSIONS = ("citext", "pg_trgm", "pgcrypto")


def upgrade() -> None:
    for extension in EXTENSIONS:
        op.execute(f'CREATE EXTENSION IF NOT EXISTS "{extension}"')


def downgrade() -> None:
    # Extensions are shared database state. Dropping them on downgrade would
    # break any other schema in the same branch that relies on them, so this
    # migration is deliberately not reversible in that respect.
    pass
