"""``GET /audit-logs`` and ``/audit-logs/actors`` over HTTP and PostgreSQL (ADR-082).

Only the Admin reads the trail; every other role is refused before any query
runs, and nobody signed out reaches it. An entry names who made it and what it
was about as it reads now — a deleted person still by its code, a note by the
message it is on, never by its text — and says whether that can still be
opened. Who, which actions and which local days filter it; the automatic
sign-in renewals stay out unless asked for. Reading it records nothing, and
each read is one statement after the caller.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.database import get_sessionmaker
from app.core.permissions import Role
from app.models.audit_log import AuditAction, AuditLog
from tests.integration import requires_database
from tests.integration.test_conversation_flow import (
    PASSWORD,
    actor,
    make_person,
    make_session,
)
from tests.integration.test_round_trips import statements

pytestmark = [pytest.mark.integration, requires_database]

ADMIN = "audit-admin@salience.example.com"


async def entries(api: AsyncClient, headers: dict[str, str], **params: Any) -> dict[str, Any]:
    response = await api.get("/audit-logs", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


async def trail_length() -> int:
    async with get_sessionmaker()() as db:
        return int((await db.execute(select(func.count()).select_from(AuditLog))).scalar_one())


async def plant(action: str, *, at: datetime, actor_id: uuid.UUID | None = None) -> None:
    """An entry written as the writer would, at a chosen moment."""
    async with get_sessionmaker()() as db:
        db.add(
            AuditLog(
                actor_id=actor_id,
                action=action,
                entity_type="report",
                entity_id=uuid.uuid4(),
                changes={"reason": "withdrawn"},
                created_at=at,
            )
        )
        await db.commit()


class TestWhoMayRead:
    @pytest.mark.parametrize("path", ["/audit-logs", "/audit-logs/actors"])
    async def test_the_admin_reads_it(self, api: AsyncClient, path: str) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        assert (await api.get(path, headers=headers)).status_code == 200

    @pytest.mark.parametrize("role", [Role.RESEARCHER, Role.REVIEWER])
    @pytest.mark.parametrize("path", ["/audit-logs", "/audit-logs/actors"])
    async def test_no_other_role_does(self, api: AsyncClient, role: Role, path: str) -> None:
        headers = await actor(api, f"audit-{role.value.lower()}@salience.example.com", role=role)
        response = await api.get(path, headers=headers)
        assert response.status_code == 403
        assert response.json()["code"] == "PERMISSION_DENIED"

    @pytest.mark.parametrize("path", ["/audit-logs", "/audit-logs/actors"])
    async def test_nobody_signed_out_does(self, api: AsyncClient, path: str) -> None:
        assert (await api.get(path)).status_code == 401


class TestWhatAnEntrySays:
    async def test_newest_first_with_who_and_what_named(self, api: AsyncClient) -> None:
        researcher = await actor(api, "audit-rita@salience.example.com")
        person = await make_person(api, researcher, "Demo A")
        session = await make_session(api, researcher, person["id"], title="Night call")
        appended = await api.post(
            f"/sessions/{session['id']}/messages",
            json={"content": "I have not slept in days."},
            headers=researcher,
        )
        message = appended.json()
        note = await api.post(
            f"/messages/{message['id']}/notes",
            json={"body": "Private judgement that must never reach the trail."},
            headers=researcher,
        )
        assert note.status_code == 201, note.text
        headers = await actor(api, ADMIN, role=Role.ADMIN)

        body = await entries(api, headers)
        actions = [item["action"] for item in body["items"]]
        # Newest first: the admin's own sign-in and registration, then the
        # note, the message, the conversation, the person, then Rita's sign-in
        # and registration.
        assert actions == [
            "auth.login",
            "auth.register",
            "note.create",
            "message.create",
            "session.create",
            "person.create",
            "auth.login",
            "auth.register",
        ]
        stamps = [item["created_at"] for item in body["items"]]
        assert stamps == sorted(stamps, reverse=True)

        by_action = {item["action"]: item for item in body["items"]}
        made = by_action["note.create"]
        assert made["actor"]["full_name"] == "audit-rita"
        assert made["actor"]["role"] == "RESEARCHER"
        assert made["no_account"] is None
        # A note is about its message, never its text.
        assert made["subject"] == {
            "kind": "message",
            "id": message["id"],
            "name": None,
            "exists": True,
            "deleted": None,
            "person_id": person["id"],
            "person_code": "Demo A",
            "session_id": session["id"],
            "session_title": "Night call",
            "sequence_no": 1,
            "report_scope": None,
        }
        assert "Private judgement" not in str(body)
        assert by_action["session.create"]["subject"]["name"] == "Night call"
        assert by_action["person.create"]["subject"]["name"] == "Demo A"
        assert by_action["auth.register"]["subject"]["kind"] == "account"

    async def test_a_deleted_person_is_named_and_cannot_be_opened(self, api: AsyncClient) -> None:
        researcher = await actor(api, "audit-deleter@salience.example.com")
        person = await make_person(api, researcher, "Demo B")
        session = await make_session(api, researcher, person["id"])
        assert (await api.delete(f"/persons/{person['id']}", headers=researcher)).status_code == 204
        headers = await actor(api, ADMIN, role=Role.ADMIN)

        body = await entries(api, headers, action=["person.delete", "session.create"])
        deleted, created = body["items"]
        assert deleted["action"] == "person.delete"
        assert deleted["subject"]["name"] == "Demo B"
        assert deleted["subject"]["exists"] is False
        assert deleted["subject"]["deleted"] == "person"
        # A conversation whose person was deleted cannot be opened either, and
        # it says which was deleted.
        assert created["subject"]["id"] == session["id"]
        assert created["subject"]["exists"] is False
        assert created["subject"]["deleted"] == "person"

    async def test_a_failed_sign_in_with_no_account_and_salience_itself(
        self, api: AsyncClient
    ) -> None:
        refused = await api.post(
            "/auth/login", json={"email": "nobody@salience.example.com", "password": PASSWORD}
        )
        assert refused.status_code == 401
        await plant(AuditAction.REPORT_FILE_REMOVED, at=datetime.now(UTC))
        headers = await actor(api, ADMIN, role=Role.ADMIN)

        anonymous = await entries(api, headers, no_account="anonymous")
        assert [item["action"] for item in anonymous["items"]] == ["auth.login_failed"]
        attempt = anonymous["items"][0]
        assert (attempt["actor"], attempt["no_account"]) == (None, "anonymous")
        assert attempt["changes"]["email"] == "nobody@salience.example.com"

        system = await entries(api, headers, no_account="system")
        assert [item["action"] for item in system["items"]] == ["report.file_remove"]
        assert system["items"][0]["subject"]["exists"] is False

        actors = (await api.get("/audit-logs/actors", headers=headers)).json()
        assert (actors["anonymous"], actors["system"]) == (True, True)
        assert [account["email"] for account in actors["accounts"]] == [ADMIN]


class TestFilters:
    async def test_one_account(self, api: AsyncClient) -> None:
        researcher = await actor(api, "audit-one@salience.example.com")
        await make_person(api, researcher, "Demo C")
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        rita = next(
            account["id"]
            for account in (await api.get("/audit-logs/actors", headers=headers)).json()["accounts"]
            if account["email"] == "audit-one@salience.example.com"
        )

        body = await entries(api, headers, actor=rita)
        assert {item["actor"]["id"] for item in body["items"]} == {rita}
        assert {item["action"] for item in body["items"]} == {
            "auth.register",
            "auth.login",
            "person.create",
        }

    async def test_one_account_and_no_account_together_are_refused(self, api: AsyncClient) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        response = await api.get(
            "/audit-logs",
            params={"actor": str(uuid.uuid4()), "no_account": "system"},
            headers=headers,
        )
        assert response.status_code == 422
        assert response.json()["code"] == "AUDIT_FILTER_CONFLICT"

    async def test_an_unknown_action_is_refused(self, api: AsyncClient) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        response = await api.get(
            "/audit-logs", params={"action": "person.explode"}, headers=headers
        )
        assert response.status_code == 422

    async def test_renewals_stay_out_unless_asked_for(self, api: AsyncClient) -> None:
        await actor(api, ADMIN, role=Role.ADMIN)
        tokens = (await api.post("/auth/login", json={"email": ADMIN, "password": PASSWORD})).json()
        renewed = await api.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert renewed.status_code == 200
        headers = {"Authorization": f"Bearer {renewed.json()['access_token']}"}

        hidden = await entries(api, headers)
        assert "auth.token_refreshed" not in {item["action"] for item in hidden["items"]}
        assert hidden["filters"]["renewals"] is False

        shown = await entries(api, headers, renewals="true")
        assert "auth.token_refreshed" in {item["action"] for item in shown["items"]}
        assert shown["meta"]["total_items"] == hidden["meta"]["total_items"] + 1

        only = await entries(api, headers, action="auth.token_refreshed")
        assert [item["action"] for item in only["items"]] == ["auth.token_refreshed"]
        assert only["items"][0]["subject"]["kind"] == "sign_in"
        assert only["filters"]["renewals"] is True

    async def test_local_days_in_the_readers_zone(self, api: AsyncClient) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        # 23:00 on the 1st in India is 17:30 UTC on the 1st; 00:30 on the 2nd
        # in India is 19:00 UTC on the 1st. Both are the 1st in UTC.
        await plant(AuditAction.REPORT_FILE_REMOVED, at=datetime(2026, 11, 1, 17, 30, tzinfo=UTC))
        await plant(AuditAction.REPORT_FILE_REMOVED, at=datetime(2026, 11, 1, 19, 0, tzinfo=UTC))

        first = await entries(
            api,
            headers,
            no_account="system",
            **{"from": "2026-11-01", "to": "2026-11-01"},
            tz="Asia/Kolkata",
        )
        assert [item["created_at"] for item in first["items"]] == ["2026-11-01T17:30:00Z"]
        assert first["filters"]["timezone"] == "Asia/Kolkata"
        second = await entries(
            api, headers, no_account="system", **{"from": "2026-11-02"}, tz="Asia/Calcutta"
        )
        assert [item["created_at"] for item in second["items"]] == ["2026-11-01T19:00:00Z"]

    async def test_pages_and_the_total(self, api: AsyncClient) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        start = datetime.now(UTC) - timedelta(days=1)
        for minute in range(7):
            await plant(AuditAction.REPORT_FILE_REMOVED, at=start + timedelta(minutes=minute))
        page = await entries(api, headers, no_account="system", page=2, page_size=5)
        assert len(page["items"]) == 2
        assert page["meta"]["total_items"] == 7
        past = await entries(api, headers, no_account="system", page=9, page_size=5)
        assert (past["items"], past["meta"]["total_items"]) == ([], 7)


class TestReadingRecordsNothing:
    async def test_viewing_adds_no_entry(self, api: AsyncClient) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        before = await trail_length()
        await entries(api, headers)
        await api.get("/audit-logs/actors", headers=headers)
        assert await trail_length() == before

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"no_account": "anonymous", "action": ["auth.login_failed"], "from": "2026-01-01"},
            {"page": 9},
        ],
    )
    async def test_each_read_is_one_statement_after_the_caller(
        self, api: AsyncClient, params: dict[str, Any]
    ) -> None:
        headers = await actor(api, ADMIN, role=Role.ADMIN)
        await entries(api, headers)
        with statements() as seen:
            response = await api.get("/audit-logs", params=params, headers=headers)
        assert response.status_code == 200
        assert len(seen) == 2, seen
        with statements() as seen:
            response = await api.get("/audit-logs/actors", headers=headers)
        assert response.status_code == 200
        assert len(seen) == 2, seen
