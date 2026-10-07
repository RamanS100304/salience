"""The demo dataset (``python -m app.db.seed --demo``), against a real PostgreSQL.

It is written through the services and analysed through the configured
provider, so these tests read it back through the analytics API, as the
dashboard will.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.db.demo import DEMO_OWNER_EMAIL, DEMO_SUBJECTS, DemoState, demo_state, seed_demo
from app.repositories.user_repository import UserRepository
from tests.integration import requires_database
from tests.integration.test_conversation_flow import actor

pytestmark = [pytest.mark.integration, requires_database]

#: 11:30 in India on 7 October 2026.
NOW = datetime(2026, 10, 7, 6, 0, tzinfo=UTC)
RANGE = {"from": "2026-07-10", "to": "2026-10-07"}


async def owner_id() -> uuid.UUID:
    async with get_sessionmaker()() as db:
        user = await UserRepository(db).get_by_email(DEMO_OWNER_EMAIL)
        assert user is not None
        return user.id


async def state() -> DemoState:
    async with get_sessionmaker()() as db:
        return await demo_state(db, await owner_id())


async def test_the_dataset_its_zone_and_its_idempotence(api: AsyncClient) -> None:
    headers = await actor(api, DEMO_OWNER_EMAIL)
    second = await actor(api, "not-the-demo-owner@salience.example.com")
    assert await state() is DemoState.ABSENT

    analysed = await seed_demo(get_sessionmaker(), await owner_id(), get_settings(), now=NOW)

    subject_turns = sum(
        len(c.subject_turns) for subject in DEMO_SUBJECTS for c in subject.conversations
    )
    assert analysed == subject_turns - 1  # one is left awaiting, on purpose
    assert await state() is DemoState.COMPLETE

    india = (
        await api.get(
            "/analytics/overview", params={**RANGE, "tz": "Asia/Kolkata"}, headers=headers
        )
    ).json()
    kpis = india["kpis"]
    assert (kpis["people"], kpis["sessions_active"]) == (3, 12)
    assert (kpis["analysed"], kpis["awaiting"]) == (analysed, 1)
    assert india["range"]["granularity"] == "week"
    # Every level and several emotions occur, so every chart has something to draw.
    assert all(r["count"] > 0 for r in india["risk_distribution"])
    assert sum(e["count"] > 0 for e in india["emotion_distribution"]) >= 4
    assert india["high_risk_sessions"]

    # "Late-night call": 47 days before 7 October, at 01:30 in India, which is
    # 20:00 UTC the evening before. Seven turns: four subject, three counsellor.
    utc = (
        await api.get("/analytics/overview", params={**RANGE, "tz": "UTC"}, headers=headers)
    ).json()
    india_days = {d["day"]: d["turns"] for d in india["activity"]}
    utc_days = {d["day"]: d["turns"] for d in utc["activity"]}
    assert (india_days["2026-08-20"], india_days["2026-08-21"]) == (0, 7)
    assert (utc_days["2026-08-20"], utc_days["2026-08-21"]) == (7, 0)

    # A second Researcher does not see it; that is what the checklist shows.
    theirs = (await api.get("/analytics/overview", params=RANGE, headers=second)).json()
    assert theirs["kpis"]["people"] == 0


async def test_a_run_that_stopped_part_way_is_reported_not_repeated(api: AsyncClient) -> None:
    headers = await actor(api, DEMO_OWNER_EMAIL)
    await seed_demo(get_sessionmaker(), await owner_id(), get_settings(), now=NOW)
    persons = (await api.get("/persons", params={"page_size": 100}, headers=headers)).json()
    last = next(p for p in persons["items"] if p["code"] == DEMO_SUBJECTS[-1].code)

    assert (await api.delete(f"/persons/{last['id']}", headers=headers)).is_success

    assert await state() is DemoState.PARTIAL
