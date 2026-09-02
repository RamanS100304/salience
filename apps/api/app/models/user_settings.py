"""Per-user preferences.

A separate table rather than columns on ``users`` because preferences change
often and identity almost never does, and because the shape of this row will
keep growing as later modules add dashboard layout and notification rules.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.user import User

#: Above this confidence, a High-risk prediction is surfaced as needing review.
#: Configurable per user because reviewers and researchers tolerate different
#: false-positive rates.
DEFAULT_HIGH_RISK_THRESHOLD = 0.70


class UserSettings(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint(
            "high_risk_threshold >= 0 AND high_risk_threshold <= 1",
            name="high_risk_threshold_range",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    theme: Mapped[str] = mapped_column(
        String(16), nullable=False, default="dark", server_default="dark"
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UTC", server_default="UTC"
    )

    high_risk_threshold: Mapped[float] = mapped_column(
        Numeric(3, 2),
        nullable=False,
        default=DEFAULT_HIGH_RISK_THRESHOLD,
        server_default=text(str(DEFAULT_HIGH_RISK_THRESHOLD)),
    )

    notification_prefs: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    dashboard_layout: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    user: Mapped[User] = relationship(back_populates="settings")
