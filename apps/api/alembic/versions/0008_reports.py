"""Reports: the ``reports`` table, its lifecycle guard, and withdrawal on delete.

Revision ID: 0008
Revises: 0007
Created: 2026-10-11

Worth reading before changing:

* **A report freezes what it was asked for** (ADR-067): its scope, the person
  and conversation, their labels as they read then, the local dates, the zone
  and the granularity. Generation happens after the request, and what it draws
  must not depend on when it runs.
* **The lifecycle is enforced here, not only in the service** (ADR-067, the
  pattern of ADR-035). ``reports_enforce_lifecycle`` refuses any change to what
  a report is about and any move the lifecycle does not allow:

  ==============  ============================================================
  From            To
  ==============  ============================================================
  PENDING         GENERATING (claimed), FAILED (given up), WITHDRAWN
  GENERATING      READY, FAILED, PENDING (requeued after a crash), WITHDRAWN
  READY, FAILED   WITHDRAWN
  WITHDRAWN       WITHDRAWN, and only to forget its file (``storage_key``)
  ==============  ============================================================

* **Deleting a person or a conversation withdraws its reports, in the same
  transaction** (ADR-071). ``persons_withdraw_reports`` and
  ``conversation_sessions_withdraw_reports`` fire when ``deleted_at`` is first
  set. A report being generated at that moment is withdrawn too, and the
  generator, whose completion is conditional on ``GENERATING``, discards the
  file it made. The file of a READY report stays on disk only until the
  application's janitor removes it, and no download is served in between.
* **Hard deletion cascades** (``ON DELETE CASCADE``): a purge can only follow a
  soft delete, which has already withdrawn the reports and had their files
  removed.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIFECYCLE = """
CREATE FUNCTION reports_enforce_lifecycle() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (NEW.requested_by, NEW.scope, NEW.person_id, NEW.session_id, NEW.person_code,
        NEW.session_title, NEW.timezone, NEW.range_start, NEW.range_end, NEW.granularity,
        NEW.idempotency_key, NEW.created_at)
       IS DISTINCT FROM
       (OLD.requested_by, OLD.scope, OLD.person_id, OLD.session_id, OLD.person_code,
        OLD.session_title, OLD.timezone, OLD.range_start, OLD.range_end, OLD.granularity,
        OLD.idempotency_key, OLD.created_at) THEN
        RAISE EXCEPTION 'report % cannot change what it is about (ADR-067)', OLD.id;
    END IF;

    IF OLD.status = 'WITHDRAWN' THEN
        IF NEW.status <> 'WITHDRAWN'
           OR NEW.storage_key IS NOT NULL AND NEW.storage_key IS DISTINCT FROM OLD.storage_key
           OR (NEW.file_size_bytes, NEW.page_count, NEW.generated_at, NEW.error_code,
               NEW.withdrawn_at, NEW.attempts)
              IS DISTINCT FROM
              (OLD.file_size_bytes, OLD.page_count, OLD.generated_at, OLD.error_code,
               OLD.withdrawn_at, OLD.attempts) THEN
            RAISE EXCEPTION 'report % is withdrawn; only its file may be forgotten (ADR-071)',
                OLD.id;
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.status = OLD.status
       OR NOT (
           (OLD.status = 'PENDING' AND NEW.status IN ('GENERATING', 'FAILED', 'WITHDRAWN'))
        OR (OLD.status = 'GENERATING'
            AND NEW.status IN ('READY', 'FAILED', 'PENDING', 'WITHDRAWN'))
        OR (OLD.status IN ('READY', 'FAILED') AND NEW.status = 'WITHDRAWN')
       ) THEN
        RAISE EXCEPTION 'report % may not move from % to % (ADR-067)',
            OLD.id, OLD.status, NEW.status;
    END IF;

    IF OLD.status IN ('READY', 'FAILED')
       AND (NEW.storage_key, NEW.file_size_bytes, NEW.page_count, NEW.generated_at,
            NEW.error_code, NEW.failed_at, NEW.attempts)
           IS DISTINCT FROM
           (OLD.storage_key, OLD.file_size_bytes, OLD.page_count, OLD.generated_at,
            OLD.error_code, OLD.failed_at, OLD.attempts) THEN
        RAISE EXCEPTION 'report % is final; it can only be withdrawn (ADR-067)', OLD.id;
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER reports_lifecycle
    BEFORE UPDATE ON reports
    FOR EACH ROW EXECUTE FUNCTION reports_enforce_lifecycle();
"""

WITHDRAW = """
CREATE FUNCTION {table}_withdraw_reports() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE reports
    SET status = 'WITHDRAWN', withdrawn_at = now()
    WHERE {column} = NEW.id AND status <> 'WITHDRAWN';
    RETURN NULL;
END
$$;

CREATE TRIGGER {table}_withdraw_reports
    AFTER UPDATE OF deleted_at ON {table}
    FOR EACH ROW
    WHEN (OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL)
    EXECUTE FUNCTION {table}_withdraw_reports();
"""

_SOURCES = (("persons", "person_id"), ("conversation_sessions", "session_id"))


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope", sa.Enum("SESSION", "PERSON", name="report_scope"), nullable=False),
        sa.Column(
            "status",
            sa.Enum("PENDING", "GENERATING", "READY", "FAILED", "WITHDRAWN", name="report_status"),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("person_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("person_code", sa.String(length=64), nullable=False),
        sa.Column("session_title", sa.String(length=200), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("range_start", sa.Date(), nullable=True),
        sa.Column("range_end", sa.Date(), nullable=True),
        sa.Column(
            "granularity", sa.Enum("day", "week", "month", name="report_granularity"), nullable=True
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(scope = 'PERSON') = (range_start IS NOT NULL AND range_end IS NOT NULL "
            "AND granularity IS NOT NULL)",
            name=op.f("ck_reports_range_iff_person_scope"),
        ),
        sa.CheckConstraint(
            "(scope = 'SESSION') = (session_id IS NOT NULL)",
            name=op.f("ck_reports_session_iff_session_scope"),
        ),
        sa.CheckConstraint(
            "(status = 'WITHDRAWN') = (withdrawn_at IS NOT NULL)",
            name=op.f("ck_reports_withdrawn_iff_withdrawn"),
        ),
        sa.CheckConstraint(
            "error_code IS NULL OR status IN ('FAILED', 'WITHDRAWN')",
            name=op.f("ck_reports_error_only_when_failed"),
        ),
        sa.CheckConstraint(
            "generated_at IS NULL OR status IN ('READY', 'WITHDRAWN')",
            name=op.f("ck_reports_generated_only_when_made"),
        ),
        sa.CheckConstraint(
            "status <> 'FAILED' OR (error_code IS NOT NULL AND failed_at IS NOT NULL)",
            name=op.f("ck_reports_failed_has_reason"),
        ),
        sa.CheckConstraint(
            "status <> 'GENERATING' OR started_at IS NOT NULL",
            name=op.f("ck_reports_generating_has_start"),
        ),
        sa.CheckConstraint(
            "status <> 'READY' OR (generated_at IS NOT NULL AND storage_key IS NOT NULL "
            "AND file_size_bytes IS NOT NULL AND page_count IS NOT NULL)",
            name=op.f("ck_reports_ready_has_file"),
        ),
        sa.CheckConstraint(
            "status NOT IN ('PENDING', 'GENERATING', 'FAILED') OR storage_key IS NULL",
            name=op.f("ck_reports_no_file_unless_made"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_reports_attempts_non_negative")),
        sa.CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes > 0",
            name=op.f("ck_reports_file_size_positive"),
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count > 0", name=op.f("ck_reports_page_count_positive")
        ),
        sa.CheckConstraint(
            "range_end IS NULL OR range_end >= range_start", name=op.f("ck_reports_range_ordered")
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["persons.id"],
            name=op.f("fk_reports_person_id_persons"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name=op.f("fk_reports_requested_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["conversation_sessions.id"],
            name=op.f("fk_reports_session_id_conversation_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
    )
    op.create_index(
        "ix_reports_active",
        "reports",
        ["requested_by", "status"],
        unique=False,
        postgresql_where=sa.text("status IN ('PENDING', 'GENERATING')"),
    )
    op.create_index(
        "ix_reports_created", "reports", [sa.literal_column("created_at DESC")], unique=False
    )
    op.create_index("ix_reports_person", "reports", ["person_id"], unique=False)
    op.create_index(
        "ix_reports_requested_by_created",
        "reports",
        ["requested_by", sa.literal_column("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_reports_session",
        "reports",
        ["session_id"],
        unique=False,
        postgresql_where=sa.text("session_id IS NOT NULL"),
    )
    op.create_index(
        "ix_reports_withdrawn_files",
        "reports",
        ["withdrawn_at"],
        unique=False,
        postgresql_where=sa.text("status = 'WITHDRAWN' AND storage_key IS NOT NULL"),
    )
    op.create_index(
        "uq_reports_idempotency",
        "reports",
        ["requested_by", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.execute(LIFECYCLE)
    for table, column in _SOURCES:
        op.execute(WITHDRAW.format(table=table, column=column))


def downgrade() -> None:
    for table, _ in _SOURCES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_withdraw_reports ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_withdraw_reports()")
    op.execute("DROP TRIGGER IF EXISTS reports_lifecycle ON reports")
    op.execute("DROP FUNCTION IF EXISTS reports_enforce_lifecycle()")
    op.drop_table("reports")
    for enum in ("report_granularity", "report_status", "report_scope"):
        op.execute(f"DROP TYPE IF EXISTS {enum}")
