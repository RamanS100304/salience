"""Reports, end to end, against PostgreSQL (M7, ADR-067 to ADR-072).

The PDF itself is made by a stand-in renderer here, which records the HTML it
was given and can be held, slowed or failed on demand: what is under test is the
lifecycle, the access rules and the content, not Chromium. One test at the end
runs the real browser.

Every race is made to overlap rather than hoped to (START-HERE §6): the renderer
is held at a gate while the competing action happens, or a second connection
holds the lock the code takes while the competing requests start.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.api.deps import get_report_runner, maintenance_for, runner_for, storage_for
from app.core.config import get_settings
from app.core.database import get_engine, get_sessionmaker
from app.core.enums import ReportStatus
from app.core.permissions import Role
from app.main import create_app
from app.models.audit_log import AuditAction, AuditLog
from app.models.report import Report
from app.reporting.renderer import ChromiumRenderer, RenderedPdf, RenderError
from app.reporting.runner import ReportRunner
from app.repositories.unit_of_work import SqlAlchemySnapshot
from tests.integration import requires_database
from tests.integration.test_analysis_flow import CALM, RISKY, conversation
from tests.integration.test_conversation_flow import actor
from tests.unit.test_report_renderer import requires_chromium

pytestmark = [pytest.mark.integration, requires_database]

PDF = b"%PDF-1.7\n1 0 obj << /Type /Page >> endobj\n%%EOF\n"


# --------------------------------------------------------------------- setup --
@dataclass
class StandInRenderer:
    """Records what it was asked to print; can be held, slowed or made to fail."""

    name: str = "stand-in"
    html: list[str] = field(default_factory=list)
    footers: list[str] = field(default_factory=list)
    gate: asyncio.Event | None = None
    started: asyncio.Event = field(default_factory=asyncio.Event)
    delay: float = 0.0
    fail: bool = False

    async def render(self, html: str, *, header: str, footer: str, title: str) -> RenderedPdf:
        self.html.append(html)
        self.footers.append(footer)
        self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RenderError("the stand-in was told to fail")
        return RenderedPdf(data=PDF, page_count=1)

    async def close(self) -> None:
        return None


@dataclass
class Harness:
    app: FastAPI
    api: AsyncClient
    renderer: StandInRenderer

    async def finish(self) -> None:
        await runner_for(self.app).drain()

    async def report(self, report_id: str, headers: dict[str, str]) -> dict[str, Any]:
        response = await self.api.get(f"/reports/{report_id}", headers=headers)
        assert response.status_code == 200, response.text
        return dict(response.json())


@pytest.fixture
async def harness() -> AsyncIterator[Harness]:
    async with harness_with() as made:
        yield made


class harness_with:  # noqa: N801 - used as a context manager, reads as a phrase
    def __init__(self, **overrides: object) -> None:
        self.settings = get_settings().model_copy(update=overrides)

    async def __aenter__(self) -> Harness:
        app = create_app(self.settings)
        renderer = StandInRenderer()
        app.state.pdf_renderer = renderer
        self.client = AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver/api/v1"
        )
        self.harness = Harness(app=app, api=await self.client.__aenter__(), renderer=renderer)
        return self.harness

    async def __aexit__(self, *exc: object) -> None:
        await runner_for(self.harness.app).close(grace_seconds=1)
        await self.client.__aexit__(*exc)


async def analysed_conversation(
    h: Harness, headers: dict[str, str], turns: list[tuple[str, str]] | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    session, items = await conversation(
        h.api,
        headers,
        turns
        or [("SUBJECT", RISKY), ("COUNSELOR", "Thank you for telling me."), ("SUBJECT", CALM)],
    )
    for item in items:
        if item["speaker"] == "SUBJECT":
            response = await h.api.post(f"/messages/{item['id']}:analyze", headers=headers)
            assert response.status_code == 201, response.text
    return session, items


async def ask(h: Harness, headers: dict[str, str], body: dict[str, Any], **extra: Any) -> Any:
    return await h.api.post("/reports", json=body, headers={**headers, **extra})


def for_session(session: dict[str, Any], tz: str = "Asia/Calcutta") -> dict[str, Any]:
    return {"scope": "SESSION", "session_id": session["id"], "timezone": tz}


def visible(html: str) -> str:
    """The text a reader sees: tags removed, entities decoded."""
    return unescape(re.sub(r"<[^>]+>", "", re.sub(r"<style>.*?</style>", "", html, flags=re.S)))


async def audit_actions(entity_id: str) -> list[tuple[str, dict[str, Any]]]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            select(AuditLog.action, AuditLog.changes)
            .where(AuditLog.entity_id == uuid.UUID(entity_id))
            .order_by(AuditLog.created_at)
        )
        return [(row[0], dict(row[1])) for row in rows.all()]


async def stored(report_id: str) -> Report:
    async with get_sessionmaker()() as db:
        return (
            await db.execute(select(Report).where(Report.id == uuid.UUID(report_id)))
        ).scalar_one()


# ---------------------------------------------------------- the happy path --
class TestAConversationReport:
    async def test_is_asked_for_made_and_downloaded(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-report@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)

        asked = await ask(harness, rita, for_session(session))
        assert asked.status_code == 202, asked.text
        body = asked.json()
        assert body["status"] == "PENDING" and body["downloadable"] is False
        # A legacy alias is frozen on the report under its canonical name (ADR-055).
        assert body["timezone"] == "Asia/Kolkata"

        await harness.finish()
        ready = await harness.report(body["id"], rita)
        assert ready["status"] == "READY" and ready["downloadable"] is True
        assert ready["page_count"] == 1 and ready["file_size_bytes"] == len(PDF)
        assert ready["filename"].startswith("salience-conversation-")

        download = await harness.api.get(f"/reports/{body['id']}/download", headers=rita)
        assert download.status_code == 200
        assert download.content == PDF
        assert download.headers["content-type"] == "application/pdf"
        assert download.headers["content-disposition"].startswith("attachment; filename=")
        assert download.headers["cache-control"] == "no-store, private"

    async def test_takes_its_figures_from_the_analytics_read(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-figures@salience.example.com")
        session, items = await analysed_conversation(harness, rita)
        figures = (
            await harness.api.get(f"/analytics/sessions/{session['id']}", headers=rita)
        ).json()

        await ask(harness, rita, for_session(session))
        await harness.finish()
        (html,) = harness.renderer.html
        text_of_page = visible(html)
        # The summary is M6's own sentence, word for word.
        assert figures["summary"] in text_of_page
        # Every message is in the log, the counsellor's included.
        for item in items:
            assert item["content"] in text_of_page
        assert "Asia/Kolkata (UTC+05:30)" in text_of_page
        assert "must not be used as a substitute" in harness.renderer.footers[0]

    async def test_every_step_is_audited_without_any_text(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-audit@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()
        await harness.api.get(f"/reports/{report_id}/download", headers=rita)

        actions = await audit_actions(report_id)
        assert [a for a, _ in actions] == [
            AuditAction.REPORT_REQUESTED,
            AuditAction.REPORT_GENERATED,
            AuditAction.REPORT_DOWNLOADED,
        ]
        for _, changes in actions:
            assert RISKY not in str(changes)
        assert actions[1][1]["pages"] == 1


class TestAPersonReport:
    async def test_freezes_the_range_it_was_asked_for(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-person@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        asked = await ask(
            harness,
            rita,
            {
                "scope": "PERSON",
                "person_id": session["person_id"],
                "start_date": "2026-01-01",
                "end_date": "2026-03-31",
                "timezone": "Asia/Calcutta",
            },
        )
        assert asked.status_code == 202, asked.text
        body = asked.json()
        assert (body["range_start"], body["range_end"], body["granularity"]) == (
            "2026-01-01",
            "2026-03-31",
            "week",
        )
        await harness.finish()
        assert (await harness.report(body["id"], rita))["status"] == "READY"

    async def test_shows_each_conversations_summary(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-person-summary@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        summary = (
            await harness.api.get(f"/analytics/sessions/{session['id']}", headers=rita)
        ).json()["summary"]
        await ask(harness, rita, {"scope": "PERSON", "person_id": session["person_id"]})
        await harness.finish()
        assert summary in visible(harness.renderer.html[0])

    @pytest.mark.parametrize(
        ("body", "code"),
        [
            ({"start_date": "2026-03-01", "end_date": "2026-01-01"}, "INVALID_DATE_RANGE"),
            ({"start_date": "2020-01-01", "end_date": "2026-01-01"}, "DATE_RANGE_TOO_LONG"),
            ({"timezone": "Not/AZone"}, "INVALID_TIMEZONE"),
        ],
    )
    async def test_refuses_a_range_the_analytics_would_refuse(
        self, harness: Harness, body: dict[str, Any], code: str
    ) -> None:
        rita = await actor(harness.api, f"rita-{code.lower()}@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        response = await ask(
            harness, rita, {"scope": "PERSON", "person_id": session["person_id"], **body}
        )
        assert response.status_code == 422
        assert response.json()["code"] == code

    async def test_the_scope_decides_which_fields_are_required(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-shape@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        no_person = await ask(harness, rita, {"scope": "PERSON", "session_id": session["id"]})
        no_conversation = await ask(
            harness, rita, {"scope": "SESSION", "person_id": session["person_id"]}
        )
        unknown = await ask(harness, rita, {"scope": "GLOBAL"})
        assert (no_person.status_code, no_conversation.status_code, unknown.status_code) == (
            422,
            422,
            422,
        )


# ------------------------------------------------------------------ access --
class TestWhoMaySeeWhat:
    async def test_every_role_by_its_scope(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-roles@salience.example.com")
        sam = await actor(harness.api, "sam-roles@salience.example.com")
        ravi = await actor(harness.api, "ravi-roles@salience.example.com", role=Role.REVIEWER)
        ada = await actor(harness.api, "ada-roles@salience.example.com", role=Role.ADMIN)
        session, _ = await analysed_conversation(harness, rita)

        # A second researcher cannot ask about Rita's conversation, and is told
        # what a missing one would tell him.
        refused = await ask(harness, sam, for_session(session))
        missing = await ask(harness, sam, for_session({"id": str(uuid.uuid4())}))
        assert refused.status_code == missing.status_code == 404
        assert refused.json()["code"] == missing.json()["code"] == "SESSION_NOT_FOUND"

        mine = (await ask(harness, rita, for_session(session))).json()["id"]
        reviewers = (await ask(harness, ravi, for_session(session))).json()["id"]
        await harness.finish()
        assert (await harness.report(reviewers, ravi))["status"] == "READY"

        # Sam cannot see Rita's report, or download it: the same 404 as none.
        for path in (f"/reports/{mine}", f"/reports/{mine}/download"):
            response = await harness.api.get(path, headers=sam)
            assert response.status_code == 404
            assert response.json()["code"] == "REPORT_NOT_FOUND"

        # Each sees their own history; "everyone" is the Admin's alone.
        def ids(response: Any) -> set[str]:
            return {item["id"] for item in response.json()["items"]}

        assert ids(await harness.api.get("/reports", headers=rita)) == {mine}
        assert ids(await harness.api.get("/reports", params={"everyone": True}, headers=rita)) == {
            mine
        }
        assert ids(await harness.api.get("/reports", headers=ada)) == set()
        everyone = await harness.api.get("/reports", params={"everyone": True}, headers=ada)
        assert ids(everyone) == {mine, reviewers}
        assert {i["requested_by_name"] for i in everyone.json()["items"]} == {
            "rita-roles",
            "ravi-roles",
        }
        assert (await harness.api.get(f"/reports/{mine}/download", headers=ada)).status_code == 200

    async def test_an_unauthenticated_caller_is_refused(self, harness: Harness) -> None:
        assert (await harness.api.get("/reports")).status_code == 401


# ------------------------------------------------------------- idempotency --
class TestRetries:
    async def test_a_repeated_key_returns_the_first_report(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-key@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        key = {"Idempotency-Key": "click-1"}
        first = await ask(harness, rita, for_session(session), **key)
        second = await ask(harness, rita, for_session(session), **key)
        assert (first.status_code, second.status_code) == (202, 200)
        assert first.json()["id"] == second.json()["id"]

        other, _ = await analysed_conversation(harness, rita)
        reused = await ask(harness, rita, for_session(other), **key)
        assert reused.status_code == 409
        assert reused.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
        await harness.finish()

    async def test_a_key_reused_for_another_range_is_refused(self, harness: Harness) -> None:
        """The same person over different dates is a different report, not a replay."""
        rita = await actor(harness.api, "rita-key-range@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        key = {"Idempotency-Key": "range-1"}

        def asking(start: str, end: str) -> dict[str, Any]:
            return {
                "scope": "PERSON",
                "person_id": session["person_id"],
                "start_date": start,
                "end_date": end,
                "timezone": "Asia/Kolkata",
            }

        first = await ask(harness, rita, asking("2026-01-01", "2026-03-31"), **key)
        again = await ask(harness, rita, asking("2026-01-01", "2026-03-31"), **key)
        other = await ask(harness, rita, asking("2026-04-01", "2026-06-30"), **key)
        assert (first.status_code, again.status_code, other.status_code) == (202, 200, 409)
        assert other.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
        await harness.finish()


class _Idle(ReportRunner):
    """A runner that accepts work and never does it: reports stay PENDING."""

    def __init__(self) -> None:
        super().__init__(lambda _: asyncio.sleep(0), concurrency=1)

    def submit(self, report_id: uuid.UUID) -> None:
        return None


class TestTheQueueLimit:
    async def test_a_fourth_waiting_report_is_refused(self, harness: Harness) -> None:
        harness.app.dependency_overrides[get_report_runner] = _Idle
        rita = await actor(harness.api, "rita-queue@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        statuses = [
            (
                await ask(harness, rita, for_session(session), **{"Idempotency-Key": f"k{n}"})
            ).status_code
            for n in range(4)
        ]
        assert statuses == [202, 202, 202, 429]
        refused = await ask(harness, rita, for_session(session))
        assert refused.json()["code"] == "REPORT_QUEUE_FULL"
        # A retry of an accepted request is still answered while the queue is full.
        replay = await ask(harness, rita, for_session(session), **{"Idempotency-Key": "k0"})
        assert replay.status_code == 200

    async def test_concurrent_requests_cannot_overshoot_it(self, harness: Harness) -> None:
        """Six requests at once, made to start while their lock is held elsewhere."""
        harness.app.dependency_overrides[get_report_runner] = _Idle
        rita = await actor(harness.api, "rita-race@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        user_id = (await harness.api.get("/auth/me", headers=rita)).json()["id"]

        async with get_engine().connect() as holder:
            await holder.execute(
                text("SELECT pg_advisory_lock(hashtextextended(:key, 0))"),
                {"key": f"salience.report:{user_id}"},
            )
            requests = [
                asyncio.create_task(ask(harness, rita, for_session(session))) for _ in range(6)
            ]
            await asyncio.sleep(0.5)
            assert not any(task.done() for task in requests), "the lock did not hold them"
            await holder.execute(
                text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"),
                {"key": f"salience.report:{user_id}"},
            )
            await holder.commit()
            results = sorted(response.status_code for response in await asyncio.gather(*requests))
        assert results == [202, 202, 202, 429, 429, 429]


# --------------------------------------------------------------- withdrawal --
class TestWithdrawal:
    async def test_deleting_the_conversation_withdraws_its_report_and_removes_the_file(
        self, harness: Harness
    ) -> None:
        rita = await actor(harness.api, "rita-withdraw@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()
        key = (await stored(report_id)).storage_key
        assert key is not None
        storage = storage_for(harness.app)
        assert await storage.get(key) == PDF

        assert (
            await harness.api.delete(f"/sessions/{session['id']}", headers=rita)
        ).status_code == 204

        withdrawn = await harness.report(report_id, rita)
        assert withdrawn["status"] == "WITHDRAWN" and withdrawn["withdrawn_at"]
        download = await harness.api.get(f"/reports/{report_id}/download", headers=rita)
        assert download.status_code == 409 and download.json()["code"] == "REPORT_WITHDRAWN"
        # The delete's background task removed the file and forgot its key.
        assert (await stored(report_id)).storage_key is None
        assert not (storage.root / key).exists()  # type: ignore[attr-defined]
        assert [a for a, _ in await audit_actions(report_id)][-1] == AuditAction.REPORT_FILE_REMOVED

    async def test_deleting_the_person_withdraws_every_report_about_them(
        self, harness: Harness
    ) -> None:
        rita = await actor(harness.api, "rita-withdraw-person@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        other, _ = await analysed_conversation(harness, rita)
        ids = [
            (await ask(harness, rita, for_session(session))).json()["id"],
            (
                await ask(harness, rita, {"scope": "PERSON", "person_id": session["person_id"]})
            ).json()["id"],
            (await ask(harness, rita, for_session(other))).json()["id"],
        ]
        await harness.finish()
        assert (
            await harness.api.delete(f"/persons/{session['person_id']}", headers=rita)
        ).status_code == 204
        statuses = [(await harness.report(i, rita))["status"] for i in ids]
        assert statuses == ["WITHDRAWN", "WITHDRAWN", "READY"]

    async def test_a_report_withdrawn_while_it_is_being_made_leaves_no_file(
        self, harness: Harness
    ) -> None:
        """The race, forced: the conversation is deleted while the PDF is mid-render."""
        rita = await actor(harness.api, "rita-withdraw-race@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        harness.renderer.gate = asyncio.Event()

        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await asyncio.wait_for(harness.renderer.started.wait(), timeout=10)
        assert (await stored(report_id)).status is ReportStatus.GENERATING

        await harness.api.delete(f"/sessions/{session['id']}", headers=rita)
        harness.renderer.gate.set()
        await harness.finish()

        report = await stored(report_id)
        assert report.status is ReportStatus.WITHDRAWN and report.storage_key is None
        files = list(
            (storage_for(harness.app).root / "reports").rglob(f"{uuid.UUID(report_id).hex}.pdf")
        )  # type: ignore[attr-defined]
        assert files == []
        assert AuditAction.REPORT_GENERATED not in [a for a, _ in await audit_actions(report_id)]


# ----------------------------------------------------------------- deletion --
def report_files(h: Harness, report_id: str) -> list[Any]:
    root = storage_for(h.app).root  # type: ignore[attr-defined]
    return list((root / "reports").rglob(f"{uuid.UUID(report_id).hex}.pdf"))


async def report_rows(report_id: str) -> int:
    async with get_sessionmaker()() as db:
        return int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(Report)
                    .where(Report.id == uuid.UUID(report_id))
                )
            ).scalar_one()
        )


@dataclass
class _UnerasableStorage:
    """Delegates to the real storage, except that nothing can be deleted."""

    inner: Any

    async def put(self, key: str, data: bytes, *, content_type: str) -> None:
        await self.inner.put(key, data, content_type=content_type)

    async def get(self, key: str) -> bytes:
        return bytes(await self.inner.get(key))

    async def delete(self, key: str) -> None:
        raise OSError("the stand-in storage refuses to delete")


class TestDeletion:
    """ADR-075: a report is erased, row and file; only the audit entry remains."""

    async def test_deleting_a_ready_report_erases_its_row_and_file(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-delete@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()
        assert len(report_files(harness, report_id)) == 1

        deleted = await harness.api.delete(f"/reports/{report_id}", headers=rita)
        assert deleted.status_code == 204, deleted.text
        assert deleted.content == b""

        assert await report_rows(report_id) == 0
        assert report_files(harness, report_id) == []
        for path in (f"/reports/{report_id}", f"/reports/{report_id}/download"):
            gone = await harness.api.get(path, headers=rita)
            assert gone.status_code == 404 and gone.json()["code"] == "REPORT_NOT_FOUND"
        again = await harness.api.delete(f"/reports/{report_id}", headers=rita)
        assert again.status_code == 404

        actions = await audit_actions(report_id)
        assert actions[-1] == (
            AuditAction.REPORT_DELETED,
            {"status": "READY", "own": True, "file": True},
        )

    async def test_only_the_requester_or_an_admin_may_delete(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-delete-who@salience.example.com")
        sam = await actor(harness.api, "sam-delete-who@salience.example.com")
        ravi = await actor(harness.api, "ravi-delete-who@salience.example.com", role=Role.REVIEWER)
        ada = await actor(harness.api, "ada-delete-who@salience.example.com", role=Role.ADMIN)
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()

        # Another researcher, and a reviewer who can read the conversation: the
        # same 404 as a report that does not exist.
        for headers in (sam, ravi):
            refused = await harness.api.delete(f"/reports/{report_id}", headers=headers)
            assert refused.status_code == 404
            assert refused.json()["code"] == "REPORT_NOT_FOUND"
        missing = await harness.api.delete(f"/reports/{uuid.uuid4()}", headers=rita)
        assert missing.status_code == 404 and missing.json()["code"] == "REPORT_NOT_FOUND"
        assert await report_rows(report_id) == 1

        # The Admin may delete Rita's; the audit says it was not the Admin's own.
        assert (await harness.api.delete(f"/reports/{report_id}", headers=ada)).status_code == 204
        assert await report_rows(report_id) == 0
        assert report_files(harness, report_id) == []
        assert (await audit_actions(report_id))[-1][1]["own"] is False

    async def test_a_failed_and_a_withdrawn_report_can_be_deleted(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-delete-any@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        kept, _ = await analysed_conversation(harness, rita)
        harness.renderer.fail = True
        failed = (await ask(harness, rita, for_session(kept))).json()["id"]
        await harness.finish()
        harness.renderer.fail = False
        withdrawn = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()
        await harness.api.delete(f"/sessions/{session['id']}", headers=rita)
        assert (await harness.report(withdrawn, rita))["status"] == "WITHDRAWN"

        for report_id, status in ((failed, "FAILED"), (withdrawn, "WITHDRAWN")):
            response = await harness.api.delete(f"/reports/{report_id}", headers=rita)
            assert response.status_code == 204, response.text
            assert (await audit_actions(report_id))[-1][1]["status"] == status
            assert await report_rows(report_id) == 0

    async def test_a_report_deleted_while_it_is_being_made_leaves_nothing(
        self, harness: Harness
    ) -> None:
        """The race, forced: the report is deleted while its PDF is mid-render."""
        rita = await actor(harness.api, "rita-delete-race@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        harness.renderer.gate = asyncio.Event()

        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await asyncio.wait_for(harness.renderer.started.wait(), timeout=10)
        assert (await stored(report_id)).status is ReportStatus.GENERATING

        deleted = await harness.api.delete(f"/reports/{report_id}", headers=rita)
        assert deleted.status_code == 204
        harness.renderer.gate.set()
        await harness.finish()

        assert await report_rows(report_id) == 0
        assert report_files(harness, report_id) == []
        actions = [a for a, _ in await audit_actions(report_id)]
        assert AuditAction.REPORT_GENERATED not in actions
        assert actions[-1] == AuditAction.REPORT_DELETED

    async def test_clearing_erases_every_one_of_mine_and_nobody_elses(
        self, harness: Harness
    ) -> None:
        rita = await actor(harness.api, "rita-clear@salience.example.com")
        ada = await actor(harness.api, "ada-clear@salience.example.com", role=Role.ADMIN)
        session, _ = await analysed_conversation(harness, rita)
        mine = [
            (await ask(harness, rita, for_session(session))).json()["id"],
            (
                await ask(harness, rita, {"scope": "PERSON", "person_id": session["person_id"]})
            ).json()["id"],
        ]
        admins = (await ask(harness, ada, for_session(session))).json()["id"]
        await harness.finish()

        # The Admin clears her own page only: Rita's survive.
        cleared = await harness.api.post("/reports:clear", headers=ada)
        assert cleared.status_code == 200 and cleared.json() == {"deleted": 1}
        assert await report_rows(admins) == 0
        assert [await report_rows(i) for i in mine] == [1, 1]

        cleared = await harness.api.post("/reports:clear", headers=rita)
        assert cleared.json() == {"deleted": 2}
        assert [await report_rows(i) for i in mine] == [0, 0]
        assert [report_files(harness, i) for i in mine] == [[], []]
        assert (await harness.api.get("/reports", headers=rita)).json()["items"] == []

        # Clearing an empty page is not an error.
        assert (await harness.api.post("/reports:clear", headers=rita)).json() == {"deleted": 0}

        user_id = (await harness.api.get("/auth/me", headers=rita)).json()["id"]
        entries = await audit_actions(user_id)
        assert [c for a, c in entries if a == AuditAction.REPORT_CLEARED] == [
            {"reports": 2, "files": 2},
            {"reports": 0, "files": 0},
        ]

    async def test_a_file_that_cannot_be_erased_keeps_the_row(self, harness: Harness) -> None:
        rita = await actor(harness.api, "rita-delete-fail@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()

        harness.app.state.storage = _UnerasableStorage(storage_for(harness.app))
        for response in (
            await harness.api.delete(f"/reports/{report_id}", headers=rita),
            await harness.api.post("/reports:clear", headers=rita),
        ):
            assert response.status_code == 500
            assert response.json()["code"] == "REPORT_FILE_NOT_ERASED"
        # Nothing was deleted, nothing was audited as deleted, and it still downloads.
        assert await report_rows(report_id) == 1
        assert AuditAction.REPORT_DELETED not in [a for a, _ in await audit_actions(report_id)]
        download = await harness.api.get(f"/reports/{report_id}/download", headers=rita)
        assert download.status_code == 200 and download.content == PDF

    async def test_an_unauthenticated_caller_cannot_delete(self, harness: Harness) -> None:
        assert (await harness.api.delete(f"/reports/{uuid.uuid4()}")).status_code == 401
        assert (await harness.api.post("/reports:clear")).status_code == 401


# ------------------------------------------------------- the lifecycle guard --
class TestTheDatabaseGuardsTheLifecycle:
    async def ready_report(self, harness: Harness) -> str:
        rita = await actor(harness.api, f"rita-guard-{uuid.uuid4().hex[:6]}@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = str((await ask(harness, rita, for_session(session))).json()["id"])
        await harness.finish()
        return report_id

    @pytest.mark.parametrize(
        "change",
        [
            "status = 'PENDING'",
            "status = 'GENERATING'",
            "person_code = 'Someone else'",
            "storage_key = 'reports/x/other.pdf'",
            "page_count = 99",
        ],
    )
    async def test_a_ready_report_cannot_be_changed(self, harness: Harness, change: str) -> None:
        report_id = await self.ready_report(harness)
        async with get_engine().begin() as connection:
            with pytest.raises(DBAPIError, match="ADR-067"):
                await connection.execute(
                    text(f"UPDATE reports SET {change} WHERE id = :id"),  # noqa: S608 - constants
                    {"id": report_id},
                )

    async def test_a_withdrawn_report_may_only_forget_its_file(self, harness: Harness) -> None:
        report_id = await self.ready_report(harness)
        async with get_engine().begin() as connection:
            await connection.execute(
                text(
                    "UPDATE reports SET status = 'WITHDRAWN', withdrawn_at = now() WHERE id = :id"
                ),
                {"id": report_id},
            )
        async with get_engine().begin() as connection:
            with pytest.raises(DBAPIError, match="ADR-071"):
                await connection.execute(
                    text("UPDATE reports SET status = 'READY' WHERE id = :id"), {"id": report_id}
                )
        async with get_engine().begin() as connection:
            await connection.execute(
                text("UPDATE reports SET storage_key = NULL WHERE id = :id"), {"id": report_id}
            )


# ----------------------------------------------------------------- failures --
class TestFailures:
    async def test_a_render_that_fails_is_recorded_and_offers_nothing(
        self, harness: Harness
    ) -> None:
        harness.renderer.fail = True
        rita = await actor(harness.api, "rita-fail@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await harness.finish()
        failed = await harness.report(report_id, rita)
        assert failed["status"] == "FAILED"
        assert failed["error_code"] == "REPORT_RENDER_FAILED"
        assert failed["failure"].startswith("The PDF could not be made.")
        download = await harness.api.get(f"/reports/{report_id}/download", headers=rita)
        assert download.status_code == 409 and download.json()["code"] == "REPORT_NOT_READY"
        assert (await audit_actions(report_id))[-1][0] == AuditAction.REPORT_FAILED

    async def test_a_render_that_runs_too_long_times_out(self) -> None:
        async with harness_with(REPORT_TIMEOUT_SECONDS=1) as h:
            h.renderer.delay = 3
            rita = await actor(h.api, "rita-timeout@salience.example.com")
            session, _ = await analysed_conversation(h, rita)
            report_id = (await ask(h, rita, for_session(session))).json()["id"]
            await h.finish()
            assert (await h.report(report_id, rita))["error_code"] == "REPORT_TIMEOUT"

    async def test_a_requester_deactivated_before_it_is_made_gets_nothing(
        self, harness: Harness
    ) -> None:
        harness.app.dependency_overrides[get_report_runner] = _Idle
        rita = await actor(harness.api, "rita-gone@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        async with get_sessionmaker()() as db:
            await db.execute(
                text("UPDATE users SET is_active = false WHERE email = :email"),
                {"email": "rita-gone@salience.example.com"},
            )
            await db.commit()
        runner_for(harness.app).submit(uuid.UUID(report_id))
        await harness.finish()
        report = await stored(report_id)
        assert (report.status, report.error_code) == (
            ReportStatus.FAILED,
            "REPORT_SOURCE_UNAVAILABLE",
        )
        assert harness.renderer.html == []


# ----------------------------------------------------------------- recovery --
class TestRecovery:
    async def test_two_runners_make_a_report_once(self, harness: Harness) -> None:
        harness.renderer.gate = asyncio.Event()
        rita = await actor(harness.api, "rita-twice@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = uuid.UUID((await ask(harness, rita, for_session(session))).json()["id"])
        await asyncio.wait_for(harness.renderer.started.wait(), timeout=10)
        # A second claim, as a second replica recovering the same report would make.
        runner_for(harness.app).submit(report_id)
        await asyncio.sleep(0.3)
        harness.renderer.gate.set()
        await harness.finish()
        assert len(harness.renderer.html) == 1
        assert (await stored(str(report_id))).attempts == 1

    async def test_a_stale_generation_is_requeued_once_then_given_up(
        self, harness: Harness
    ) -> None:
        harness.app.dependency_overrides[get_report_runner] = _Idle
        rita = await actor(harness.api, "rita-stale@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        first = (await ask(harness, rita, for_session(session))).json()["id"]
        second = (await ask(harness, rita, for_session(session))).json()["id"]
        long_ago = datetime.now(UTC) - timedelta(hours=1)
        async with get_engine().begin() as connection:
            for report_id, attempts in ((first, 1), (second, 2)):
                await connection.execute(
                    text(
                        "UPDATE reports SET status = 'GENERATING', started_at = :at, "
                        "attempts = :attempts WHERE id = :id"
                    ),
                    {"at": long_ago, "attempts": attempts, "id": report_id},
                )
        async with get_sessionmaker()() as session_:
            pending = await maintenance_for(harness.app, session_).recover()
        assert pending == [uuid.UUID(first)]
        given_up = await stored(second)
        assert (given_up.status, given_up.error_code) == (ReportStatus.FAILED, "REPORT_INTERRUPTED")

    async def test_a_fresh_generation_is_left_alone(self, harness: Harness) -> None:
        harness.renderer.gate = asyncio.Event()
        rita = await actor(harness.api, "rita-fresh@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await asyncio.wait_for(harness.renderer.started.wait(), timeout=10)
        async with get_sessionmaker()() as session_:
            assert await maintenance_for(harness.app, session_).recover() == []
        assert (await stored(report_id)).status is ReportStatus.GENERATING
        harness.renderer.gate.set()
        await harness.finish()

    async def test_a_shutdown_hands_a_running_report_back(self, harness: Harness) -> None:
        harness.renderer.gate = asyncio.Event()
        rita = await actor(harness.api, "rita-shutdown@salience.example.com")
        session, _ = await analysed_conversation(harness, rita)
        report_id = (await ask(harness, rita, for_session(session))).json()["id"]
        await asyncio.wait_for(harness.renderer.started.wait(), timeout=10)
        await runner_for(harness.app).close(grace_seconds=0.1)
        assert (await stored(report_id)).status is ReportStatus.PENDING


# ----------------------------------------------------------------- snapshot --
async def test_the_snapshot_does_not_see_a_commit_made_during_it() -> None:
    """ADR-068: a report's figures and its log are read in one REPEATABLE READ snapshot."""
    count = text("SELECT count(*) FROM users")
    async with get_sessionmaker()() as reader:
        async with SqlAlchemySnapshot(reader).snapshot():
            before = (await reader.execute(count)).scalar_one()
            async with get_engine().begin() as writer:
                await writer.execute(
                    text(
                        "INSERT INTO users (id, email, password_hash, full_name, role, is_active) "
                        "VALUES (:id, :email, 'x', 'Snapshot', 'RESEARCHER', true)"
                    ),
                    {"id": uuid.uuid4(), "email": f"{uuid.uuid4().hex}@salience.example.com"},
                )
            during = (await reader.execute(count)).scalar_one()
        after = (await reader.execute(count)).scalar_one()
    assert during == before
    assert after == before + 1


async def test_the_report_runner_needs_no_lifespan(harness: Harness) -> None:
    assert isinstance(runner_for(harness.app), ReportRunner)
    async with get_sessionmaker()() as db:
        assert (await db.execute(select(func.count()).select_from(Report))).scalar_one() == 0


# ------------------------------------------------------------- real Chromium --
@requires_chromium
async def test_a_real_pdf_from_the_real_browser() -> None:
    async with harness_with() as h:
        h.app.state.pdf_renderer = ChromiumRenderer()
        try:
            rita = await actor(h.api, "rita-chromium@salience.example.com")
            session, _ = await analysed_conversation(h, rita)
            report_id = (await ask(h, rita, for_session(session))).json()["id"]
            await h.finish()
            report = await h.report(report_id, rita)
            assert report["status"] == "READY", report
            assert report["page_count"] >= 2
            data = (await h.api.get(f"/reports/{report_id}/download", headers=rita)).content
            assert data.startswith(b"%PDF-") and len(data) == report["file_size_bytes"]
        finally:
            await h.app.state.pdf_renderer.close()
