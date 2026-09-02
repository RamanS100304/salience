"""User-facing wire schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.permissions import Permission, Role


class UserSettingsRead(BaseModel):
    """Per-user preferences, returned alongside the current user."""

    model_config = ConfigDict(from_attributes=True)

    theme: str
    timezone: str
    high_risk_threshold: float = Field(ge=0.0, le=1.0)


class UserPublic(BaseModel):
    """A user as seen by anyone permitted to see them."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class CurrentUser(UserPublic):
    """The authenticated user, as returned by ``GET /auth/me``.

    Carries the resolved permission set rather than only the role. The frontend
    then gates controls on capabilities instead of re-deriving the matrix in
    TypeScript, so there is exactly one definition of who may do what — and it
    lives in ``app/core/permissions.py``.
    """

    permissions: list[Permission]
    settings: UserSettingsRead | None = None


class UserUpdate(BaseModel):
    """Self-service profile changes."""

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
