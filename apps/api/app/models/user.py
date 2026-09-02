"""The User aggregate."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, Integer, String, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.permissions import Role
from app.models.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.auth_token import PasswordResetToken, RefreshToken
    from app.models.user_settings import UserSettings


class User(UUIDPkMixin, TimestampMixin, Base):
    """An operator of the platform — never a subject of analysis.

    Subjects are ``Person`` rows and are pseudonymous by schema (ADR-008). The
    only personal data in this database belongs to the researchers and reviewers
    using the tool, and it is confined to this table.
    """

    __tablename__ = "users"

    # CITEXT rather than a lowercased column: case-insensitive uniqueness is a
    # property of the data, so the database should enforce it rather than every
    # call site remembering to normalise.
    email: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True, index=True)

    #: Argon2id digest. The algorithm and its parameters are embedded in the
    #: string, which is what makes transparent rehashing on login possible.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    full_name: Mapped[str] = mapped_column(String(120), nullable=False)

    role: Mapped[Role] = mapped_column(
        Enum(Role, name="user_role", native_enum=True, validate_strings=True),
        nullable=False,
        default=Role.RESEARCHER,
        server_default=Role.RESEARCHER.value,
        index=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    #: Set when the operator confirms their address. Unverified accounts are
    #: still usable in M1; enforcement is a policy decision for M9.
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    # --- brute-force throttling ------------------------------------------------
    # Counted per account, not only per IP: an attacker with many addresses still
    # has exactly one target email.
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    # --- relationships ---------------------------------------------------------
    settings: Mapped[UserSettings] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="noload"
    )
    password_reset_tokens: Mapped[list[PasswordResetToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="noload"
    )

    @property
    def is_locked(self) -> bool:
        """Whether the account is currently refusing logins."""
        return self.locked_until is not None and self.locked_until > datetime.now(UTC)
