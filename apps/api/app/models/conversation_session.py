"""The ConversationSession aggregate.

One conversation with one subject. Sessions are the unit the product reports on:
analytics aggregate over a session, and a generated PDF has a session on its
cover page.

Named ``ConversationSession`` rather than ``Session`` throughout — model, schema
and endpoint module — because ``Session`` already means a SQLAlchemy session in
this codebase and an authentication session in ``schemas/auth.py``. Three
different things called ``Session`` in one repository is how a wrong import
becomes a runtime error nobody can read.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import SessionChannel, SessionStatus
from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.message import Message
    from app.models.person import Person


class ConversationSession(UUIDPkMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "conversation_sessions"
    __table_args__ = (
        # A session cannot end before it began. Cheap to enforce, and it is the
        # kind of inversion that produces a negative duration in an analytics
        # chart six modules from now with no obvious cause.
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="ended_after_started",
        ),
        CheckConstraint("message_count >= 0", name="message_count_non_negative"),
        # The session list, which is always scoped to a person and always
        # ordered newest first (architecture §4.2).
        Index(
            "ix_conversation_sessions_person_started",
            "person_id",
            text("started_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_conversation_sessions_created_by",
            "created_by",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    person_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("persons.id", ondelete="CASCADE"),
        nullable=False,
    )

    #: Who created it — not necessarily the person's owner, since an Admin may
    #: work inside another researcher's data. Recorded so the audit trail can
    #: answer "who put this here" without a join through audit_logs.
    created_by: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)

    channel: Mapped[SessionChannel] = mapped_column(
        Enum(SessionChannel, name="session_channel", native_enum=True, validate_strings=True),
        nullable=False,
        default=SessionChannel.CHAT,
        server_default=SessionChannel.CHAT.value,
    )

    status: Mapped[SessionStatus] = mapped_column(
        Enum(SessionStatus, name="session_status", native_enum=True, validate_strings=True),
        nullable=False,
        default=SessionStatus.DRAFT,
        server_default=SessionStatus.DRAFT.value,
        index=True,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    #: Denormalised, and maintained in exactly one place — ``MessageService``,
    #: inside the same transaction as the write that changes it, under the row
    #: lock described in ``message.py``. A counter maintained in two places is a
    #: counter that drifts; the lock is what makes "read, add, write" safe.
    #:
    #: It exists because the session list shows a count per row, and a correlated
    #: ``COUNT(*)`` per row is the query that turns a fast list into a slow one
    #: the moment a transcript import lands.
    message_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    person: Mapped[Person] = relationship(back_populates="sessions", lazy="joined")

    #: ``noload``: the transcript is cursor-paginated through its own endpoint
    #: and must never be loaded whole. The cascade serves the admin purge.
    messages: Mapped[list[Message]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        lazy="noload",
        passive_deletes=True,
    )

    @property
    def is_closed(self) -> bool:
        return self.status is SessionStatus.CLOSED
