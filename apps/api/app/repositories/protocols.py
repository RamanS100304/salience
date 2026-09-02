"""The interfaces the service layer depends on.

Services import these, never the concrete repositories. That is the dependency
inversion in ADR-004, and it has a very practical consequence: every service test
in ``tests/unit`` runs against in-memory fakes that satisfy these protocols, so
the business rules are tested without a database, in milliseconds, deterministically.

Add a method here only when a service actually needs it. A protocol that mirrors
every method of its implementation is not an abstraction, it is a duplicate.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from app.core.pagination import PageParams
from app.models.audit_log import AuditLog
from app.models.auth_token import PasswordResetToken, RefreshToken
from app.models.user import User


class UserRepositoryProtocol(Protocol):
    async def get(self, entity_id: uuid.UUID, *, include_deleted: bool = False) -> User | None: ...

    async def get_by_email(self, email: str) -> User | None: ...

    async def email_exists(self, email: str) -> bool: ...

    async def add(self, entity: User) -> User: ...

    async def paginate(
        self,
        *,
        params: PageParams,
        filters: list[object] | None = None,
        order_by: object | None = None,
        include_deleted: bool = False,
    ) -> tuple[list[User], int]: ...


class RefreshTokenRepositoryProtocol(Protocol):
    async def get_by_hash(self, token_hash: str) -> RefreshToken | None: ...

    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> RefreshToken | None: ...

    async def add(self, entity: RefreshToken) -> RefreshToken: ...

    async def list_active_for_user(self, user_id: uuid.UUID) -> list[RefreshToken]: ...

    async def revoke(self, token: RefreshToken, *, reason: str) -> None: ...

    async def revoke_family(self, family_id: uuid.UUID, *, reason: str) -> int: ...

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, reason: str) -> int: ...


class PasswordResetTokenRepositoryProtocol(Protocol):
    async def get_by_hash(self, token_hash: str) -> PasswordResetToken | None: ...

    async def add(self, entity: PasswordResetToken) -> PasswordResetToken: ...

    async def invalidate_outstanding(self, user_id: uuid.UUID) -> int: ...


class AuditRepositoryProtocol(Protocol):
    async def add(self, entity: AuditLog) -> AuditLog: ...
