"""Data access for refresh tokens and password-reset tokens."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.models.auth_token import PasswordResetToken, RefreshToken
from app.repositories.base import BaseRepository


class RefreshTokenRepository(BaseRepository[RefreshToken]):
    model = RefreshToken

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Fetch by digest, including revoked rows.

        Revoked rows must be returned, not filtered out: a presented token that
        matches a revoked row is precisely the reuse signal, and a query that
        hides it would report "unknown token" and silently lose the detection.
        """
        query = select(RefreshToken).where(RefreshToken.token_hash == token_hash).limit(1)
        return (await self.session.execute(query)).scalar_one_or_none()

    async def list_active_for_user(self, user_id: uuid.UUID) -> list[RefreshToken]:
        """Live sessions, newest first. Served by the partial index on this table."""
        query = (
            select(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > datetime.now(UTC),
            )
            .order_by(RefreshToken.created_at.desc())
        )
        return list((await self.session.execute(query)).scalars().all())

    async def revoke(self, token: RefreshToken, *, reason: str) -> None:
        token.revoked_at = datetime.now(UTC)
        token.revoked_reason = reason
        await self.session.flush()

    async def revoke_family(self, family_id: uuid.UUID, *, reason: str) -> int:
        """Revoke every live token descended from one login.

        A single statement rather than a fetch-then-loop: reuse detection is a
        response to a possible active attack, so the window between detecting and
        revoking should be as close to zero as the database allows.
        """
        statement = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC), revoked_reason=reason)
        )
        return await self.execute_dml(statement)

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, reason: str) -> int:
        statement = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC), revoked_reason=reason)
        )
        return await self.execute_dml(statement)

    async def touch(self, token: RefreshToken) -> None:
        token.last_used_at = datetime.now(UTC)
        await self.session.flush()


class PasswordResetTokenRepository(BaseRepository[PasswordResetToken]):
    model = PasswordResetToken

    async def get_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        query = (
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash).limit(1)
        )
        return (await self.session.execute(query)).scalar_one_or_none()

    async def invalidate_outstanding(self, user_id: uuid.UUID) -> int:
        """Burn any unredeemed reset tokens for this user.

        Called when a new one is issued and again when a password changes, so at
        most one reset link is ever live for an account.
        """
        statement = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
        return await self.execute_dml(statement)
