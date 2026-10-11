"""Generated reports — a request, its lifecycle, and the PDF it produced (M7).

A row is created ``PENDING`` by ``POST /reports`` and moves through the states
in ``ReportStatus`` (ADR-067). Everything a later reader needs to know what the
report *was* is frozen on the row when it is requested:

* **the scope and its subject** — the person, and for a conversation report the
  conversation;
* **the labels** — the person's code and the conversation's title, as they read
  at the time, so a withdrawn report is still recognisable in its owner's
  history after its source is gone;
* **the window** — the local dates, the zone and the granularity the server
  resolved (ADR-055), so the PDF says exactly what the request asked for even
  if it is generated a minute later, on a day that has since turned over.

**Withdrawal is the database's job** (ADR-071). A trigger on ``persons`` and on
``conversation_sessions`` marks every report about a row ``WITHDRAWN`` in the
same transaction that soft-deletes it, so no delete path — today's endpoints,
M9's administration, a hand-written ``UPDATE`` — can leave a downloadable PDF
of deleted data behind. A second trigger on ``reports`` itself refuses any
move the lifecycle does not allow. Both are in migration ``0008``.

**Not a ``TimestampMixin`` model.** Each state has its own instant
(``started_at``, ``generated_at``, ``failed_at``, ``withdrawn_at``), which says
more than one ``updated_at`` would, and is what the checks below constrain.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import Granularity, ReportScope, ReportStatus
from app.models.base import Base, UUIDPkMixin


class Report(UUIDPkMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint(
            "(scope = 'SESSION') = (session_id IS NOT NULL)", name="session_iff_session_scope"
        ),
        CheckConstraint(
            "(scope = 'PERSON') = (range_start IS NOT NULL AND range_end IS NOT NULL "
            "AND granularity IS NOT NULL)",
            name="range_iff_person_scope",
        ),
        CheckConstraint("range_end IS NULL OR range_end >= range_start", name="range_ordered"),
        # A state's facts are present in it, and stay on the row after it is
        # withdrawn: a READY report that is withdrawn keeps when it was made,
        # and a FAILED one keeps why it failed.
        CheckConstraint(
            "status <> 'READY' OR (generated_at IS NOT NULL AND storage_key IS NOT NULL "
            "AND file_size_bytes IS NOT NULL AND page_count IS NOT NULL)",
            name="ready_has_file",
        ),
        CheckConstraint(
            "generated_at IS NULL OR status IN ('READY', 'WITHDRAWN')",
            name="generated_only_when_made",
        ),
        CheckConstraint(
            "status <> 'FAILED' OR (error_code IS NOT NULL AND failed_at IS NOT NULL)",
            name="failed_has_reason",
        ),
        CheckConstraint(
            "error_code IS NULL OR status IN ('FAILED', 'WITHDRAWN')",
            name="error_only_when_failed",
        ),
        CheckConstraint(
            "(status = 'WITHDRAWN') = (withdrawn_at IS NOT NULL)", name="withdrawn_iff_withdrawn"
        ),
        CheckConstraint(
            "status <> 'GENERATING' OR started_at IS NOT NULL", name="generating_has_start"
        ),
        # A file exists only once a report is READY, and until a withdrawn
        # report's file has been removed.
        CheckConstraint(
            "status NOT IN ('PENDING', 'GENERATING', 'FAILED') OR storage_key IS NULL",
            name="no_file_unless_made",
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes > 0", name="file_size_positive"
        ),
        CheckConstraint("page_count IS NULL OR page_count > 0", name="page_count_positive"),
        # A user's history, newest first: the reports page and the dashboard.
        Index("ix_reports_requested_by_created", "requested_by", text("created_at DESC")),
        # Everyone's history, newest first: the Admin's view of the same page.
        Index("ix_reports_created", text("created_at DESC")),
        # The withdrawal triggers find a deleted row's reports by these.
        Index("ix_reports_person", "person_id"),
        Index(
            "ix_reports_session",
            "session_id",
            postgresql_where=text("session_id IS NOT NULL"),
        ),
        # Recovery at startup, and the per-user queue limit, read only the
        # reports still in flight: a handful of rows however long the history.
        Index(
            "ix_reports_active",
            "requested_by",
            "status",
            postgresql_where=text("status IN ('PENDING', 'GENERATING')"),
        ),
        # Withdrawn reports whose file has not been removed yet.
        Index(
            "ix_reports_withdrawn_files",
            "withdrawn_at",
            postgresql_where=text("status = 'WITHDRAWN' AND storage_key IS NOT NULL"),
        ),
        # A retried request — a double click, a lost response — returns the
        # report the first attempt created (frontend invariant 9).
        Index(
            "uq_reports_idempotency",
            "requested_by",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    requested_by: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    scope: Mapped[ReportScope] = mapped_column(
        Enum(ReportScope, name="report_scope", native_enum=True, validate_strings=True),
        nullable=False,
    )
    status: Mapped[ReportStatus] = mapped_column(
        Enum(ReportStatus, name="report_status", native_enum=True, validate_strings=True),
        nullable=False,
        default=ReportStatus.PENDING,
        server_default=ReportStatus.PENDING.value,
    )

    person_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("persons.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"),
        nullable=True,
    )
    #: The person's code and the conversation's title when the report was asked for.
    person_code: Mapped[str] = mapped_column(String(64), nullable=False)
    session_title: Mapped[str | None] = mapped_column(String(200), nullable=True)

    #: The canonical IANA zone every time in the report is drawn in (ADR-065).
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    #: A person report's local days, inclusive, and its trend buckets.
    range_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    range_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    granularity: Mapped[Granularity | None] = mapped_column(
        Enum(
            Granularity,
            name="report_granularity",
            native_enum=True,
            validate_strings=True,
            values_callable=lambda kinds: [kind.value for kind in kinds],
        ),
        nullable=True,
    )

    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    #: Machine-readable: ``REPORT_RENDER_FAILED``, ``REPORT_TIMEOUT``,
    #: ``REPORT_SOURCE_UNAVAILABLE``, ``REPORT_INTERRUPTED``.
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
