"""The Message entity — one turn in a conversation.

Two columns carry more weight than their size suggests.

``sequence_no`` is the transcript's integrity guarantee. ``sent_at`` cannot order
a transcript: imported conversations routinely share a timestamp to the second,
and a paste has no timestamps at all. A unique, gapless-on-append integer per
session is what makes "message 4 of 37" mean something, and what lets the
analysis workspace in M5 talk about the message *before* this one — which is the
whole basis of the risk-transition matrix in §9.

``idempotency_key`` makes message creation safe to retry. A transcript import
that fails halfway and is resubmitted must not double the conversation, and a
network timeout on a single append must not silently duplicate a turn.

Allocation of ``sequence_no`` is serialised per session by taking a row lock on
the parent ``conversation_sessions`` row before reading the current maximum. Two
concurrent appends to the same session therefore queue rather than race; appends
to *different* sessions never contend. The same lock protects the denormalised
``message_count``, so both are consistent for the price of one.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import Speaker
from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.conversation_session import ConversationSession

#: Enforced by the schema as well; repeated at the database so a bulk insert or
#: a migration cannot bypass it.
MAX_MESSAGE_LENGTH = 10_000


class Message(UUIDPkMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "messages"
    __mapper_args__ = {"exclude_properties": ["content_tsv"]}  # noqa: RUF012
    __table_args__ = (
        # Not partial, and deliberately so. A soft-deleted message keeps its
        # place in the transcript: reusing its number would make an old report
        # and a new one disagree about what "message 12" was.
        UniqueConstraint("session_id", "sequence_no", name="uq_messages_session_sequence"),
        CheckConstraint("sequence_no >= 1", name="sequence_no_positive"),
        CheckConstraint("length(content) > 0", name="content_not_empty"),
        # The timeline read (architecture §4.2).
        Index(
            "ix_messages_session_sent",
            "session_id",
            "sent_at",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # The date range every analytics query starts from (M6, migration 0006).
        Index("ix_messages_sent_live", "sent_at", postgresql_where=text("deleted_at IS NULL")),
        # Search (M8, ADR-076): whole words through the stored ``content_tsv``,
        # partial words through trigrams. Both partial on live messages, the
        # predicate every search inherits from ``v_message_analysis``.
        Index(
            "ix_messages_content_tsv",
            "content_tsv",
            postgresql_using="gin",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_messages_content_trgm",
            "content",
            postgresql_using="gin",
            postgresql_ops={"content": "gin_trgm_ops"},
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # Retry safety. Partial, because the overwhelming majority of rows carry
        # no key — only imports and explicit client retries send one.
        Index(
            "uq_messages_session_idempotency_key",
            "session_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )

    #: 1-based position within the session. Unique with ``session_id``.
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)

    speaker: Mapped[Speaker] = mapped_column(
        Enum(Speaker, name="message_speaker", native_enum=True, validate_strings=True),
        nullable=False,
        default=Speaker.SUBJECT,
        server_default=Speaker.SUBJECT.value,
    )

    content: Mapped[str] = mapped_column(Text, nullable=False)

    #: When the turn was spoken, which is not when the row was written. An import
    #: of a conversation from March creates rows today carrying March timestamps,
    #: and every analytics bucket must use this column rather than ``created_at``.
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    #: Client-supplied retry token, scoped to the session. Never returned to the
    #: client and never used for anything but collision detection.
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)

    #: The text as stemmed English words, kept by PostgreSQL (migration 0009,
    #: ADR-076). It is part of the table, so ``alembic check`` compares it, but
    #: not of the mapping (``exclude_properties`` below): only the search
    #: statement reads it, through the view, and the application never writes
    #: it. Mapped, even ``deferred``, it came back through ``RETURNING`` on every
    #: insert — a tsvector per message of every import.
    content_tsv = Column(
        "content_tsv",
        TSVECTOR,
        Computed("to_tsvector('english'::regconfig, content)", persisted=True),
        nullable=True,
    )

    session: Mapped[ConversationSession] = relationship(back_populates="messages", lazy="noload")
