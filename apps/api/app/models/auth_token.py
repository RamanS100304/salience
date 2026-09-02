"""Refresh tokens and password-reset tokens.

Neither table stores a usable secret. Both store the SHA-256 digest of an opaque
random token, so a database disclosure yields nothing an attacker can present.
The plaintext exists only in the response body and in the user's cookie.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDPkMixin
from app.models.types import InetString

if TYPE_CHECKING:
    from app.models.user import User


class RefreshToken(UUIDPkMixin, Base):
    """One issued refresh token, and its position in a rotation family.

    Every login starts a new **family**. Each refresh revokes the presented token
    and issues a successor carrying the same ``family_id``. Presenting a token
    that is already revoked therefore means one of two things — a replayed
    request, or a stolen token being used alongside the legitimate one — and both
    are handled the same way: the entire family is revoked at once.

    That is what converts a stolen refresh token from indefinite access into a
    single successful use followed by a forced logout and an audit entry.
    """

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        # Covers the "active sessions" read, which is the only hot query on this
        # table. Partial, because a revoked token is never listed and there will
        # eventually be far more revoked rows than live ones.
        Index(
            "ix_refresh_tokens_user_active",
            "user_id",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    #: SHA-256 of the opaque token. Unique so a replay cannot be ambiguous.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)

    #: Shared by every token descended from one login.
    family_id: Mapped[uuid.UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    #: Why it was revoked — "rotated", "logout", "reuse_detected", "password_changed".
    revoked_reason: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    # Context shown on the "active sessions" screen, so a user can recognise a
    # session that is not theirs.
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    ip_address: Mapped[str | None] = mapped_column(InetString, nullable=True, default=None)

    user: Mapped[User] = relationship(back_populates="refresh_tokens")

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > datetime.now(UTC)


class PasswordResetToken(UUIDPkMixin, Base):
    """A single-use, short-lived password reset grant."""

    __tablename__ = "password_reset_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    #: Set the moment the token is redeemed. Redemption is a state change, not a
    #: deletion, so a second attempt is distinguishable from an unknown token.
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    requested_ip: Mapped[str | None] = mapped_column(InetString, nullable=True, default=None)

    user: Mapped[User] = relationship(back_populates="password_reset_tokens")

    @property
    def is_redeemable(self) -> bool:
        return self.used_at is None and self.expires_at > datetime.now(UTC)
