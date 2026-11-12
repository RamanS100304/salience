"""How many statements each M5a- and M6-touched endpoint makes — pinned (ADR-042).

On Neon every statement costs two round trips, about 0.4 s (M5a's measurement,
``architecture/07-m5a-analysis-backend.md`` §3). So a statement count is a
latency budget, and these tests hold it: a change that adds a query to one of
these paths fails here, where it is cheap to notice, instead of as a slower
page on Raman's machine.

Statements are counted with SQLAlchemy's cursor events on the application's own
engine. BEGIN and COMMIT are not statements in that sense and are not counted.
Every test makes its request with a warm pool, as an interactive session does.

The batch time budget (ADR-043) is verified here too, by changing it.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import create_app
from tests.integration import requires_database
from tests.integration.test_analysis_flow import RISKY, conversation
from tests.integration.test_conversation_flow import actor

pytestmark = [pytest.mark.integration, requires_database]


@contextmanager
def statements() -> Iterator[list[str]]:
    seen: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        seen.append(" ".join(statement.split())[:60])

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


class TestStatementBudgets:
    async def test_analysing_a_turn_is_seven_statements(self, api: AsyncClient) -> None:
        """Fifteen before M5a: user, settings, message, session, models, live
        check, insert, two read-backs — then lock, tokens, update, two read-backs,
        audit. Now: user with settings, turn with conversation, models, insert,
        tokens under lock, update, audit."""
        headers = await actor(api, "budget-analyse@salience.example.com")
        _, turns = await conversation(api, headers, [("SUBJECT", RISKY), ("SUBJECT", RISKY + " ")])
        await api.post(f"/messages/{turns[0]['id']}:analyze", headers=headers)

        with statements() as seen:
            response = await api.post(f"/messages/{turns[1]['id']}:analyze", headers=headers)

        assert response.status_code == 201
        assert len(seen) == 7, seen

    async def test_the_transcript_is_six_statements_with_its_annotations(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "budget-transcript@salience.example.com")
        session, turns = await conversation(api, headers, [("SUBJECT", RISKY)])
        await api.post(f"/messages/{turns[0]['id']}:analyze", headers=headers)

        with statements() as seen:
            response = await api.get(f"/sessions/{session['id']}/messages", headers=headers)

        assert response.status_code == 200
        # user + settings, session + subject, the slice, predictions, their
        # tokens, and the annotations (tags and note counts together).
        assert len(seen) == 6, seen

    async def test_adding_a_note_is_four_statements(self, api: AsyncClient) -> None:
        headers = await actor(api, "budget-note@salience.example.com")
        _, turns = await conversation(api, headers, [("SUBJECT", RISKY)])

        with statements() as seen:
            response = await api.post(
                f"/messages/{turns[0]['id']}/notes", json={"body": "A note."}, headers=headers
            )

        assert response.status_code == 201
        assert len(seen) == 4, seen

    async def test_setting_tags_is_five_statements(self, api: AsyncClient) -> None:
        headers = await actor(api, "budget-tags@salience.example.com")
        _, turns = await conversation(api, headers, [("SUBJECT", RISKY)])
        tag = (await api.post("/tags", json={"name": "Escalation"}, headers=headers)).json()

        with statements() as seen:
            response = await api.put(
                f"/messages/{turns[0]['id']}/tags", json={"tag_ids": [tag["id"]]}, headers=headers
            )

        assert response.status_code == 200
        # user + settings, the turn locked with its conversation, the
        # replacement, the resulting tags, the audit entry.
        assert len(seen) == 5, seen

    @pytest.mark.parametrize("read", ["overview", "person", "session"])
    async def test_every_analytics_read_is_two_statements(
        self, api: AsyncClient, read: str
    ) -> None:
        """user + settings, then the read itself: one statement (ADR-054)."""
        headers = await actor(api, f"budget-analytics-{read}@salience.example.com")
        session, turns = await conversation(
            api, headers, [("SUBJECT", RISKY), ("COUNSELOR", "Go on."), ("SUBJECT", RISKY)]
        )
        for turn in (turns[0], turns[2]):
            await api.post(f"/messages/{turn['id']}:analyze", headers=headers)
        path = {
            "overview": "/analytics/overview",
            "person": f"/analytics/persons/{session['person_id']}",
            "session": f"/analytics/sessions/{session['id']}",
        }[read]

        with statements() as seen:
            response = await api.get(path, params={"tz": "Asia/Calcutta"}, headers=headers)

        assert response.status_code == 200, response.text
        assert len(seen) == 2, seen

    @pytest.mark.parametrize(
        ("read", "budget"),
        [
            ("quick", 2),
            ("messages", 2),
            ("messages-faceted", 2),
            ("messages-past-the-end", 2),
            ("facets", 2),
        ],
    )
    async def test_every_search_read_is_two_statements(
        self, api: AsyncClient, read: str, budget: int
    ) -> None:
        """user + settings, then the search itself: one statement (ADR-076). The
        total and the page share it, so a page past the end costs nothing more."""
        headers = await actor(api, f"budget-search-{read}@salience.example.com")
        _, turns = await conversation(api, headers, [("SUBJECT", RISKY), ("SUBJECT", RISKY)])
        await api.post(f"/messages/{turns[0]['id']}:analyze", headers=headers)
        path, params = {
            "quick": ("/search", {"q": "hopeless"}),
            "messages": ("/search/messages", {"q": "hopeless"}),
            "messages-faceted": (
                "/search/messages",
                {
                    "q": "hopeless",
                    "risk": ["High", "Medium"],
                    "uncertain": "true",
                    "review": "awaiting",
                    "tag": ["x"],
                    "author": [str(uuid.uuid4())],
                    "from": "2026-01-01",
                    "tz": "Asia/Calcutta",
                },
            ),
            "messages-past-the-end": ("/search/messages", {"q": "hopeless", "page": 9}),
            "facets": ("/search/facets", {}),
        }[read]

        with statements() as seen:
            response = await api.get(path, params=params, headers=headers)

        assert response.status_code == 200, response.text
        assert len(seen) == budget, seen

    @pytest.mark.parametrize(("read", "budget"), [("persons", 2), ("sessions", 2), ("person", 3)])
    async def test_the_m3_lists_count_and_page_in_one_statement(
        self, api: AsyncClient, read: str, budget: int
    ) -> None:
        """M3's lists counted, then paged: 3 statements, 4 for a person's
        conversations. M8 folds the count into the page (``windowed.py``); a
        person's list still looks the person up first."""
        headers = await actor(api, f"budget-list-{read}@salience.example.com")
        session, _ = await conversation(api, headers, [("SUBJECT", RISKY)])
        path = {
            "persons": "/persons",
            "sessions": "/sessions",
            "person": f"/persons/{session['person_id']}/sessions",
        }[read]

        with statements() as seen:
            response = await api.get(path, params={"search": "e"}, headers=headers)

        assert response.status_code == 200, response.text
        assert response.json()["meta"]["total_items"] == 1
        assert len(seen) == budget, seen

    async def test_a_warm_request_is_not_preceded_by_a_liveness_probe(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "budget-ping@salience.example.com")
        engine = get_engine().sync_engine
        probes: list[object] = []
        original = engine.dialect.do_ping

        def counting(connection: Any) -> bool:
            probes.append(connection)
            return original(connection)

        engine.dialect.do_ping = counting  # type: ignore[method-assign]
        try:
            for _ in range(3):
                assert (await api.get("/auth/me", headers=headers)).status_code == 200
        finally:
            engine.dialect.do_ping = original  # type: ignore[method-assign]

        assert probes == []


class TestTheBatchBudget:
    """``ANALYSIS_BATCH_BUDGET_MS`` verified by changing it (START-HERE §6)."""

    async def _batch(self, budget_ms: int) -> dict[str, Any]:
        settings = get_settings().model_copy(
            update={"ANALYSIS_BATCH_BUDGET_MS": budget_ms, "AI_MOCK_LATENCY_MS": 300}
        )
        app = create_app(settings)
        app.dependency_overrides[get_settings] = lambda: settings
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver/api/v1") as api:
            headers = await actor(api, f"budget-{budget_ms}@salience.example.com")
            session, _ = await conversation(
                api, headers, [("SUBJECT", f"{RISKY} {n}") for n in range(4)]
            )
            response = await api.post(
                f"/sessions/{session['id']}:analyze", params={"limit": 4}, headers=headers
            )
        assert response.status_code == 200, response.text
        return dict(response.json())

    async def test_a_tight_budget_stops_after_the_first_turn(self) -> None:
        body = await self._batch(500)
        assert body["attempted"] == 1
        assert body["progress"]["awaiting"] == 3

    async def test_a_generous_budget_lets_the_count_decide(self) -> None:
        body = await self._batch(60_000)
        assert body["attempted"] == 4
        assert body["progress"]["awaiting"] == 0


async def test_the_database_does_not_jit_compile_statements() -> None:
    """ADR-061: migration 0007 turns JIT off for the application's database.

    The analytics statement's *estimated* cost passes ``jit_above_cost`` long
    before its real cost matters, and compiling it cost more than running it
    (280 ms against 104 ms on 99,000 turns). Asserted on a new connection,
    because the setting applies to sessions started after the migration.
    """
    from sqlalchemy import text  # noqa: PLC0415 - one test's import

    engine = get_engine()
    async with engine.connect() as connection:
        await connection.invalidate()
    async with engine.connect() as connection:
        assert (await connection.execute(text("SHOW jit"))).scalar_one() == "off"


class TestReportBudgets:
    """M7: what asking for, making, following, downloading and deleting a report costs.

    Asking is measured with the runner held idle, so the claim that starts
    generation is counted where it belongs: in making the report.
    """

    async def test_each_report_path(self) -> None:
        from app.api.deps import get_report_runner, runner_for  # noqa: PLC0415
        from tests.integration.test_report_flow import (  # noqa: PLC0415 - one test's harness
            _Idle,
            analysed_conversation,
            ask,
            for_session,
            harness_with,
        )

        async with harness_with() as h:
            headers = await actor(h.api, "budget-reports@salience.example.com")
            session, _ = await analysed_conversation(h, headers)
            h.app.dependency_overrides[get_report_runner] = _Idle
            await ask(h, headers, for_session(session))  # a warm pool, as in the others

            with statements() as asking:
                response = await ask(h, headers, for_session(session))
            report_id = response.json()["id"]
            with statements() as making:
                runner_for(h.app).submit(uuid.UUID(report_id))
                await runner_for(h.app).drain()
            with statements() as following:
                await h.api.get(f"/reports/{report_id}", headers=headers)
            with statements() as listing:
                await h.api.get("/reports", headers=headers)
            with statements() as downloading:
                download = await h.api.get(f"/reports/{report_id}/download", headers=headers)

            person = await ask(h, headers, {"scope": "PERSON", "person_id": session["person_id"]})
            with statements() as making_person:
                runner_for(h.app).submit(uuid.UUID(person.json()["id"]))
                await runner_for(h.app).drain()
            with statements() as deleting:
                deleted = await h.api.delete(f"/reports/{report_id}", headers=headers)
            with statements() as clearing:
                cleared = await h.api.post("/reports:clear", headers=headers)

        assert response.status_code == 202 and download.status_code == 200
        # user + settings; the source, locking the requester; the insert; the audit entry.
        assert len(asking) == 4, asking
        # The claim; the requester; M6's conversation read; the log; READY; the audit entry.
        assert len(making) == 6, making
        assert len(following) == 2, following
        assert len(listing) == 2, listing
        # user; the report; the audit entry. The file is read from storage, not the database.
        assert len(downloading) == 3, downloading
        # A person report adds M6's person read, and one conversation read per
        # summary (here one conversation): 7, and 6 + n in general.
        assert len(making_person) == 7, making_person
        # user; DELETE … RETURNING; the audit entry (ADR-075). The file goes in storage.
        assert deleted.status_code == 204 and len(deleting) == 3, deleting
        # The same three, however many reports are cleared: one DELETE for them all.
        assert cleared.json()["deleted"] >= 1 and len(clearing) == 3, clearing
