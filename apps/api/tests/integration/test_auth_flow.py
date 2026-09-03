"""End-to-end authentication over HTTP, against a real PostgreSQL.

The unit suite proves the rules in isolation. These prove the parts only a real
database can: that the schema accepts what the models write, that CITEXT really
does make email case-insensitive, that the partial index does not hide a live
session, and that a bulk family revocation actually lands.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.models.audit_log import AuditAction, AuditLog
from app.models.auth_token import RefreshToken
from app.models.user import User
from tests.integration import requires_database

# A module-level skip, not one in conftest: a `pytestmark` in conftest does not
# apply to the tests it serves, so without this the suite fails with connection
# errors on any machine that has no database rather than skipping cleanly.
pytestmark = [pytest.mark.integration, requires_database]

PASSWORD = "correct-horse-battery"


async def register(api: AsyncClient, email: str = "flow@salience.example.com") -> dict[str, object]:
    response = await api.post(
        "/auth/register",
        json={"email": email, "full_name": "Flow Tester", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(api: AsyncClient, email: str = "flow@salience.example.com") -> dict[str, str]:
    response = await api.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()


class TestRegistrationAndLogin:
    async def test_round_trip(self, api: AsyncClient) -> None:
        user = await register(api)
        assert user["role"] == "RESEARCHER"

        tokens = await login(api)
        me = await api.get(
            "/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
        assert me.status_code == 200
        assert me.json()["email"] == "flow@salience.example.com"
        assert me.json()["settings"] is not None

    async def test_email_uniqueness_is_case_insensitive_in_the_database(
        self, api: AsyncClient
    ) -> None:
        """CITEXT, not application-level lowercasing."""
        await register(api, "Mixed.Case@salience.example.com")
        duplicate = await api.post(
            "/auth/register",
            json={
                "email": "mixed.case@salience.example.com",
                "full_name": "Imposter",
                "password": PASSWORD,
            },
        )
        assert duplicate.status_code == 409

    async def test_login_accepts_a_differently_cased_address(self, api: AsyncClient) -> None:
        await register(api, "Casing@salience.example.com")
        response = await api.post(
            "/auth/login", json={"email": "CASING@salience.example.com", "password": PASSWORD}
        )
        assert response.status_code == 200

    async def test_password_is_stored_only_as_an_argon2_digest(
        self, api: AsyncClient, db_session
    ) -> None:
        await register(api)
        stored = (await db_session.execute(select(User.password_hash))).scalar_one()
        assert stored.startswith("$argon2id$")
        assert PASSWORD not in stored


class TestSessionLifecycle:
    async def test_rotation_and_reuse_detection_persist(self, api: AsyncClient, db_session) -> None:
        await register(api)
        tokens = await login(api)

        rotated = await api.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert rotated.status_code == 200

        replay = await api.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert replay.status_code == 401
        assert replay.json()["code"] == "TOKEN_REUSE_DETECTED"

        # Every token in the family is revoked, and the revocation survived the
        # 401 rather than rolling back with it.
        live = (
            await db_session.execute(
                select(func.count())
                .select_from(RefreshToken)
                .where(RefreshToken.revoked_at.is_(None))
            )
        ).scalar_one()
        assert live == 0

        detected = (
            await db_session.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == AuditAction.AUTH_TOKEN_REUSE_DETECTED)
            )
        ).scalar_one()
        assert detected == 1

    async def test_active_sessions_are_listed_and_revocable(self, api: AsyncClient) -> None:
        await register(api)
        first = await login(api)
        await login(api)

        headers = {"Authorization": f"Bearer {first['access_token']}"}
        listed = await api.get("/auth/sessions", headers=headers)
        assert listed.status_code == 200

        sessions = listed.json()
        assert len(sessions) == 2
        assert [s["is_current"] for s in sessions].count(True) == 1

        other = next(s for s in sessions if not s["is_current"])
        revoked = await api.delete(f"/auth/sessions/{other['id']}", headers=headers)
        assert revoked.status_code == 204

        remaining = (await api.get("/auth/sessions", headers=headers)).json()
        assert len(remaining) == 1

    async def test_logout_everywhere_clears_every_session(self, api: AsyncClient) -> None:
        await register(api)
        tokens = await login(api)
        await login(api)

        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        response = await api.post("/auth/logout", json={"all_sessions": True}, headers=headers)
        assert response.status_code == 204
        assert (await api.get("/auth/sessions", headers=headers)).json() == []


class TestAuthorization:
    async def test_researcher_is_denied_user_management(self, api: AsyncClient) -> None:
        await register(api)
        tokens = await login(api)

        response = await api.get(
            "/users", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
        assert response.status_code == 403
        assert response.json()["code"] == "PERMISSION_DENIED"

    async def test_deactivating_an_account_takes_effect_immediately(
        self, api: AsyncClient, db_session
    ) -> None:
        """The user row is read per request, so a JWT cannot outlive its account."""
        await register(api)
        tokens = await login(api)
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        assert (await api.get("/auth/me", headers=headers)).status_code == 200

        user = (await db_session.execute(select(User))).scalars().one()
        user.is_active = False
        await db_session.commit()

        assert (await api.get("/auth/me", headers=headers)).status_code == 403


class TestAuditTrail:
    async def test_every_authentication_event_is_recorded(
        self, api: AsyncClient, db_session
    ) -> None:
        await register(api)
        await login(api)
        await api.post(
            "/auth/login",
            json={"email": "flow@salience.example.com", "password": "wrong-password"},
        )

        actions = (await db_session.execute(select(AuditLog.action))).scalars().all()
        assert AuditAction.AUTH_REGISTER in actions
        assert AuditAction.AUTH_LOGIN in actions
        assert AuditAction.AUTH_LOGIN_FAILED in actions

    async def test_no_credential_reaches_the_audit_table(
        self, api: AsyncClient, db_session
    ) -> None:
        await register(api)
        await login(api)

        for changes in (await db_session.execute(select(AuditLog.changes))).scalars().all():
            assert PASSWORD not in str(changes)
