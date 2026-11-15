"""AuthService behaviour, against in-memory repositories.

No database, no HTTP, no clock mocking beyond what the rules actually need.
Every assertion here is about a security property that would be expensive to
discover in production.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import Settings
from app.core.context import RequestContext
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.permissions import Role
from app.core.security import hash_opaque_token, hash_password, verify_password
from app.models.audit_log import AuditAction
from app.models.user import User
from app.models.user_settings import UserSettings
from app.schemas.auth import ChangePasswordRequest, LoginRequest, RegisterRequest
from app.services.audit_service import AuditService
from app.services.auth_service import (
    REASON_PASSWORD_CHANGED,
    REASON_REUSE,
    REASON_ROTATED,
    AuthService,
)
from tests.factories.fakes import (
    FakeAuditRepository,
    FakeMailer,
    FakePasswordResetTokenRepository,
    FakeRefreshTokenRepository,
    FakeUnitOfWork,
    FakeUserRepository,
)

PASSWORD = "correct-horse-battery"
CONTEXT = RequestContext(ip_address="203.0.113.7", user_agent="pytest/1.0")


def make_user(
    *, email: str = "rita@salience.example.com", role: Role = Role.RESEARCHER, active: bool = True
) -> User:
    user = User(
        email=email,
        full_name="Rita Researcher",
        password_hash=hash_password(PASSWORD),
        role=role,
        is_active=active,
    )
    user.id = uuid.uuid4()
    user.failed_login_attempts = 0
    user.locked_until = None
    user.settings = UserSettings()
    return user


class Harness:
    """Everything a test needs, wired the way the composition root wires it."""

    def __init__(
        self, *, users: list[User] | None = None, settings: Settings | None = None
    ) -> None:
        self.users = FakeUserRepository(users)
        self.refresh = FakeRefreshTokenRepository()
        self.reset = FakePasswordResetTokenRepository()
        self.audit_repo = FakeAuditRepository()
        self.uow = FakeUnitOfWork()
        self.mailer = FakeMailer()
        self.settings = settings or Settings(
            DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
            DIRECT_DATABASE_URL="postgresql+psycopg://u:p@localhost/db",
            JWT_SECRET_KEY="a" * 48,
        )
        self.service = AuthService(
            users=self.users,
            refresh_tokens=self.refresh,
            reset_tokens=self.reset,
            audit=AuditService(self.audit_repo),
            mailer=self.mailer,
            settings=self.settings,
            uow=self.uow,
        )


class TestRegistration:
    async def test_creates_a_researcher_with_settings(self) -> None:
        h = Harness()
        user = await h.service.register(
            RegisterRequest(
                email="new@salience.example.com", full_name="New Person", password=PASSWORD
            ),
            CONTEXT,
        )
        assert user.role is Role.RESEARCHER
        assert user.settings is not None
        assert h.uow.commits == 1

    async def test_password_is_never_stored_in_plaintext(self) -> None:
        h = Harness()
        user = await h.service.register(
            RegisterRequest(
                email="new@salience.example.com", full_name="New Person", password=PASSWORD
            ),
            CONTEXT,
        )
        assert PASSWORD not in user.password_hash
        assert verify_password(PASSWORD, user.password_hash)

    async def test_duplicate_email_conflicts(self) -> None:
        h = Harness(users=[make_user(email="taken@salience.example.com")])
        with pytest.raises(ConflictError):
            await h.service.register(
                RegisterRequest(
                    email="taken@salience.example.com", full_name="Imposter", password=PASSWORD
                ),
                CONTEXT,
            )

    async def test_duplicate_check_is_case_insensitive(self) -> None:
        h = Harness(users=[make_user(email="taken@salience.example.com")])
        with pytest.raises(ConflictError):
            await h.service.register(
                RegisterRequest(
                    email="TAKEN@salience.example.com", full_name="Imposter", password=PASSWORD
                ),
                CONTEXT,
            )


class TestLogin:
    async def test_successful_login_issues_a_token_pair(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        returned, tokens = await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD), CONTEXT
        )
        assert returned is user
        assert tokens.access_token and tokens.refresh_token
        assert len(h.refresh.tokens) == 1
        assert AuditAction.AUTH_LOGIN in h.audit_repo.actions()

    async def test_login_records_last_seen_and_clears_the_throttle(self) -> None:
        user = make_user()
        user.failed_login_attempts = 3
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        assert user.failed_login_attempts == 0
        assert user.last_login_at is not None

    async def test_only_the_hash_of_the_refresh_token_is_stored(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        _, tokens = await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD), CONTEXT
        )
        stored = h.refresh.tokens[0]
        assert stored.token_hash == hash_opaque_token(tokens.refresh_token)
        assert tokens.refresh_token not in stored.token_hash

    async def test_unknown_account_and_wrong_password_are_indistinguishable(self) -> None:
        h = Harness(users=[make_user()])
        with pytest.raises(AuthenticationError) as unknown:
            await h.service.login(
                LoginRequest(email="nobody@salience.example.com", password=PASSWORD), CONTEXT
            )
        with pytest.raises(AuthenticationError) as wrong:
            await h.service.login(
                LoginRequest(email="rita@salience.example.com", password="not-the-password"),
                CONTEXT,
            )
        assert unknown.value.detail == wrong.value.detail
        assert unknown.value.code == wrong.value.code

    async def test_lockout_after_the_configured_number_of_failures(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        for _ in range(h.settings.LOGIN_MAX_FAILED_ATTEMPTS):
            with pytest.raises(AuthenticationError):
                await h.service.login(
                    LoginRequest(email=user.email, password="wrong-password-here"), CONTEXT
                )

        assert user.is_locked
        with pytest.raises(AuthenticationError) as caught:
            await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        assert caught.value.code == "ACCOUNT_LOCKED"

    async def test_a_sign_in_while_locked_is_committed_to_the_audit_log(self) -> None:
        """Before, the entry was added and then rolled back with the refused request."""
        user = make_user()
        h = Harness(users=[user])
        for _ in range(h.settings.LOGIN_MAX_FAILED_ATTEMPTS):
            with pytest.raises(AuthenticationError):
                await h.service.login(
                    LoginRequest(email=user.email, password="wrong-password-here"), CONTEXT
                )
        commits = h.uow.commits

        with pytest.raises(AuthenticationError):
            await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)

        assert h.audit_repo.actions()[-1] == "auth.login_locked"
        assert h.uow.commits == commits + 1

    async def test_failed_attempts_are_committed_so_the_counter_survives(self) -> None:
        """A lockout counter that rolls back with the failed request never fires."""
        user = make_user()
        h = Harness(users=[user])
        with pytest.raises(AuthenticationError):
            await h.service.login(
                LoginRequest(email=user.email, password="wrong-password-here"), CONTEXT
            )
        assert h.uow.commits == 1

    async def test_deactivated_account_is_refused_after_the_password_check(self) -> None:
        """Checked after the password, so a disabled account is not detectable."""
        user = make_user(active=False)
        h = Harness(users=[user])
        with pytest.raises(AuthorizationError) as caught:
            await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        assert caught.value.code == "ACCOUNT_DISABLED"
        assert h.audit_repo.actions() == ["auth.login_failed"]
        assert h.uow.commits == 1

    async def test_remember_me_extends_only_the_refresh_lifetime(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD, remember_me=True), CONTEXT
        )
        lifetime = h.refresh.tokens[0].expires_at - datetime.now(UTC)
        assert lifetime > timedelta(days=h.settings.REFRESH_TOKEN_EXPIRE_DAYS)


class TestRefreshRotation:
    async def _login(self, h: Harness, user: User) -> str:
        _, tokens = await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD), CONTEXT
        )
        return tokens.refresh_token

    async def test_rotation_issues_a_new_token_and_revokes_the_old(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        first = await self._login(h, user)

        rotated = await h.service.refresh(first, CONTEXT)
        assert rotated.refresh_token != first
        assert h.refresh.tokens[0].revoked_reason == REASON_ROTATED

    async def test_the_successor_stays_in_the_same_family(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.refresh(await self._login(h, user), CONTEXT)
        assert h.refresh.tokens[0].family_id == h.refresh.tokens[1].family_id

    async def test_the_successor_inherits_the_absolute_deadline(self) -> None:
        """Sliding expiry would let a stolen family live forever."""
        user = make_user()
        h = Harness(users=[user])
        await h.service.refresh(await self._login(h, user), CONTEXT)
        assert h.refresh.tokens[1].expires_at == h.refresh.tokens[0].expires_at

    async def test_replaying_a_rotated_token_revokes_the_whole_family(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        first = await self._login(h, user)
        second = (await h.service.refresh(first, CONTEXT)).refresh_token

        with pytest.raises(AuthenticationError) as caught:
            await h.service.refresh(first, CONTEXT)
        assert caught.value.code == "TOKEN_REUSE_DETECTED"

        # The newest token — the one the legitimate client holds — dies too.
        with pytest.raises(AuthenticationError):
            await h.service.refresh(second, CONTEXT)
        assert all(t.revoked_at is not None for t in h.refresh.tokens)
        assert REASON_REUSE in {t.revoked_reason for t in h.refresh.tokens}
        assert AuditAction.AUTH_TOKEN_REUSE_DETECTED in h.audit_repo.actions()

    async def test_reuse_detection_does_not_touch_other_sessions(self) -> None:
        """A compromise on one device must not sign the user out everywhere."""
        user = make_user()
        h = Harness(users=[user])
        laptop = await self._login(h, user)
        phone = await self._login(h, user)

        await h.service.refresh(laptop, CONTEXT)
        with pytest.raises(AuthenticationError):
            await h.service.refresh(laptop, CONTEXT)

        assert (await h.service.refresh(phone, CONTEXT)).refresh_token

    async def test_an_unknown_token_is_rejected(self) -> None:
        h = Harness(users=[make_user()])
        with pytest.raises(AuthenticationError) as caught:
            await h.service.refresh("never-issued", CONTEXT)
        assert caught.value.code == "INVALID_REFRESH_TOKEN"

    async def test_an_expired_token_is_rejected(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        token = await self._login(h, user)
        h.refresh.tokens[0].expires_at = datetime.now(UTC) - timedelta(seconds=1)

        with pytest.raises(AuthenticationError) as caught:
            await h.service.refresh(token, CONTEXT)
        assert caught.value.code == "REFRESH_TOKEN_EXPIRED"

    async def test_deactivating_an_account_kills_its_sessions_on_next_refresh(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        token = await self._login(h, user)
        user.is_active = False

        with pytest.raises(AuthorizationError):
            await h.service.refresh(token, CONTEXT)
        assert all(t.revoked_at is not None for t in h.refresh.tokens)


class TestPasswordReset:
    async def test_request_issues_a_single_use_link(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.request_password_reset(user.email, CONTEXT)

        assert len(h.reset.tokens) == 1
        assert h.mailer.last_link() is not None

    async def test_request_for_an_unknown_address_is_silent(self) -> None:
        h = Harness(users=[make_user()])
        await h.service.request_password_reset("nobody@salience.example.com", CONTEXT)
        assert h.reset.tokens == []
        assert h.mailer.sent == []

    async def test_a_new_request_invalidates_the_previous_link(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.request_password_reset(user.email, CONTEXT)
        await h.service.request_password_reset(user.email, CONTEXT)
        assert h.reset.tokens[0].used_at is not None
        assert h.reset.tokens[1].used_at is None

    async def test_delivery_failure_does_not_surface_to_the_caller(self) -> None:
        """Otherwise the endpoint's timing distinguishes a real address."""
        user = make_user()
        h = Harness(users=[user])
        h.mailer.fail = True
        await h.service.request_password_reset(user.email, CONTEXT)
        assert len(h.reset.tokens) == 1

    async def _issue(self, h: Harness, user: User) -> str:
        await h.service.request_password_reset(user.email, CONTEXT)
        link = h.mailer.last_link()
        assert link is not None
        return link.split("token=", 1)[1]

    async def test_reset_changes_the_password(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        token = await self._issue(h, user)

        await h.service.reset_password(
            token=token, new_password="a-brand-new-passphrase", context=CONTEXT
        )
        assert verify_password("a-brand-new-passphrase", user.password_hash)
        assert not verify_password(PASSWORD, user.password_hash)

    async def test_reset_signs_out_every_session(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        token = await self._issue(h, user)

        await h.service.reset_password(
            token=token, new_password="a-brand-new-passphrase", context=CONTEXT
        )
        assert all(t.revoked_reason == REASON_PASSWORD_CHANGED for t in h.refresh.tokens)

    async def test_reset_clears_a_lockout(self) -> None:
        user = make_user()
        user.locked_until = datetime.now(UTC) + timedelta(minutes=30)
        h = Harness(users=[user])
        token = await self._issue(h, user)

        await h.service.reset_password(
            token=token, new_password="a-brand-new-passphrase", context=CONTEXT
        )
        assert not user.is_locked

    async def test_a_token_cannot_be_redeemed_twice(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        token = await self._issue(h, user)
        await h.service.reset_password(
            token=token, new_password="a-brand-new-passphrase", context=CONTEXT
        )
        with pytest.raises(ValidationFailedError):
            await h.service.reset_password(
                token=token, new_password="yet-another-passphrase", context=CONTEXT
            )

    async def test_an_expired_token_is_refused(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        token = await self._issue(h, user)
        h.reset.tokens[0].expires_at = datetime.now(UTC) - timedelta(seconds=1)

        with pytest.raises(ValidationFailedError):
            await h.service.reset_password(
                token=token, new_password="a-brand-new-passphrase", context=CONTEXT
            )

    async def test_an_unknown_token_is_refused(self) -> None:
        h = Harness(users=[make_user()])
        with pytest.raises(ValidationFailedError):
            await h.service.reset_password(
                token="never-issued", new_password="a-brand-new-passphrase", context=CONTEXT
            )


class TestChangePassword:
    async def test_requires_the_current_password(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        with pytest.raises(AuthenticationError):
            await h.service.change_password(
                user=user,
                data=ChangePasswordRequest(
                    current_password="not-the-password", new_password="a-brand-new-passphrase"
                ),
                context=CONTEXT,
            )
        assert verify_password(PASSWORD, user.password_hash)

    async def test_success_changes_the_password_and_ends_all_sessions(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)

        await h.service.change_password(
            user=user,
            data=ChangePasswordRequest(
                current_password=PASSWORD, new_password="a-brand-new-passphrase"
            ),
            context=CONTEXT,
        )
        assert verify_password("a-brand-new-passphrase", user.password_hash)
        assert all(t.revoked_at is not None for t in h.refresh.tokens)
        assert len(h.mailer.sent) == 1


class TestSessions:
    async def test_listing_marks_the_caller_own_session(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)

        current_family = h.refresh.tokens[1].family_id
        sessions = await h.service.list_sessions(user_id=user.id, current_family_id=current_family)
        assert len(sessions) == 2
        assert [s.is_current for s in sessions].count(True) == 1

    async def test_revoking_a_session_kills_its_whole_family(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        _, tokens = await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD), CONTEXT
        )
        await h.service.refresh(tokens.refresh_token, CONTEXT)
        newest = h.refresh.tokens[-1]

        await h.service.revoke_session(user_id=user.id, session_id=newest.id, context=CONTEXT)
        assert await h.service.list_sessions(user_id=user.id) == []

    async def test_a_session_belonging_to_someone_else_is_not_found(self) -> None:
        owner, intruder = make_user(), make_user(email="other@salience.example.com")
        h = Harness(users=[owner, intruder])
        await h.service.login(LoginRequest(email=owner.email, password=PASSWORD), CONTEXT)
        target = h.refresh.tokens[0]

        with pytest.raises(NotFoundError):
            await h.service.revoke_session(
                user_id=intruder.id, session_id=target.id, context=CONTEXT
            )
        assert target.revoked_at is None


class TestLogout:
    async def test_revokes_only_the_presented_session(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        _, laptop = await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD), CONTEXT
        )
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)

        await h.service.logout(
            presented_token=laptop.refresh_token,
            all_sessions=False,
            user_id=user.id,
            context=CONTEXT,
        )
        assert len(await h.service.list_sessions(user_id=user.id)) == 1

    async def test_all_sessions_revokes_everything(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)

        await h.service.logout(
            presented_token=None, all_sessions=True, user_id=user.id, context=CONTEXT
        )
        assert await h.service.list_sessions(user_id=user.id) == []

    async def test_is_idempotent(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        _, tokens = await h.service.login(
            LoginRequest(email=user.email, password=PASSWORD), CONTEXT
        )
        for _ in range(3):
            await h.service.logout(
                presented_token=tokens.refresh_token,
                all_sessions=False,
                user_id=user.id,
                context=CONTEXT,
            )


class TestAuditTrail:
    async def test_no_secret_reaches_the_audit_table(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        await h.service.request_password_reset(user.email, CONTEXT)

        for entry in h.audit_repo.entries:
            serialised = str(entry.changes)
            assert PASSWORD not in serialised
            assert "password_hash" not in entry.changes
            assert "token" not in entry.changes

    async def test_context_is_recorded(self) -> None:
        user = make_user()
        h = Harness(users=[user])
        await h.service.login(LoginRequest(email=user.email, password=PASSWORD), CONTEXT)
        entry = h.audit_repo.entries[-1]
        assert entry.ip_address == "203.0.113.7"
        assert entry.user_agent == "pytest/1.0"
