"""Tags, and the tags applied to turns (M5a).

**Every user owns a vocabulary, and applies only their own tags (ADR-045).**
The ER diagram makes a tag unique per owner; the question M5a had to settle is
whose vocabulary a Reviewer tags with, since a Reviewer owns no subjects. The
answer is their own. A tag is a judgement, and attributing it is the point; a
tag applied by one user can never be removed by another's "replace the set";
and nobody's vocabulary fills up with someone else's labels.

The database enforces the second half. ``message_tags.tagged_by`` references
``tags(id, owner_id)`` *as a pair*, so a row saying "user A applied tag T" can
exist only if A owns T — whatever code writes it.

**Names are case-insensitive** — ``CITEXT``, as ``users.email`` is — so one
vocabulary cannot hold both "Crisis" and "crisis". Across vocabularies the same
name is allowed, and is how M8 will filter: by name, across every owner.

**Colours are palette slots, not values** (``TagColor``).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Final

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import TagColor
from app.models.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.user import User

#: Longest tag name. A tag is a label, not a sentence; notes are for sentences.
MAX_TAG_NAME_LENGTH: Final[int] = 40


class Tag(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_tags_owner_name"),
        # The target of ``message_tags``' composite foreign key. ``id`` alone is
        # already unique; the pair has to be declared unique to be referenced.
        UniqueConstraint("id", "owner_id", name="uq_tags_id_owner"),
        CheckConstraint(f"length(name) BETWEEN 1 AND {MAX_TAG_NAME_LENGTH}", name="name_length"),
        CheckConstraint("name::text = btrim(name::text)", name="name_trimmed"),
    )

    #: RESTRICT: a vocabulary in use never vanishes with its owner.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(CITEXT, nullable=False)
    color: Mapped[TagColor] = mapped_column(
        Enum(TagColor, name="tag_color", native_enum=True, validate_strings=True),
        nullable=False,
        default=TagColor.SLATE,
        server_default=TagColor.SLATE.value,
    )

    owner: Mapped[User] = relationship(lazy="raise")


class MessageTag(Base):
    """One tag applied to one turn, by the tag's owner."""

    __tablename__ = "message_tags"
    __table_args__ = (
        # Who may apply a tag is enforced here, not only in code: the applier
        # must be the tag's owner.
        ForeignKeyConstraint(
            ["tag_id", "tagged_by"],
            ["tags.id", "tags.owner_id"],
            name="fk_message_tags_tag_owner",
            ondelete="CASCADE",
        ),
        # The reverse lookup — every turn carrying a tag — that M8's tag filter
        # reads (architecture §4.2). The primary key serves the forward one.
        Index("ix_message_tags_tag_message", "tag_id", "message_id"),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True)
    tagged_by: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
