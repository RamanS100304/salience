"""User read and administration use cases."""

from __future__ import annotations

import uuid

from app.core.exceptions import NotFoundError
from app.core.pagination import Page, PageParams
from app.core.permissions import permissions_for
from app.models.user import User
from app.repositories.protocols import UserRepositoryProtocol
from app.schemas.user import CurrentUser, UserPublic, UserSettingsRead


class UserService:
    def __init__(self, users: UserRepositoryProtocol) -> None:
        self._users = users

    async def get(self, user_id: uuid.UUID) -> User:
        user = await self._users.get(user_id)
        if user is None:
            raise NotFoundError.for_entity("User", user_id)
        return user

    @staticmethod
    def to_current_user(user: User) -> CurrentUser:
        """Project a User onto the ``/auth/me`` payload.

        The resolved permission set travels with the user so the frontend gates
        controls on capabilities rather than re-deriving the role matrix in
        TypeScript. One definition, in ``app/core/permissions.py``.
        """
        return CurrentUser(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active,
            created_at=user.created_at,
            last_login_at=user.last_login_at,
            permissions=sorted(permissions_for(user.role)),
            settings=(UserSettingsRead.model_validate(user.settings) if user.settings else None),
        )

    async def list_users(self, params: PageParams) -> Page[UserPublic]:
        """Administration listing.

        Ordered by creation time descending — the newest accounts are the ones an
        administrator is usually looking for.
        """
        users, total = await self._users.paginate(params=params, order_by=User.created_at.desc())
        return Page[UserPublic].build(
            items=[UserPublic.model_validate(user) for user in users],
            params=params,
            total_items=total,
        )
