"""Reviewer notes — free-text judgements attached to one turn (M5a).

**Soft-deleted (ADR-044, extending ADR-007).** A note is research data like the
turn it annotates: the audit trail points at it by id, and a report generated
before the deletion quoted it. Deleting hides it from every read; only the
admin purge removes it, by cascade from its message.

**Edits keep their history.** A note's body is the latest revision; every body
it replaced is kept in ``reviewer_note_revisions``, with who wrote it and when.
The audit log cannot hold that history, because the audit log never holds
annotation text — so it lives here, behind the same access rule as the note.
Revisions are append-only, and migration ``0005`` makes the database refuse an
UPDATE of one, the way ``0004`` protects predictions.

**Concurrent edits are refused, not merged.** An edit names the revision it was
made against; the row is locked, and an edit against a revision that is no
longer current is answered 409. Two people editing one note at once therefore
cannot silently overwrite each other — the second is told to reload.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Final

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.message import Message
    from app.models.user import User

#: Longest note body. Enforced by the schema and again by a check constraint.
MAX_NOTE_LENGTH: Final[int] = 4_000


class ReviewerNote(UUIDPkMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "reviewer_notes"
    __table_args__ = (
        CheckConstraint("length(body) > 0", name="body_not_empty"),
        CheckConstraint(f"length(body) <= {MAX_NOTE_LENGTH}", name="body_length"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        # A note at revision 1 has never been edited, and an edited note says
        # who edited it and when — all three agree, or the row is refused.
        CheckConstraint(
            "(revision = 1) = (edited_at IS NULL) AND (edited_at IS NULL) = (edited_by IS NULL)",
            name="edit_stamp_consistent",
        ),
        # The thread read, and the per-turn count the transcript carries
        # (architecture §4.2). Partial: deleted notes are never read here.
        Index(
            "ix_reviewer_notes_message_created",
            "message_id",
            "created_at",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    #: RESTRICT: an annotation's author never silently disappears from it.
    author_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)

    #: 1 for a note as written; one more for every edit.
    revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    #: Who wrote the current body, if not the author — an Admin may edit any note.
    edited_by: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ``lazy="raise"``: every read path loads what it serialises, explicitly.
    message: Mapped[Message] = relationship(lazy="raise")
    author: Mapped[User] = relationship(foreign_keys=[author_id], lazy="raise")
    editor: Mapped[User | None] = relationship(foreign_keys=[edited_by], lazy="raise")


class ReviewerNoteRevision(UUIDPkMixin, Base):
    """A body a note used to have — append-only, refused UPDATE by the database."""

    __tablename__ = "reviewer_note_revisions"
    __table_args__ = (
        UniqueConstraint("note_id", "revision", name="uq_reviewer_note_revisions_revision"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint("superseded_at >= written_at", name="superseded_after_written"),
    )

    note_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("reviewer_notes.id", ondelete="CASCADE"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    written_by: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    #: When this body was written — the note's creation, or the edit that made it.
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: When an edit replaced it.
    superseded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    writer: Mapped[User] = relationship(lazy="raise")
