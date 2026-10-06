"""Data access for the User aggregate."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        """Look a user up by address.

        ``users.email`` is CITEXT, so the comparison is case-insensitive in the
        database and no normalisation is needed here. Settings are eagerly loaded
        because every caller that fetches a user by email is about to return
        their profile. Joined, for the reason ``get_with_settings`` gives.
        """
        query = select(User).where(User.email == email).options(joinedload(User.settings)).limit(1)
        return (await self.session.execute(query)).scalar_one_or_none()

    async def get_with_settings(self, user_id: object) -> User | None:
        """The user behind an access token, with their settings, in one statement.

        Joined rather than ``selectin``-loaded (M5a, ADR-042). Settings are one
        row per user, and ``get_current_user`` calls this on every authenticated
        request, so a second SELECT was a second round trip — about 0.4 s on
        Neon — added to every request in the product.
        """
        query = select(User).where(User.id == user_id).options(joinedload(User.settings)).limit(1)
        return (await self.session.execute(query)).scalar_one_or_none()

    async def email_exists(self, email: str) -> bool:
        query = select(func.count()).select_from(User).where(User.email == email).limit(1)
        return bool((await self.session.execute(query)).scalar_one())
