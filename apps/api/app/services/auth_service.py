"""Authentication use cases.

This service owns every rule about who may hold a session and for how long. It
knows nothing about HTTP: it raises domain errors, and ``app/api/errors.py``
turns those into responses.

Three behaviours here are worth understanding before changing anything:

**Refresh rotation with reuse detection.** Every login opens a token *family*.
Each refresh revokes the presented token and issues a successor in the same
family. Presenting an already-revoked token therefore means the token was
replayed — either by an attacker holding a copy, or by the legitimate client
after the attacker used it first. Either way the whole family is revoked, which
converts a stolen refresh token from indefinite access into one successful use
followed by a forced logout and a permanent audit entry.

**No account enumeration.** Login answers identically for an unknown address and
a wrong password, and burns the same amount of CPU on both paths. Password reset
returns 202 whether or not the address exists. An endpoint that reveals which
emails are registered is a data leak in a clinical-adjacent product.

**Absolute session lifetime.** A rotated token inherits its predecessor's expiry
rather than getting a fresh window, so a family dies a fixed interval after the
login that opened it. Sliding expiry would let a stolen family live forever.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.core.config import Settings
from app.core.context import RequestContext
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.logging import get_logger
from app.core.permissions import Role
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    password_needs_rehash,
    refresh_token_expiry,
    reset_token_expiry,
    verify_dummy_password,
    verify_password,
)
from app.mail.contracts import Mailer
from app.mail.templates import password_changed, password_reset
from app.models.audit_log import AuditAction
from app.models.auth_token import PasswordResetToken, RefreshToken
from app.models.user import User
from app.models.user_settings import UserSettings
from app.repositories.protocols import (
    PasswordResetTokenRepositoryProtocol,
    RefreshTokenRepositoryProtocol,
    UserRepositoryProtocol,
)
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    SessionSummary,
    TokenPair,
)
from app.services.audit_service import AuditService

logger = get_logger(__name__)

#: Revocation reasons, recorded on the token row so the trail explains itself.
REASON_ROTATED = "rotated"
REASON_LOGOUT = "logout"
REASON_REUSE = "reuse_detected"
REASON_PASSWORD_CHANGED = "password_changed"  # noqa: S105 - a reason code
REASON_REVOKED_BY_USER = "revoked_by_user"
REASON_ACCOUNT_DISABLED = "account_disabled"

#: One message for every failed credential check, so the response body cannot be
#: used to distinguish "no such user" from "wrong password".
_INVALID_CREDENTIALS = "Incorrect email or password."


class AuthService:
    def __init__(
        self,
        *,
        users: UserRepositoryProtocol,
        refresh_tokens: RefreshTokenRepositoryProtocol,
        reset_tokens: PasswordResetTokenRepositoryProtocol,
        audit: AuditService,
        mailer: Mailer,
        settings: Settings,
        uow: UnitOfWork,
    ) -> None:
        self._users = users
        self._refresh_tokens = refresh_tokens
        self._reset_tokens = reset_tokens
        self._audit = audit
        self._mailer = mailer
        self._settings = settings
        self._uow = uow

    # ----------------------------------------------------------- registration

    async def register(self, data: RegisterRequest, context: RequestContext) -> User:
        """Create an account with the default role.

        The role is never taken from the request. A signup endpoint that accepts
        a role is a privilege-escalation endpoint.
        """
        if await self._users.email_exists(data.email):
            # The address is echoed back deliberately: the person is sitting in
            # front of a signup form they submitted, and telling them "that email
            # is already registered" is the only useful thing to say. The
            # enumeration concern applies to login and reset, which answer
            # uniformly, not to a form the user is actively filling in.
            raise ConflictError(
                "An account with that email already exists.", code="EMAIL_ALREADY_REGISTERED"
            )

        user = User(
            email=data.email,
            full_name=data.full_name,
            password_hash=hash_password(data.password),
            role=Role.RESEARCHER,
            is_active=True,
        )
        user.settings = UserSettings()
        await self._users.add(user)

        await self._audit.record(
            action=AuditAction.AUTH_REGISTER,
            context=context,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
            changes={"email": user.email, "role": user.role.value},
        )
        await self._uow.commit()
        logger.info("user_registered", user_id=str(user.id), role=user.role.value)
        return user

    # ------------------------------------------------------------------ login

    async def login(self, data: LoginRequest, context: RequestContext) -> tuple[User, TokenPair]:
        user = await self._users.get_by_email(data.email)

        if user is None:
            # Same work, same elapsed time, same message as a wrong password.
            verify_dummy_password()
            await self._audit.record(
                action=AuditAction.AUTH_LOGIN_FAILED,
                context=context,
                changes={"email": data.email, "reason": "unknown_account"},
            )
            await self._uow.commit()
            raise AuthenticationError(_INVALID_CREDENTIALS, code="INVALID_CREDENTIALS")

        if user.is_locked:
            await self._audit.record(
                action=AuditAction.AUTH_LOGIN_LOCKED,
                context=context,
                actor_id=user.id,
                changes={
                    "locked_until": user.locked_until.isoformat() if user.locked_until else None
                },
            )
            # Committed before raising, like every other refused sign-in: the
            # request's rollback would otherwise discard the entry.
            await self._uow.commit()
            raise AuthenticationError(
                "Too many failed attempts. Try again shortly.", code="ACCOUNT_LOCKED"
            )

        if not verify_password(data.password, user.password_hash):
            await self._register_failed_attempt(user, context)
            raise AuthenticationError(_INVALID_CREDENTIALS, code="INVALID_CREDENTIALS")

        if not user.is_active:
            # Checked after the password, so a disabled account is not detectable
            # without already knowing the credentials.
            await self._audit.record(
                action=AuditAction.AUTH_LOGIN_FAILED,
                context=context,
                actor_id=user.id,
                changes={"reason": "account_disabled"},
            )
            await self._uow.commit()
            raise AuthorizationError(
                "This account has been deactivated. Contact an administrator.",
                code="ACCOUNT_DISABLED",
            )

        # Successful login clears the throttle and, if the hashing parameters
        # have been raised since this password was set, silently upgrades it.
        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = datetime.now(UTC)
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(data.password)
            logger.info("password_rehashed", user_id=str(user.id))

        tokens = await self._issue_token_pair(
            user=user,
            context=context,
            family_id=uuid.uuid4(),
            remember_me=data.remember_me,
        )

        await self._audit.record(
            action=AuditAction.AUTH_LOGIN,
            context=context,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
            changes={"remember_me": data.remember_me},
        )
        await self._uow.commit()
        return user, tokens

    async def _register_failed_attempt(self, user: User, context: RequestContext) -> None:
        user.failed_login_attempts += 1
        locked = user.failed_login_attempts >= self._settings.LOGIN_MAX_FAILED_ATTEMPTS
        if locked:
            user.locked_until = datetime.now(UTC) + timedelta(
                minutes=self._settings.LOGIN_LOCKOUT_MINUTES
            )
            user.failed_login_attempts = 0

        await self._audit.record(
            action=AuditAction.AUTH_LOGIN_FAILED,
            context=context,
            actor_id=user.id,
            changes={"reason": "bad_password", "locked": locked},
        )
        # Committed before the caller raises: a lockout counter that rolls back
        # with the failed request would never reach the threshold.
        await self._uow.commit()

    # ---------------------------------------------------------------- refresh

    async def refresh(self, presented_token: str, context: RequestContext) -> TokenPair:
        token_hash = hash_opaque_token(presented_token)
        stored = await self._refresh_tokens.get_by_hash(token_hash)

        if stored is None:
            raise AuthenticationError(
                "That session is no longer valid.", code="INVALID_REFRESH_TOKEN"
            )

        if stored.revoked_at is not None:
            # Reuse. Either a replay or a stolen token racing the real client.
            # Revoke the family and make the user sign in again.
            revoked = await self._refresh_tokens.revoke_family(
                stored.family_id, reason=REASON_REUSE
            )
            await self._audit.record(
                action=AuditAction.AUTH_TOKEN_REUSE_DETECTED,
                context=context,
                actor_id=stored.user_id,
                entity_type="refresh_token",
                entity_id=stored.id,
                changes={
                    "family_id": str(stored.family_id),
                    "tokens_revoked": revoked,
                    "original_reason": stored.revoked_reason,
                },
            )
            logger.warning(
                "refresh_token_reuse_detected",
                user_id=str(stored.user_id),
                family_id=str(stored.family_id),
                tokens_revoked=revoked,
            )
            # The revocation is the security response; it must outlive the 401.
            await self._uow.commit()
            raise AuthenticationError(
                "That session was ended for security reasons. Please sign in again.",
                code="TOKEN_REUSE_DETECTED",
            )

        if stored.expires_at <= datetime.now(UTC):
            raise AuthenticationError("That session has expired.", code="REFRESH_TOKEN_EXPIRED")

        user = await self._users.get(stored.user_id)
        if user is None or not user.is_active:
            await self._refresh_tokens.revoke_family(
                stored.family_id, reason=REASON_ACCOUNT_DISABLED
            )
            raise AuthorizationError("This account is no longer active.", code="ACCOUNT_DISABLED")

        await self._refresh_tokens.revoke(stored, reason=REASON_ROTATED)

        tokens = await self._issue_token_pair(
            user=user,
            context=context,
            family_id=stored.family_id,
            # The successor inherits the family's absolute deadline.
            expires_at=stored.expires_at,
        )

        await self._audit.record(
            action=AuditAction.AUTH_TOKEN_REFRESHED,
            context=context,
            actor_id=user.id,
            entity_type="refresh_token",
            entity_id=stored.id,
            changes={"family_id": str(stored.family_id)},
        )
        await self._uow.commit()
        return tokens

    # ----------------------------------------------------------------- logout

    async def logout(
        self,
        *,
        presented_token: str | None,
        all_sessions: bool,
        user_id: uuid.UUID | None,
        context: RequestContext,
    ) -> None:
        """End one session, or all of them.

        Idempotent on purpose: signing out with a token that is already dead is
        not an error, it is the desired end state.
        """
        revoked = 0

        if all_sessions and user_id is not None:
            revoked = await self._refresh_tokens.revoke_all_for_user(user_id, reason=REASON_LOGOUT)
        elif presented_token:
            stored = await self._refresh_tokens.get_by_hash(hash_opaque_token(presented_token))
            if stored is not None and stored.revoked_at is None:
                await self._refresh_tokens.revoke(stored, reason=REASON_LOGOUT)
                revoked = 1

        await self._audit.record(
            action=AuditAction.AUTH_LOGOUT,
            context=context,
            actor_id=user_id,
            changes={"all_sessions": all_sessions, "tokens_revoked": revoked},
        )
        await self._uow.commit()

    # -------------------------------------------------------- password reset

    async def request_password_reset(self, email: str, context: RequestContext) -> None:
        """Issue a reset link if the address exists. Reveals nothing either way.

        The caller always returns 202. A delivery failure is logged but not
        raised, because propagating it would let an attacker distinguish a real
        address (mail attempted, maybe slow) from an unknown one (instant).
        """
        user = await self._users.get_by_email(email)
        if user is None or not user.is_active:
            logger.info("password_reset_requested_for_unknown_account", email=email)
            return

        await self._reset_tokens.invalidate_outstanding(user.id)

        token = generate_opaque_token()
        await self._reset_tokens.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_opaque_token(token),
                expires_at=reset_token_expiry(
                    minutes=self._settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
                ),
                requested_ip=context.ip_address,
            )
        )

        await self._audit.record(
            action=AuditAction.AUTH_PASSWORD_RESET_REQUESTED,
            context=context,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
        )
        await self._uow.commit()

        reset_url = f"{self._settings.APP_PUBLIC_URL.rstrip('/')}/reset-password?token={token}"
        try:
            await self._mailer.send(
                password_reset(
                    to=user.email,
                    full_name=user.full_name,
                    reset_url=reset_url,
                    expires_minutes=self._settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES,
                )
            )
        except Exception as exc:
            logger.error("password_reset_email_failed", user_id=str(user.id), error=str(exc))

    async def reset_password(
        self, *, token: str, new_password: str, context: RequestContext
    ) -> None:
        stored = await self._reset_tokens.get_by_hash(hash_opaque_token(token))

        if stored is None or not stored.is_redeemable:
            raise ValidationFailedError(
                "That reset link is invalid or has expired. Request a new one.",
                code="INVALID_RESET_TOKEN",
            )

        user = await self._users.get(stored.user_id)
        if user is None or not user.is_active:
            raise ValidationFailedError(
                "That reset link is invalid or has expired. Request a new one.",
                code="INVALID_RESET_TOKEN",
            )

        stored.used_at = datetime.now(UTC)
        await self._apply_new_password(user, new_password)

        await self._audit.record(
            action=AuditAction.AUTH_PASSWORD_RESET_COMPLETED,
            context=context,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
        )
        await self._uow.commit()
        await self._notify_password_changed(user)

    async def change_password(
        self, *, user: User, data: ChangePasswordRequest, context: RequestContext
    ) -> None:
        if not verify_password(data.current_password, user.password_hash):
            raise AuthenticationError(
                "Your current password is incorrect.", code="INVALID_CREDENTIALS"
            )

        await self._apply_new_password(user, data.new_password)

        await self._audit.record(
            action=AuditAction.AUTH_PASSWORD_CHANGED,
            context=context,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
        )
        await self._uow.commit()
        await self._notify_password_changed(user)

    async def _apply_new_password(self, user: User, new_password: str) -> None:
        """Set the password and end every session.

        Revoking all sessions is the point of changing a password after a
        compromise. Leaving the attacker's session alive would make the change
        cosmetic.
        """
        user.password_hash = hash_password(new_password)
        user.failed_login_attempts = 0
        user.locked_until = None
        await self._reset_tokens.invalidate_outstanding(user.id)
        await self._refresh_tokens.revoke_all_for_user(user.id, reason=REASON_PASSWORD_CHANGED)

    async def _notify_password_changed(self, user: User) -> None:
        try:
            await self._mailer.send(password_changed(to=user.email, full_name=user.full_name))
        except Exception as exc:
            logger.error("password_changed_email_failed", user_id=str(user.id), error=str(exc))

    # --------------------------------------------------------------- sessions

    async def list_sessions(
        self, *, user_id: uuid.UUID, current_family_id: uuid.UUID | None = None
    ) -> list[SessionSummary]:
        """Live sessions, with the caller's own marked.

        Identified by family rather than by token, because the caller presents an
        access token and never a refresh token — and the family is exactly the
        stable identity of a session across every rotation within it.
        """
        tokens = await self._refresh_tokens.list_active_for_user(user_id)
        return [
            SessionSummary(
                id=token.id,
                created_at=token.created_at,
                last_used_at=token.last_used_at,
                expires_at=token.expires_at,
                user_agent=token.user_agent,
                ip_address=token.ip_address,
                is_current=token.family_id == current_family_id,
            )
            for token in tokens
        ]

    async def revoke_session(
        self, *, user_id: uuid.UUID, session_id: uuid.UUID, context: RequestContext
    ) -> None:
        """Revoke one session, by family.

        Revoking the family rather than the single row matters: the row the user
        clicked is only the newest link in a rotation chain, and killing it alone
        would leave the chain resumable from an older token.
        """
        token = await self._refresh_tokens.get(session_id)
        if token is None or token.user_id != user_id:
            # Deliberately indistinguishable from "not yours" (ADR-008 reasoning).
            raise NotFoundError.for_entity("Session", session_id)

        revoked = await self._refresh_tokens.revoke_family(
            token.family_id, reason=REASON_REVOKED_BY_USER
        )
        await self._audit.record(
            action=AuditAction.AUTH_SESSION_REVOKED,
            context=context,
            actor_id=user_id,
            entity_type="refresh_token",
            entity_id=session_id,
            changes={"family_id": str(token.family_id), "tokens_revoked": revoked},
        )
        await self._uow.commit()

    # --------------------------------------------------------------- internals

    async def _issue_token_pair(
        self,
        *,
        user: User,
        context: RequestContext,
        family_id: uuid.UUID,
        remember_me: bool = False,
        expires_at: datetime | None = None,
    ) -> TokenPair:
        access_token = create_access_token(
            user_id=user.id,
            role=user.role,
            family_id=family_id,
            secret_key=self._settings.JWT_SECRET_KEY,
            algorithm=self._settings.JWT_ALGORITHM,
            expires_minutes=self._settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        )

        refresh_plain = generate_opaque_token()
        lifetime_days = (
            self._settings.REFRESH_TOKEN_REMEMBER_ME_DAYS
            if remember_me
            else self._settings.REFRESH_TOKEN_EXPIRE_DAYS
        )

        await self._refresh_tokens.add(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_opaque_token(refresh_plain),
                family_id=family_id,
                expires_at=expires_at or refresh_token_expiry(days=lifetime_days),
                user_agent=context.short_user_agent,
                ip_address=context.ip_address,
                last_used_at=datetime.now(UTC),
            )
        )

        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_plain,
            expires_in=self._settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
