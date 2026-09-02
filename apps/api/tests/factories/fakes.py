"""In-memory doubles for the service-layer unit tests.

Each satisfies the corresponding protocol in ``app.repositories.protocols``, so
``AuthService`` cannot tell them from the real thing. That is the payoff of the
dependency inversion in ADR-004: every rule in the service — lockout thresholds,
rotation, reuse detection, single-use reset tokens — is tested in milliseconds,
deterministically, with no database and no network.

These are doubles, not mocks. They implement the behaviour rather than recording
calls, so a test asserts on resulting state ("the family is revoked") instead of
on interactions ("revoke_family was called"), and therefore keeps passing when
the implementation is refactored.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.mail.contracts import EmailMessage
from app.models.audit_log import AuditLog
from app.models.auth_token import PasswordResetToken, RefreshToken
from app.models.user import User


def _persist(entity: Any) -> Any:
    """Fill in what the database would have filled in on flush."""
    if getattr(entity, "id", None) is None:
        entity.id = uuid7()
    now = datetime.now(UTC)
    for field in ("created_at", "updated_at"):
        if hasattr(entity, field) and getattr(entity, field) is None:
            setattr(entity, field, now)
    return entity


class FakeUserRepository:
    def __init__(self, users: list[User] | None = None) -> None:
        self.users: list[User] = [_persist(u) for u in (users or [])]

    async def get(self, entity_id: uuid.UUID, *, include_deleted: bool = False) -> User | None:
        return next((u for u in self.users if u.id == entity_id), None)

    async def get_with_settings(self, user_id: Any) -> User | None:
        return await self.get(user_id)

    async def get_by_email(self, email: str) -> User | None:
        # CITEXT is case-insensitive in the database; mirror that here or the
        # fake would accept behaviour the real repository rejects.
        return next((u for u in self.users if u.email.lower() == email.lower()), None)

    async def email_exists(self, email: str) -> bool:
        return await self.get_by_email(email) is not None

    async def add(self, entity: User) -> User:
        self.users.append(_persist(entity))
        return entity

    async def paginate(
        self,
        *,
        params: PageParams,
        filters: list[Any] | None = None,
        order_by: Any | None = None,
        include_deleted: bool = False,
    ) -> tuple[list[User], int]:
        start = params.offset
        return self.users[start : start + params.limit], len(self.users)


class FakeRefreshTokenRepository:
    def __init__(self) -> None:
        self.tokens: list[RefreshToken] = []

    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> RefreshToken | None:
        return next((t for t in self.tokens if t.id == entity_id), None)

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        # Revoked rows are returned deliberately — that match is the reuse signal.
        return next((t for t in self.tokens if t.token_hash == token_hash), None)

    async def add(self, entity: RefreshToken) -> RefreshToken:
        self.tokens.append(_persist(entity))
        return entity

    async def list_active_for_user(self, user_id: uuid.UUID) -> list[RefreshToken]:
        now = datetime.now(UTC)
        return [
            t
            for t in self.tokens
            if t.user_id == user_id and t.revoked_at is None and t.expires_at > now
        ]

    async def revoke(self, token: RefreshToken, *, reason: str) -> None:
        token.revoked_at = datetime.now(UTC)
        token.revoked_reason = reason

    async def revoke_family(self, family_id: uuid.UUID, *, reason: str) -> int:
        count = 0
        for token in self.tokens:
            if token.family_id == family_id and token.revoked_at is None:
                token.revoked_at = datetime.now(UTC)
                token.revoked_reason = reason
                count += 1
        return count

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, reason: str) -> int:
        count = 0
        for token in self.tokens:
            if token.user_id == user_id and token.revoked_at is None:
                token.revoked_at = datetime.now(UTC)
                token.revoked_reason = reason
                count += 1
        return count


class FakePasswordResetTokenRepository:
    def __init__(self) -> None:
        self.tokens: list[PasswordResetToken] = []

    async def get_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        return next((t for t in self.tokens if t.token_hash == token_hash), None)

    async def add(self, entity: PasswordResetToken) -> PasswordResetToken:
        self.tokens.append(_persist(entity))
        return entity

    async def invalidate_outstanding(self, user_id: uuid.UUID) -> int:
        count = 0
        for token in self.tokens:
            if token.user_id == user_id and token.used_at is None:
                token.used_at = datetime.now(UTC)
                count += 1
        return count


class FakeAuditRepository:
    def __init__(self) -> None:
        self.entries: list[AuditLog] = []

    async def add(self, entity: AuditLog) -> AuditLog:
        self.entries.append(_persist(entity))
        return entity

    def actions(self) -> list[str]:
        return [entry.action for entry in self.entries]


class FakeUnitOfWork:
    """Records commits so a test can assert that a use case actually persisted."""

    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class FakeMailer:
    """Captures messages, and can be told to fail."""

    name = "fake"

    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[EmailMessage] = []
        self.fail = fail

    async def send(self, message: EmailMessage) -> None:
        if self.fail:
            raise RuntimeError("simulated delivery failure")
        self.sent.append(message)

    def last_link(self) -> str | None:
        """The reset URL from the most recent message, if any."""
        if not self.sent:
            return None
        for line in self.sent[-1].text_body.splitlines():
            if line.startswith("http"):
                return line.strip()
        return None
