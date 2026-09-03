"""The conversation hierarchy end to end over HTTP, against a real PostgreSQL.

The unit suite proves the rules in isolation against fakes. These prove the
parts only a real database can, and they are the ones that would otherwise be
discovered in M5:

* that the partial unique index really does free a subject's code on deletion,
  and really does still reject a live duplicate;
* that the ``(session_id, sequence_no)`` constraint holds against concurrent
  appends, rather than merely being described in a docstring;
* that ``FOR UPDATE`` on the session row is legal SQL against a table whose
  relationship is eagerly joined — the failure mode that made ``lock()`` select
  only the primary key;
* that the whole hierarchy behaves correctly for **all three roles**, which is
  the lesson M2 §7 wrote down after testing only as an Admin.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.database import get_sessionmaker
from app.core.permissions import Role
from app.models.audit_log import AuditLog
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.person import Person
from app.models.user import User
from tests.integration import requires_database

pytestmark = [pytest.mark.integration, requires_database]

PASSWORD = "correct-horse-battery"


# --------------------------------------------------------------------- setup --
async def actor(api: AsyncClient, email: str, *, role: Role = Role.RESEARCHER) -> dict[str, str]:
    """Register an account, promote it if needed, and return its auth header.

    Promotion is done directly in the database rather than through an endpoint,
    because no endpoint grants a role — ``/auth/register`` always creates a
    Researcher, deliberately, and M9 owns role administration.
    """
    created = await api.post(
        "/auth/register",
        json={"email": email, "full_name": email.split("@", maxsplit=1)[0], "password": PASSWORD},
    )
    assert created.status_code == 201, created.text

    if role is not Role.RESEARCHER:
        async with get_sessionmaker()() as db:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one()
            user.role = role
            await db.commit()

    tokens = await api.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert tokens.status_code == 200, tokens.text
    return {"Authorization": f"Bearer {tokens.json()['access_token']}"}


async def make_person(api: AsyncClient, headers: dict[str, str], code: str) -> dict[str, Any]:
    response = await api.post("/persons", json={"code": code}, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def make_session(
    api: AsyncClient, headers: dict[str, str], person_id: str, title: str = "Intake call"
) -> dict[str, Any]:
    response = await api.post(
        "/sessions", json={"person_id": person_id, "title": title}, headers=headers
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


# --------------------------------------------------------------------- tests --
class TestTheHappyPath:
    async def test_person_to_session_to_transcript(self, api: AsyncClient) -> None:
        headers = await actor(api, "happy@salience.example.com")

        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])

        for text in ("I have not slept properly in three weeks.", "That sounds exhausting."):
            appended = await api.post(
                f"/sessions/{session['id']}/messages",
                json={"content": text},
                headers=headers,
            )
            assert appended.status_code == 201, appended.text

        transcript = await api.get(f"/sessions/{session['id']}/messages", headers=headers)
        assert transcript.status_code == 200
        body = transcript.json()
        assert [m["sequence_no"] for m in body["items"]] == [1, 2]
        assert body["meta"]["has_more"] is False

        # The denormalised counter is maintained by the write path, so reading it
        # back through a different endpoint is what proves it actually landed.
        reread = await api.get(f"/sessions/{session['id']}", headers=headers)
        assert reread.json()["message_count"] == 2

        listed = await api.get("/persons", headers=headers)
        row = listed.json()["items"][0]
        assert row["session_count"] == 1
        assert row["message_count"] == 2

    async def test_a_person_carries_its_subresource_link(self, api: AsyncClient) -> None:
        headers = await actor(api, "nested@salience.example.com")
        person = await make_person(api, headers, "Person A")
        await make_session(api, headers, person["id"], "First")
        await make_session(api, headers, person["id"], "Second")

        response = await api.get(f"/persons/{person['id']}/sessions", headers=headers)

        assert response.status_code == 200
        assert response.json()["meta"]["total_items"] == 2


class TestTheDatabaseEnforcesWhatTheServiceClaims:
    async def test_a_live_duplicate_code_is_rejected(self, api: AsyncClient) -> None:
        headers = await actor(api, "codes@salience.example.com")
        await make_person(api, headers, "Person A")

        duplicate = await api.post("/persons", json={"code": "Person A"}, headers=headers)

        assert duplicate.status_code == 409
        assert duplicate.json()["code"] == "PERSON_CODE_TAKEN"

    async def test_the_partial_index_frees_a_deleted_code(self, api: AsyncClient) -> None:
        """The index is partial precisely so this works. A plain unique index
        would consume the pseudonym permanently on the first deletion."""
        headers = await actor(api, "reuse@salience.example.com")
        first = await make_person(api, headers, "Person A")

        deleted = await api.delete(f"/persons/{first['id']}", headers=headers)
        assert deleted.status_code == 204

        recreated = await api.post("/persons", json={"code": "Person A"}, headers=headers)
        assert recreated.status_code == 201
        assert recreated.json()["id"] != first["id"]

    async def test_a_deleted_message_does_not_free_its_sequence_number(
        self, api: AsyncClient
    ) -> None:
        """The message constraint is deliberately *not* partial — the opposite
        choice from the person code, and for the opposite reason."""
        headers = await actor(api, "sequences@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])

        first = await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "One"}, headers=headers
        )
        await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "Two"}, headers=headers
        )
        await api.delete(f"/messages/{first.json()['id']}", headers=headers)

        third = await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "Three"}, headers=headers
        )

        assert third.json()["sequence_no"] == 3
        reread = await api.get(f"/sessions/{session['id']}", headers=headers)
        assert reread.json()["message_count"] == 2

    async def test_concurrent_appends_do_not_collide(self, api: AsyncClient) -> None:
        """The row lock, tested as a race rather than described as one.

        Without ``SELECT ... FOR UPDATE`` on the parent session, several of these
        read the same maximum and one of them violates the unique constraint.
        With it they serialise, and the transcript is numbered 1..8 exactly once.
        """
        headers = await actor(api, "race@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])

        responses = await asyncio.gather(
            *(
                api.post(
                    f"/sessions/{session['id']}/messages",
                    json={"content": f"Turn {i}"},
                    headers=headers,
                )
                for i in range(8)
            )
        )

        assert [r.status_code for r in responses] == [201] * 8
        assert sorted(r.json()["sequence_no"] for r in responses) == list(range(1, 9))

        reread = await api.get(f"/sessions/{session['id']}", headers=headers)
        assert reread.json()["message_count"] == 8

    async def test_a_retried_append_creates_one_row(self, api: AsyncClient) -> None:
        headers = await actor(api, "idempotent@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])
        body = {"content": "Sent once, delivered twice."}
        key = {"Idempotency-Key": "import-row-1", **headers}

        first = await api.post(f"/sessions/{session['id']}/messages", json=body, headers=key)
        second = await api.post(f"/sessions/{session['id']}/messages", json=body, headers=key)

        assert first.status_code == 201
        assert second.status_code == 200, "a replay is not a creation"
        assert second.json()["id"] == first.json()["id"]

        reread = await api.get(f"/sessions/{session['id']}", headers=headers)
        assert reread.json()["message_count"] == 1

    async def test_an_import_is_written_in_one_transaction(self, api: AsyncClient) -> None:
        headers = await actor(api, "import@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])

        response = await api.post(
            f"/sessions/{session['id']}/messages:bulk",
            json={
                "messages": [
                    {"content": f"Turn {i}", "speaker": "SUBJECT" if i % 2 else "COUNSELOR"}
                    for i in range(40)
                ]
            },
            headers=headers,
        )

        assert response.status_code == 201, response.text
        assert response.json() == {
            "created": 40,
            "first_sequence_no": 1,
            "last_sequence_no": 40,
            "message_count": 40,
        }

    async def test_the_transcript_cursor_walks_a_long_conversation(self, api: AsyncClient) -> None:
        headers = await actor(api, "cursor@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])
        await api.post(
            f"/sessions/{session['id']}/messages:bulk",
            json={"messages": [{"content": f"Turn {i}"} for i in range(55)]},
            headers=headers,
        )

        seen: list[int] = []
        url: str | None = f"/sessions/{session['id']}/messages?limit=20"
        while url is not None:
            page = await api.get(url, headers=headers)
            assert page.status_code == 200
            body = page.json()
            seen.extend(m["sequence_no"] for m in body["items"])
            cursor = body["meta"]["next_cursor"]
            url = f"/sessions/{session['id']}/messages?limit=20&cursor={cursor}" if cursor else None

        assert seen == list(range(1, 56))

    async def test_the_interval_check_constraint_is_real(self, api: AsyncClient) -> None:
        headers = await actor(api, "interval@salience.example.com")
        person = await make_person(api, headers, "Person A")

        response = await api.post(
            "/sessions",
            json={
                "person_id": person["id"],
                "title": "Impossible",
                "started_at": "2026-03-04T12:00:00Z",
                "ended_at": "2026-03-04T11:00:00Z",
            },
            headers=headers,
        )

        assert response.status_code == 422


class TestEveryRole:
    """M2 §7's lesson applied: a role-aware surface exercised as more than one role."""

    async def test_a_researcher_cannot_reach_another_researchers_subject(
        self, api: AsyncClient
    ) -> None:
        owner = await actor(api, "owner@salience.example.com")
        intruder = await actor(api, "intruder@salience.example.com")
        person = await make_person(api, owner, "Person A")
        session = await make_session(api, owner, person["id"])

        for path in (f"/persons/{person['id']}", f"/sessions/{session['id']}"):
            response = await api.get(path, headers=intruder)
            assert response.status_code == 404, f"{path} leaked"

        listed = await api.get("/persons", headers=intruder)
        assert listed.json()["meta"]["total_items"] == 0

    async def test_a_reviewer_reads_everything_and_writes_nothing(self, api: AsyncClient) -> None:
        """ADR-025, asserted in both directions."""
        owner = await actor(api, "reviewed@salience.example.com")
        reviewer = await actor(api, "reviewer@salience.example.com", role=Role.REVIEWER)
        person = await make_person(api, owner, "Person A")
        session = await make_session(api, owner, person["id"])
        await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "One"}, headers=owner
        )

        assert (await api.get(f"/persons/{person['id']}", headers=reviewer)).status_code == 200
        assert (await api.get(f"/sessions/{session['id']}", headers=reviewer)).status_code == 200
        transcript = await api.get(f"/sessions/{session['id']}/messages", headers=reviewer)
        assert transcript.status_code == 200
        assert len(transcript.json()["items"]) == 1

        refusals = [
            await api.post("/persons", json={"code": "Person B"}, headers=reviewer),
            await api.post(
                "/sessions",
                json={"person_id": person["id"], "title": "Nope"},
                headers=reviewer,
            ),
            await api.post(
                f"/sessions/{session['id']}/messages",
                json={"content": "Nope"},
                headers=reviewer,
            ),
            await api.delete(f"/persons/{person['id']}", headers=reviewer),
        ]
        assert [r.status_code for r in refusals] == [403, 403, 403, 403]

    async def test_an_admin_may_work_inside_another_researchers_data(
        self, api: AsyncClient
    ) -> None:
        owner = await actor(api, "researcher@salience.example.com")
        admin = await actor(api, "admin@salience.example.com", role=Role.ADMIN)
        person = await make_person(api, owner, "Person A")

        session = await make_session(api, admin, person["id"], "Administrative review")
        assert session["person_id"] == person["id"]

        renamed = await api.patch(
            f"/persons/{person['id']}", json={"code": "Person A (reviewed)"}, headers=admin
        )
        assert renamed.status_code == 200
        # The subject keeps its owner; only the actor differs.
        assert renamed.json()["owner_id"] == person["owner_id"]

    async def test_deleting_a_subject_hides_everything_beneath_it(self, api: AsyncClient) -> None:
        headers = await actor(api, "cascade@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])
        message = await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "One"}, headers=headers
        )

        await api.delete(f"/persons/{person['id']}", headers=headers)

        for path in (
            f"/persons/{person['id']}",
            f"/sessions/{session['id']}",
            f"/sessions/{session['id']}/messages",
            f"/messages/{message.json()['id']}",
        ):
            assert (await api.get(path, headers=headers)).status_code == 404, f"{path} leaked"

    async def test_a_closed_conversation_refuses_writes_until_it_is_reopened(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "closed@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])

        closed = await api.patch(
            f"/sessions/{session['id']}", json={"status": "CLOSED"}, headers=headers
        )
        assert closed.status_code == 200
        assert closed.json()["ended_at"] is not None

        refused = await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "Late"}, headers=headers
        )
        assert refused.status_code == 409
        assert refused.json()["code"] == "SESSION_CLOSED"

        await api.patch(f"/sessions/{session['id']}", json={"status": "ACTIVE"}, headers=headers)
        accepted = await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "Late"}, headers=headers
        )
        assert accepted.status_code == 201


class TestTheAuditTrail:
    async def test_every_mutation_is_recorded_and_none_carries_message_text(
        self, api: AsyncClient, db_session: Any
    ) -> None:
        headers = await actor(api, "audited@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])
        secret = "I have not slept properly in three weeks."
        await api.post(
            f"/sessions/{session['id']}/messages", json={"content": secret}, headers=headers
        )

        rows = (await db_session.execute(select(AuditLog))).scalars().all()
        actions = {row.action for row in rows}

        assert {"person.create", "session.create", "message.create"} <= actions
        for row in rows:
            assert secret not in str(row.changes)

    async def test_the_hierarchy_is_persisted_where_it_claims_to_be(
        self, api: AsyncClient, db_session: Any
    ) -> None:
        headers = await actor(api, "persisted@salience.example.com")
        person = await make_person(api, headers, "Person A")
        session = await make_session(api, headers, person["id"])
        await api.post(
            f"/sessions/{session['id']}/messages:bulk",
            json={"messages": [{"content": f"Turn {i}"} for i in range(5)]},
            headers=headers,
        )

        for model, expected in ((Person, 1), (ConversationSession, 1), (Message, 5)):
            count = (await db_session.execute(select(func.count()).select_from(model))).scalar_one()
            assert count == expected, model.__name__
