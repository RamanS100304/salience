"""Append-only audit trail.

Written by the service layer on every security-relevant mutation. Rows are never
updated and never deleted — an audit log that can be edited is not an audit log.

The table arrives in M1 because authentication is the first thing worth
auditing, and because token-reuse detection is only meaningful if the detection
leaves a permanent record. M9 adds the viewer and its filters on top of it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPkMixin
from app.models.types import InetString


class AuditAction:
    """Canonical action strings.

    A class of constants rather than an enum: the vocabulary grows with every
    module, and a database enum would need a migration each time. The values are
    dotted ``entity.verb`` pairs so they group cleanly when filtered.
    """

    AUTH_REGISTER: Final = "auth.register"
    AUTH_LOGIN: Final = "auth.login"
    AUTH_LOGIN_FAILED: Final = "auth.login_failed"
    AUTH_LOGIN_LOCKED: Final = "auth.login_locked"
    AUTH_LOGOUT: Final = "auth.logout"
    AUTH_TOKEN_REFRESHED: Final = "auth.token_refreshed"  # noqa: S105 - an action name, not a credential
    AUTH_TOKEN_REUSE_DETECTED: Final = "auth.token_reuse_detected"  # noqa: S105 - an action name, not a credential
    AUTH_PASSWORD_RESET_REQUESTED: Final = "auth.password_reset_requested"  # noqa: S105 - an action name, not a credential
    AUTH_PASSWORD_RESET_COMPLETED: Final = "auth.password_reset_completed"  # noqa: S105 - an action name, not a credential
    AUTH_PASSWORD_CHANGED: Final = "auth.password_changed"  # noqa: S105 - an action name, not a credential
    AUTH_SESSION_REVOKED: Final = "auth.session_revoked"

    # --- M3: the conversation hierarchy ------------------------------------
    PERSON_CREATED: Final = "person.create"
    PERSON_UPDATED: Final = "person.update"
    PERSON_DELETED: Final = "person.delete"
    SESSION_CREATED: Final = "session.create"
    SESSION_UPDATED: Final = "session.update"
    SESSION_DELETED: Final = "session.delete"
    MESSAGE_CREATED: Final = "message.create"
    MESSAGE_IMPORTED: Final = "message.import"
    MESSAGE_UPDATED: Final = "message.update"
    MESSAGE_DELETED: Final = "message.delete"

    # --- M4: analysis --------------------------------------------------------
    MESSAGE_ANALYZED: Final = "message.analyze"
    SESSION_ANALYZED: Final = "session.analyze"

    # --- M5a: annotation -----------------------------------------------------
    # Ids, positions and counts only — never a note's text or a tag's name. An
    # annotation is a judgement about a person, and the audit trail records
    # that one was made and by whom, not what it said.
    NOTE_CREATED: Final = "note.create"
    NOTE_UPDATED: Final = "note.update"
    NOTE_DELETED: Final = "note.delete"
    TAG_CREATED: Final = "tag.create"
    MESSAGE_TAGGED: Final = "message.tag"

    # --- M7: reports ---------------------------------------------------------
    # Ids, scope and sizes only. A report's text is message text, and the audit
    # trail records that a report was made and fetched, never what it said.
    REPORT_REQUESTED: Final = "report.request"
    REPORT_GENERATED: Final = "report.generate"
    REPORT_FAILED: Final = "report.fail"
    REPORT_DOWNLOADED: Final = "report.download"
    REPORT_FILE_REMOVED: Final = "report.file_remove"
    #: A report erased by a person, row and file (ADR-075); ids and status only.
    REPORT_DELETED: Final = "report.delete"
    #: Every one of a person's own reports erased at once, with the count.
    REPORT_CLEARED: Final = "report.clear"


class AuditLog(UUIDPkMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        # The two access patterns the M9 audit viewer will use: "what did this
        # user do" and "what happened to this record".
        Index("ix_audit_logs_actor_created", "actor_id", "created_at"),
        Index("ix_audit_logs_entity", "entity_type", "entity_id"),
    )

    #: Null for actions with no authenticated actor — a failed login, or a
    #: password reset requested by an anonymous visitor.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(PgUUID(as_uuid=True), nullable=True)

    ip_address: Mapped[str | None] = mapped_column(InetString, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    #: Structured context. Never contains a credential, a token, or message text.
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True
    )
