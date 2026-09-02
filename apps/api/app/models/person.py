"""The Person aggregate — a pseudonymous subject of analysis.

ADR-008 is enforced here structurally rather than by policy: there is no name
column, no email column, and no contact field, so the platform cannot store
identifying information about a subject even if someone tries to. What exists is
a ``code`` the researcher chooses ("Person A"), an optional free-text
description of the cohort or context, and a coarse age band.

A Person is the root of the conversation hierarchy: Person → Session → Message.
Everything below it is reached through it, and every authorization decision in
M3 ultimately resolves to "who owns this Person".
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import AgeBand
from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.conversation_session import ConversationSession


class Person(UUIDPkMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "persons"
    __table_args__ = (
        # The scoped list from architecture §4.2. Partial, so the index holds
        # only rows the application will ever read back.
        Index(
            "ix_persons_owner_active",
            "owner_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # A code identifies a subject *within one researcher's work*, so
        # uniqueness is scoped to the owner rather than global — two researchers
        # may both have a "Person A" and they are not the same subject.
        #
        # Partial on ``deleted_at IS NULL`` for a practical reason: without it,
        # soft-deleting "Person A" would permanently consume that code, and the
        # researcher could never create another. Deletion is reversible (ADR-007),
        # so the name it held has to be reusable too.
        Index(
            "uq_persons_owner_code_active",
            "owner_id",
            "code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    #: RESTRICT rather than CASCADE. The admin purge in ADR-007 is the only path
    #: that hard-deletes anything, and removing an account should not silently
    #: destroy the research data attached to it — reassigning or purging that
    #: data has to be a deliberate second act.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    #: The pseudonym. Unique per owner among live rows.
    code: Mapped[str] = mapped_column(String(64), nullable=False)

    description: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)

    age_band: Mapped[AgeBand | None] = mapped_column(
        Enum(AgeBand, name="person_age_band", native_enum=True, validate_strings=True),
        nullable=True,
        default=None,
    )

    #: Open-ended research context — cohort, study arm, referral source. Named
    #: ``attributes`` rather than ``metadata`` (as the ER diagram has it) because
    #: ``metadata`` is reserved on a SQLAlchemy declarative class: ``Base.metadata``
    #: is the schema registry. Mapping the attribute to a differently-named column
    #: would leave the model and the database disagreeing on every read of the
    #: schema, so the column is renamed rather than aliased.
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    #: ``noload`` because a person is never fetched in order to walk its sessions
    #: — the session list is its own paginated endpoint. The cascade exists only
    #: so the admin purge removes the subtree in one statement.
    sessions: Mapped[list[ConversationSession]] = relationship(
        back_populates="person",
        cascade="all, delete-orphan",
        lazy="noload",
        passive_deletes=True,
    )
