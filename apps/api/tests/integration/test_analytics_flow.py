"""Analytics end to end over HTTP, against a real PostgreSQL (M6).

What only a real database can prove, and so what this module is for:

* **the figures are right** — against a fixture whose every number is written
  down here, and against an independent recount of a transcript the mock
  analysed;
* **every role** gets exactly its read scope, and a second Researcher's 404 for
  someone else's subject or conversation is the 404 for one that does not exist;
* **days are drawn in the reader's zone**: a turn at 01:30 in India is on the
  Indian day, and a browser's legacy zone name is answered, not refused;
* **the view** (migration 0006) holds each turn's latest *completed* analysis,
  and forgets deleted turns, conversations and subjects;
* **one statement is one snapshot**: analyses committing while the dashboard is
  read never make its figures disagree with each other — tested as a race;
* **``ANALYTICS_MAX_RANGE_DAYS``** is verified by changing it.
"""

from __future__ import annotations

import asyncio
import itertools
import statistics
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.ai.labels import EMOTIONS, RISK_LEVELS, RISK_SCORE
from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.core.ids import uuid7
from app.core.permissions import Role
from app.core.timezones import _table
from app.main import create_app
from tests.integration import requires_database
from tests.integration.test_conversation_flow import actor, make_person

pytestmark = [pytest.mark.integration, requires_database]

IST = ZoneInfo("Asia/Kolkata")
SEPTEMBER = {"from": "2026-09-01", "to": "2026-09-30"}


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    """A wall-clock time in India in September 2026."""
    return datetime(2026, 9, day, hour, minute, tzinfo=IST)


# ------------------------------------------------------------------ building --
async def model_versions(suffix: str) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """One distress, emotion and explainability version, for predictions written by hand."""
    ids = (uuid7(), uuid7(), uuid7())
    async with get_sessionmaker()() as db:
        for version_id, kind in zip(ids, ("DISTRESS", "EMOTION", "EXPLAINABILITY"), strict=True):
            await db.execute(
                text(
                    "INSERT INTO model_versions (id, kind, provider, name, version) "
                    "VALUES (:id, CAST(:kind AS model_kind), 'fixture', :name, :version)"
                ),
                {
                    "id": version_id,
                    "kind": kind,
                    "name": f"fixture-{kind.lower()}",
                    "version": suffix,
                },
            )
        await db.commit()
    return ids


async def rate(
    message_id: str,
    level: str | None,
    confidence: float | None,
    emotion: str | None,
    *,
    versions: tuple[uuid.UUID, uuid.UUID, uuid.UUID],
    at: datetime | None = None,
    status: str = "COMPLETED",
) -> None:
    """Write a prediction directly. Inserting is allowed; only changing one is refused."""
    created = at or datetime.now(UTC)
    completed = None if status == "PENDING" else created + timedelta(milliseconds=5)
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "INSERT INTO predictions (id, message_id, distress_model_version_id, "
                "emotion_model_version_id, explainability_model_version_id, status, risk_level, "
                "risk_confidence, primary_emotion, emotion_confidence, error_code, created_at, "
                "completed_at) VALUES (:id, :message_id, :d, :e, :x, "
                "CAST(:status AS prediction_status), CAST(:level AS risk_level), :confidence, "
                ":emotion, :emotion_confidence, :error_code, :created, :completed)"
            ),
            {
                "id": uuid7(),
                "message_id": uuid.UUID(message_id),
                "d": versions[0],
                "e": versions[1],
                "x": versions[2],
                "status": status,
                "level": level,
                "confidence": confidence,
                "emotion": emotion,
                "emotion_confidence": 0.5 if emotion else None,
                "error_code": "FIXTURE_FAILURE" if status == "FAILED" else None,
                "created": created,
                "completed": completed,
            },
        )
        await db.commit()


async def conversation_at(
    api: AsyncClient,
    headers: dict[str, str],
    person_id: str,
    title: str,
    turns: Iterable[tuple[str, str, datetime]],
    *,
    ended_at: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A conversation whose turns were spoken at the given instants."""
    turns = list(turns)
    created = await api.post(
        "/sessions",
        json={
            "person_id": person_id,
            "title": title,
            "status": "ACTIVE",
            "started_at": turns[0][2].isoformat(),
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    session = created.json()
    imported = await api.post(
        f"/sessions/{session['id']}/messages:bulk",
        json={
            "messages": [
                {"speaker": speaker, "content": content, "sent_at": sent.isoformat()}
                for speaker, content, sent in turns
            ]
        },
        headers=headers,
    )
    assert imported.status_code == 201, imported.text
    if ended_at is not None:
        closed = await api.patch(
            f"/sessions/{session['id']}",
            json={"status": "CLOSED", "ended_at": ended_at.isoformat()},
            headers=headers,
        )
        assert closed.status_code == 200, closed.text
    transcript = await api.get(f"/sessions/{session['id']}/messages", headers=headers)
    return session, list(transcript.json()["items"])


@dataclass
class Fixture:
    """Two subjects and three conversations, every prediction written by hand.

    The numbers each test expects are derived in the comments beside the data.
    """

    owner: dict[str, str]
    second: dict[str, str]
    reviewer: dict[str, str]
    admin: dict[str, str]
    p1: dict[str, Any]
    p2: dict[str, Any]
    s1: dict[str, Any]
    s2: dict[str, Any]
    s3: dict[str, Any]
    t1: list[dict[str, Any]]
    t2: list[dict[str, Any]]
    t3: list[dict[str, Any]]
    versions: tuple[uuid.UUID, uuid.UUID, uuid.UUID]


S1_TEXTS = (
    ("SUBJECT", "I went for a walk and called my sister."),
    ("COUNSELOR", "That sounds like a good step."),
    ("SUBJECT", "I feel trapped and there is no way out at all."),
    ("SUBJECT", "Everything is heavy."),
    ("SUBJECT", "I am worried about the exam tomorrow."),
    ("SUBJECT", "Not sure."),
)


async def build(api: AsyncClient) -> Fixture:
    tag = uuid.uuid4().hex[:6]
    owner = await actor(api, f"owner-{tag}@salience.example.com")
    second = await actor(api, f"second-{tag}@salience.example.com")
    reviewer = await actor(api, f"reviewer-{tag}@salience.example.com", role=Role.REVIEWER)
    admin = await actor(api, f"admin-{tag}@salience.example.com", role=Role.ADMIN)
    p1 = await make_person(api, owner, f"P1 {tag}")
    p2 = await make_person(api, owner, f"P2 {tag}")

    # S1, 10 September from 09:00 India time (03:30 UTC): six turns, one of them
    # the counsellor's and one of the subject's left unanalysed. Closed.
    s1, t1 = await conversation_at(
        api,
        owner,
        p1["id"],
        "S1",
        [(speaker, content, ist(10, 9, i)) for i, (speaker, content) in enumerate(S1_TEXTS)],
        ended_at=ist(10, 9, 30),
    )
    # S2, 12 September at 10:00. Open.
    s2, t2 = await conversation_at(
        api,
        owner,
        p1["id"],
        "S2",
        [("SUBJECT", "I am scared.", ist(12, 10)), ("SUBJECT", "I feel calmer.", ist(12, 10, 1))],
    )
    # S3, 11 September at 01:30 India time — 20:00 UTC on the 10th.
    s3, t3 = await conversation_at(
        api, owner, p2["id"], "S3", [("SUBJECT", "I miss her.", ist(11, 1, 30))]
    )

    versions = await model_versions(tag)
    for turn, level, confidence, emotion in (
        (t1[0], "Low", 0.90, "Hope"),
        (t1[2], "High", 0.80, "Despair"),
        (t1[3], "High", 0.60, "Despair"),  # High, but below the 0.70 threshold
        (t1[4], "Medium", 0.50, "Anxiety"),
        (t2[0], "High", 0.95, "Fear"),
        (t2[1], "Low", 0.70, "Hope"),
        (t3[0], "Medium", 0.65, "Sadness"),
    ):
        await rate(turn["id"], level, confidence, emotion, versions=versions)
    return Fixture(owner, second, reviewer, admin, p1, p2, s1, s2, s3, t1, t2, t3, versions)


#: The analysed turns in reading order per conversation: (score, confidence).
SCORES = [1, 3, 3, 2, 3, 1, 2]
CONFIDENCES = [0.90, 0.80, 0.60, 0.50, 0.95, 0.70, 0.65]


async def overview(api: AsyncClient, headers: dict[str, str], **params: str) -> dict[str, Any]:
    response = await api.get("/analytics/overview", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def by(items: list[dict[str, Any]], key: str) -> dict[str, Any]:
    return {item[key]: item for item in items}


# ------------------------------------------------------------- the figures --
class TestTheFigures:
    async def test_every_headline_figure_against_the_fixture(self, api: AsyncClient) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        k = body["kpis"]

        assert k["people"] == 2
        assert k["people_active"] == 2
        assert k["sessions_active"] == 3
        assert k["turns"] == 9  # six, two and one
        assert k["subject_turns"] == 8  # less the counsellor's
        assert k["analysed"] == 7
        assert k["awaiting"] == 1
        # High at or above 0.70: S1 turn 3 (0.80) and S2 turn 1 (0.95). Not 0.60.
        assert k["high_risk"] == 2
        assert k["high_risk_threshold"] == pytest.approx(0.70)
        assert k["risk"]["mean"] == pytest.approx(statistics.fmean(SCORES))
        assert k["risk"]["sd"] == pytest.approx(statistics.stdev(SCORES))
        assert k["confidence"]["mean"] == pytest.approx(statistics.fmean(CONFIDENCES))
        assert k["confidence"]["sd"] == pytest.approx(statistics.stdev(CONFIDENCES))
        # Hope and Despair tie at two; ADR-015 lists Despair first.
        assert k["dominant_emotion"] == "Despair"
        # Highest: a score of 3, and the surest of those (0.95).
        assert k["highest"]["message_id"] == f.t2[0]["id"]
        assert k["highest"]["session_title"] == "S2"
        assert k["highest"]["excerpt"] == "I am scared."
        assert k["highest"]["excerpt_truncated"] is False
        # Lowest: a score of 1, and the surest of those (0.90).
        assert k["lowest"]["message_id"] == f.t1[0]["id"]

    async def test_distributions_name_every_label_in_vocabulary_order(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        risk = body["risk_distribution"]
        assert [r["level"] for r in risk] == list(RISK_LEVELS)
        assert [r["count"] for r in risk] == [3, 2, 2]
        assert sum(r["share"] for r in risk) == pytest.approx(1.0)
        emotions = body["emotion_distribution"]
        assert [e["emotion"] for e in emotions] == list(EMOTIONS)
        assert by(emotions, "emotion")["Despair"]["count"] == 2
        assert by(emotions, "emotion")["Joy"]["count"] == 0

    async def test_transitions_are_consecutive_analysed_turns_within_one_conversation(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        pairs = {(t["from_level"], t["to_level"]): t["count"] for t in body["transitions"]}
        assert len(pairs) == 9
        # S1: Low→High, High→High, High→Medium (its last turn is unanalysed and
        # skipped). S2: High→Low. S3 has one turn. Nothing crosses from S1's
        # Medium into S2's High, or from S2 into S3.
        assert pairs == {
            ("High", "High"): 1,
            ("High", "Medium"): 1,
            ("High", "Low"): 1,
            ("Medium", "High"): 0,
            ("Medium", "Medium"): 0,
            ("Medium", "Low"): 0,
            ("Low", "High"): 1,
            ("Low", "Medium"): 0,
            ("Low", "Low"): 0,
        }

    async def test_the_trend_its_gaps_and_its_moving_average(self, api: AsyncClient) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        assert body["range"]["granularity"] == "day"
        trend = by(body["trend"], "bucket")
        assert len(trend) == 30
        # A day with no turns is present, with nulls, not zeros.
        empty = trend["2026-09-05"]
        assert empty["turns"] == 0
        assert empty["risk_mean"] is None
        assert empty["confidence"] == {"mean": None, "sd": None}
        # 10 Sep: S1's four analysed turns, 1 3 3 2. 11 Sep: S3's 2. 12 Sep: 3 1.
        assert trend["2026-09-10"]["risk_mean"] == pytest.approx(2.25)
        assert trend["2026-09-11"]["risk_mean"] == pytest.approx(2.0)
        assert trend["2026-09-12"]["risk_mean"] == pytest.approx(2.0)
        assert by(trend["2026-09-10"]["risk"], "level")["High"]["count"] == 2
        # The moving average skips the empty days before it.
        assert trend["2026-09-10"]["risk_moving_average"] == pytest.approx(2.25)
        assert trend["2026-09-12"]["risk_moving_average"] == pytest.approx((2.25 + 2 + 2) / 3)
        # Seven buckets later, 10 September has left the window.
        assert trend["2026-09-17"]["risk_moving_average"] == pytest.approx(2.0)
        assert trend["2026-09-19"]["risk_moving_average"] is None

    @pytest.mark.parametrize(
        ("granularity", "buckets"),
        [
            # ISO weeks start on Monday; 1 September 2026 is a Tuesday.
            ("week", ["2026-08-31", "2026-09-07", "2026-09-14", "2026-09-21", "2026-09-28"]),
            ("month", ["2026-09-01"]),
        ],
    )
    async def test_week_and_month_buckets(
        self, api: AsyncClient, granularity: str, buckets: list[str]
    ) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata", granularity=granularity)

        assert [p["bucket"] for p in body["trend"]] == buckets
        assert sum(p["analysed"] for p in body["trend"]) == 7

    async def test_the_conversation_lists(self, api: AsyncClient) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        # By latest turn: S2 (12th), S3 (11th, 01:30), S1 (10th).
        assert [s["title"] for s in body["recent_sessions"]] == ["S2", "S3", "S1"]
        # One high-risk turn each; S1's mean risk (2.25) is above S2's (2.0).
        assert [s["title"] for s in body["high_risk_sessions"]] == ["S1", "S2"]
        s1 = body["high_risk_sessions"][0]
        # Six turns, five of them the subject's, four analysed (one left awaiting).
        assert (s1["turns"], s1["subject_turns"], s1["analysed"]) == (6, 5, 4)
        assert s1["high_risk"] == 1
        assert s1["peak_risk"] == "High"
        assert s1["dominant_emotion"] == "Despair"
        assert s1["status"] == "CLOSED"

    async def test_the_figures_match_a_recount_of_what_the_mock_said(
        self, api: AsyncClient
    ) -> None:
        """An independent oracle: the transcript's own analyses, counted in Python."""
        headers = await actor(api, "recount@salience.example.com")
        person = await make_person(api, headers, "Recount")
        texts = [
            "I feel trapped and exhausted, there is no way out.",
            "Had a lovely day with my family, feeling hopeful about the future.",
            "I'm angry that nobody listens, it's unfair and I hate it.",
            "I'm scared about tomorrow, my chest is tight and I can't sleep.",
            "I feel numb and empty, like nothing matters.",
            "I went for a walk and called my sister.",
        ]
        session, turns = await conversation_at(
            api,
            headers,
            person["id"],
            "Recount",
            [("SUBJECT", t, ist(15, 12, i)) for i, t in enumerate(texts)],
        )
        for turn in turns:
            assert (await api.post(f"/messages/{turn['id']}:analyze", headers=headers)).is_success
        items = (await api.get(f"/sessions/{session['id']}/messages", headers=headers)).json()[
            "items"
        ]
        results = [item["analysis"]["result"] for item in items]

        body = await overview(api, headers, **SEPTEMBER, tz="Asia/Kolkata")

        scores = [RISK_SCORE[r["risk_level"]] for r in results]
        confidences = [r["risk_confidence"] for r in results]
        assert body["kpis"]["analysed"] == len(results)
        assert body["kpis"]["risk"]["mean"] == pytest.approx(statistics.fmean(scores))
        assert body["kpis"]["confidence"]["sd"] == pytest.approx(statistics.stdev(confidences))
        assert {r["level"]: r["count"] for r in body["risk_distribution"]} == {
            level: sum(r["risk_level"] == level for r in results) for level in RISK_LEVELS
        }
        assert {e["emotion"]: e["count"] for e in body["emotion_distribution"]} == {
            emotion: sum(r["primary_emotion"] == emotion for r in results) for emotion in EMOTIONS
        }
        expected_pairs: dict[tuple[str, str], int] = {}
        for before, after in itertools.pairwise(results):
            pair = (before["risk_level"], after["risk_level"])
            expected_pairs[pair] = expected_pairs.get(pair, 0) + 1
        actual = {
            (t["from_level"], t["to_level"]): t["count"] for t in body["transitions"] if t["count"]
        }
        assert actual == expected_pairs
        threshold = body["kpis"]["high_risk_threshold"]
        assert body["kpis"]["high_risk"] == sum(
            r["risk_level"] == "High" and r["risk_confidence"] >= threshold for r in results
        )


# ---------------------------------------------------------------- the roles --
class TestEveryRole:
    async def test_the_reviewer_and_the_admin_see_what_the_owner_sees(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        owner = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        for headers in (f.reviewer, f.admin):
            seen = await overview(api, headers, **SEPTEMBER, tz="Asia/Kolkata")
            assert seen["kpis"] == owner["kpis"]
            assert seen["trend"] == owner["trend"]
            assert seen["recent_sessions"] == owner["recent_sessions"]

    async def test_a_second_researcher_sees_nothing_and_is_told_so_with_nulls(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        body = await overview(api, f.second, **SEPTEMBER, tz="Asia/Kolkata")

        k = body["kpis"]
        assert (k["people"], k["turns"], k["analysed"], k["high_risk"]) == (0, 0, 0, 0)
        assert k["risk"] == {"mean": None, "sd": None}
        assert k["dominant_emotion"] is None
        assert k["highest"] is None
        assert all(r["count"] == 0 and r["share"] == 0 for r in body["risk_distribution"])
        assert all(t["count"] == 0 for t in body["transitions"])
        assert body["recent_sessions"] == body["high_risk_sessions"] == []
        assert len(body["trend"]) == 30
        assert all(p["risk_mean"] is None for p in body["trend"])

    async def test_someone_elses_subject_or_conversation_is_the_404_for_one_that_does_not_exist(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        for path, code in (
            (f"/analytics/persons/{f.p1['id']}", "PERSON_NOT_FOUND"),
            (f"/analytics/persons/{uuid.uuid4()}", "PERSON_NOT_FOUND"),
            (f"/analytics/sessions/{f.s1['id']}", "SESSION_NOT_FOUND"),
            (f"/analytics/sessions/{uuid.uuid4()}", "SESSION_NOT_FOUND"),
        ):
            response = await api.get(path, headers=f.second)
            assert response.status_code == 404, path
            assert response.json()["code"] == code

        for headers in (f.owner, f.reviewer, f.admin):
            assert (await api.get(f"/analytics/persons/{f.p1['id']}", headers=headers)).is_success
            assert (await api.get(f"/analytics/sessions/{f.s1['id']}", headers=headers)).is_success

    async def test_signed_out_is_401(self, api: AsyncClient) -> None:
        assert (await api.get("/analytics/overview")).status_code == 401


# ------------------------------------------------------ one subject, one talk --
class TestOneSubjectAndOneConversation:
    async def test_a_subject_over_time(self, api: AsyncClient) -> None:
        f = await build(api)

        response = await api.get(
            f"/analytics/persons/{f.p1['id']}",
            params={**SEPTEMBER, "tz": "Asia/Kolkata"},
            headers=f.owner,
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["person"]["code"] == f.p1["code"]
        assert body["kpis"]["turns"] == 8  # S1 and S2, not P2's S3
        assert body["kpis"]["analysed"] == 6
        assert body["kpis"]["people"] == 1
        assert [s["title"] for s in body["sessions"]] == ["S1", "S2"]
        assert sum(t["count"] for t in body["transitions"]) == 4  # three in S1, one in S2

    async def test_one_conversation_whole(self, api: AsyncClient) -> None:
        f = await build(api)

        response = await api.get(f"/analytics/sessions/{f.s1['id']}", headers=f.owner)

        assert response.status_code == 200, response.text
        body = response.json()
        header = body["session"]
        assert header["title"] == "S1"
        assert header["status"] == "CLOSED"
        assert header["duration_seconds"] == 30 * 60  # 09:00 to 09:30
        assert header["turn_span_seconds"] == 5 * 60  # turn 1 at 09:00, turn 6 at 09:05
        words = [len(content.split()) for _, content in S1_TEXTS]
        assert body["words_per_turn"]["mean"] == pytest.approx(statistics.fmean(words))
        assert body["words_per_turn"]["sd"] == pytest.approx(statistics.stdev(words))
        assert [t["sequence_no"] for t in body["turns"]] == [1, 3, 4, 5]
        assert [t["risk_score"] for t in body["turns"]] == [1, 3, 3, 2]
        assert body["kpis"]["awaiting"] == 1
        # Scores 1, 3, 3, 2: the second half (2.5) above the first (2.0), so risk
        # rose. Low→High once. The 0.60 High is below the threshold, so it is
        # explained rather than counted. Despair twice; Anxiety and Hope tie at
        # one, and ADR-015 lists Anxiety first.
        assert body["summary"] == (
            "4 of the person's 5 messages have been analysed; 1 is still waiting. "
            "The model rated 1 message high risk, 1 medium and 1 low. "
            "1 more message was rated high, but the model was unsure, so it is not counted; "
            "read it carefully. "
            "Risk escalated to high once during the conversation. "
            "Over the conversation, risk rose. "
            "The most common emotion was Despair (2 of 4 messages), followed by Anxiety. "
            "1 high-risk message has no reviewer note yet."
        )
        (flag,) = body["flagged"]
        assert (flag["message_id"], flag["sequence_no"]) == (f.t1[2]["id"], 3)
        assert (flag["reviewed"], flag["note_count"], flag["latest_note"]) == (False, 0, None)
        assert flag["excerpt"] == "I feel trapped and there is no way out at all."

    async def test_an_open_conversation_has_no_length_yet(self, api: AsyncClient) -> None:
        f = await build(api)

        body = (await api.get(f"/analytics/sessions/{f.s2['id']}", headers=f.owner)).json()

        assert body["session"]["ended_at"] is None
        assert body["session"]["duration_seconds"] is None
        assert body["session"]["turn_span_seconds"] == 60


# --------------------------------------------------------------- the zone --
class TestDaysInTheReadersZone:
    async def test_a_turn_at_0130_in_india_is_on_the_indian_day(self, api: AsyncClient) -> None:
        f = await build(api)

        india = by(
            (await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata"))["activity"], "day"
        )
        utc = by((await overview(api, f.owner, **SEPTEMBER, tz="UTC"))["activity"], "day")

        # S3's one turn: 11 September in India, 10 September in UTC.
        assert (india["2026-09-10"]["turns"], india["2026-09-11"]["turns"]) == (6, 1)
        assert (utc["2026-09-10"]["turns"], utc["2026-09-11"]["turns"]) == (7, 0)

    async def test_the_legacy_name_chrome_sends_is_answered_as_the_canonical_zone(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        legacy = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Calcutta")
        canonical = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        assert legacy["range"]["timezone"] == "Asia/Kolkata"
        assert legacy == canonical

    async def test_without_a_zone_the_callers_settings_apply(self, api: AsyncClient) -> None:
        f = await build(api)

        body = await overview(api, f.owner, **SEPTEMBER)

        assert body["range"]["timezone"] == "UTC"  # every account's default

    async def test_the_default_range_is_thirty_days_ending_today(self, api: AsyncClient) -> None:
        f = await build(api)

        body = await overview(api, f.owner, tz="Asia/Kolkata")

        today = datetime.now(IST).date()
        assert body["range"]["end_date"] == today.isoformat()
        assert body["range"]["start_date"] == (today - timedelta(days=29)).isoformat()
        assert body["range"]["days"] == 30

    @pytest.mark.parametrize(
        ("params", "code"),
        [
            ({"tz": "Mars/Base"}, "INVALID_TIMEZONE"),
            ({"tz": "localtime"}, "INVALID_TIMEZONE"),
            ({"from": "2026-09-10", "to": "2026-09-01"}, "INVALID_DATE_RANGE"),
            ({"from": "2020-01-01", "to": "2026-09-01"}, "DATE_RANGE_TOO_LONG"),
        ],
    )
    async def test_a_bad_range_is_a_422_naming_the_field(
        self, api: AsyncClient, params: dict[str, str], code: str
    ) -> None:
        headers = await actor(api, f"range-{uuid.uuid4().hex[:6]}@salience.example.com")

        response = await api.get("/analytics/overview", params=params, headers=headers)

        assert response.status_code == 422
        assert response.json()["code"] == code
        assert response.json()["errors"][0]["field"].startswith("query.")

    async def test_postgresql_accepts_every_canonical_zone(self) -> None:
        zones, _ = _table()
        async with get_sessionmaker()() as db:
            for zone in [*sorted(zones), "UTC"]:
                await db.execute(text("SELECT now() AT TIME ZONE CAST(:tz AS text)"), {"tz": zone})

    async def test_a_zone_the_database_lacks_is_a_422_not_a_500(
        self, api: AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The second line of defence, should a server's tz data lag ``tzdata``.

        It needs turns in scope: PostgreSQL only evaluates ``AT TIME ZONE`` on a
        row, so over no rows a zone it lacks is never refused. That is also why
        the unresolved alias passed every test with an empty database.
        """
        f = await build(api)
        # Let an alias through unresolved; this PostgreSQL refuses it.
        monkeypatch.setattr("app.services.analytics_range.canonical_zone", lambda name: name)

        response = await api.get(
            "/analytics/overview", params={**SEPTEMBER, "tz": "Asia/Calcutta"}, headers=f.owner
        )

        assert response.status_code == 422, response.text
        assert response.json()["code"] == "INVALID_TIMEZONE"


# ----------------------------------------------------------------- the view --
class TestTheView:
    async def test_a_newer_completed_analysis_replaces_the_old_and_a_failure_does_not(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)
        later = datetime.now(UTC) + timedelta(minutes=1)
        newer_models = await model_versions("newer")

        # S2 turn 2: Low, re-analysed under newer models as High.
        await rate(f.t2[1]["id"], "High", 0.99, "Fear", versions=newer_models, at=later)
        # S1 turn 1: Low; a newer attempt FAILED and another is PENDING.
        await rate(
            f.t1[0]["id"], None, None, None, versions=newer_models, at=later, status="FAILED"
        )
        other = await model_versions("pending")
        await rate(f.t1[0]["id"], None, None, None, versions=other, at=later, status="PENDING")

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        assert [r["count"] for r in body["risk_distribution"]] == [4, 2, 1]
        assert body["kpis"]["analysed"] == 7
        assert body["kpis"]["lowest"]["message_id"] == f.t1[0]["id"]

    async def test_deleted_turns_conversations_and_subjects_leave_every_figure(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        # A turn of the open conversation (S1 is closed, and its transcript with it).
        assert (await api.delete(f"/messages/{f.t2[1]['id']}", headers=f.owner)).is_success
        after_turn = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        assert (after_turn["kpis"]["turns"], after_turn["kpis"]["analysed"]) == (8, 6)

        assert (await api.delete(f"/sessions/{f.s2['id']}", headers=f.owner)).is_success
        after_session = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        assert after_session["kpis"]["sessions_active"] == 2
        assert after_session["kpis"]["analysed"] == 5

        assert (await api.delete(f"/persons/{f.p2['id']}", headers=f.owner)).is_success
        after_person = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        assert after_person["kpis"]["people"] == 1
        assert after_person["kpis"]["analysed"] == 4
        gone = await api.get(f"/analytics/persons/{f.p2['id']}", headers=f.owner)
        assert gone.status_code == 404

    async def test_the_views_risk_score_is_labels_risk_score(self, api: AsyncClient) -> None:
        await build(api)

        async with get_sessionmaker()() as db:
            rows = (
                await db.execute(
                    text(
                        "SELECT DISTINCT risk_level::text, risk_score FROM v_message_analysis "
                        "WHERE prediction_id IS NOT NULL"
                    )
                )
            ).all()

        assert dict(rows) == RISK_SCORE


# ----------------------------------------------------------------- the race --
@asynccontextmanager
async def slow_analysis_api() -> AsyncIterator[AsyncClient]:
    """The real app with a mock that takes a moment, so commits spread out."""
    settings = get_settings().model_copy(update={"AI_MOCK_LATENCY_MS": 40})
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver/api/v1") as client:
        yield client


def assert_consistent(body: dict[str, Any]) -> None:
    """Every figure on one dashboard describes the same set of analysed turns."""
    analysed = body["kpis"]["analysed"]
    assert sum(r["count"] for r in body["risk_distribution"]) == analysed
    assert sum(e["count"] for e in body["emotion_distribution"]) == analysed
    assert sum(p["analysed"] for p in body["trend"]) == analysed
    assert sum(t["count"] for t in body["transitions"]) == max(analysed - 1, 0)
    assert sum(d["turns"] for d in body["activity"]) == body["kpis"]["turns"]
    assert (body["kpis"]["highest"] is None) == (analysed == 0)


class TestOneStatementIsOneSnapshot:
    async def test_figures_agree_while_analyses_commit(self) -> None:
        """Readers loop without pause for as long as analyses are committing.

        The first version of this test read in waves beside the analyses, and it
        passed with the snapshot deliberately broken (the KPI row read by a
        second statement 50 ms later): its reads had finished before any commit
        landed. Continuous readers make the overlap certain, and the test now
        fails against that break (module record §2).
        """
        turns_count = 24
        async with slow_analysis_api() as api:
            headers = await actor(api, "race@salience.example.com")
            person = await make_person(api, headers, "Race")
            _, turns = await conversation_at(
                api,
                headers,
                person["id"],
                "Race",
                [
                    ("SUBJECT", f"I feel trapped and exhausted, turn {i}.", ist(20, 12, i))
                    for i in range(turns_count)
                ],
            )
            committing = asyncio.Event()
            done = asyncio.Event()
            readings: list[tuple[bool, dict[str, Any]]] = []

            async def analyse_all() -> None:
                committing.set()
                try:
                    for start in range(0, turns_count, 3):
                        responses = await asyncio.gather(
                            *(
                                api.post(f"/messages/{t['id']}:analyze", headers=headers)
                                for t in turns[start : start + 3]
                            )
                        )
                        assert all(r.status_code == 201 for r in responses)
                finally:
                    done.set()

            async def reader() -> None:
                await committing.wait()
                while not done.is_set():
                    body = await overview(api, headers, **SEPTEMBER, tz="Asia/Kolkata")
                    readings.append((not done.is_set(), body))

            await asyncio.gather(analyse_all(), reader(), reader())
            final = await overview(api, headers, **SEPTEMBER, tz="Asia/Kolkata")

        for _, body in readings:
            assert_consistent(body)
        during = [body for in_flight, body in readings if in_flight]
        partway = {b["kpis"]["analysed"] for b in during} & set(range(1, turns_count))
        # The race happened: many readings, at many points part-way up.
        assert len(during) >= 10, len(during)
        assert len(partway) >= 4, partway
        assert final["kpis"]["analysed"] == turns_count


# ---------------------------------------------------------------- the tunable --
class TestTheLongestRange:
    """``ANALYTICS_MAX_RANGE_DAYS`` verified by changing it (START-HERE §6)."""

    async def _status(self, max_days: int, days: int) -> int:
        settings = get_settings().model_copy(update={"ANALYTICS_MAX_RANGE_DAYS": max_days})
        app = create_app(settings)
        app.dependency_overrides[get_settings] = lambda: settings
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver/api/v1") as api:
            headers = await actor(api, f"tunable-{max_days}-{days}@salience.example.com")
            end = date(2026, 9, 30)
            response = await api.get(
                "/analytics/overview",
                params={"from": (end - timedelta(days=days - 1)).isoformat(), "to": end},
                headers=headers,
            )
        return response.status_code

    async def test_ten_days_refuses_eleven(self) -> None:
        assert await self._status(10, 10) == 200
        assert await self._status(10, 11) == 422

    async def test_the_default_allows_two_years(self) -> None:
        assert await self._status(731, 731) == 200
        assert await self._status(731, 732) == 422


class TestTheThreshold:
    async def test_a_high_rating_exactly_at_the_threshold_counts(self, api: AsyncClient) -> None:
        """NUMERIC(3,2) 0.70 against NUMERIC(5,4) 0.7000: equal, not missed by float error."""
        f = await build(api)
        _, (turn,) = await conversation_at(
            api, f.owner, f.p2["id"], "Edge", [("SUBJECT", "On the line.", ist(14, 9))]
        )
        await rate(turn["id"], "High", 0.70, "Fear", versions=f.versions)

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        assert body["kpis"]["high_risk"] == 3

    async def test_the_threshold_is_the_callers_own(self, api: AsyncClient) -> None:
        f = await build(api)
        async with get_sessionmaker()() as db:
            await db.execute(
                text("UPDATE user_settings SET high_risk_threshold = :t"), {"t": Decimal("0.55")}
            )
            await db.commit()

        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")

        # Now S1 turn 4 (High, 0.60) counts as well.
        assert body["kpis"]["high_risk_threshold"] == pytest.approx(0.55)
        assert body["kpis"]["high_risk"] == 3


# --------------------------------------------- review and direction (M6 review) --
async def note(api: AsyncClient, headers: dict[str, str], turn_id: str, body: str) -> str:
    response = await api.post(f"/messages/{turn_id}/notes", json={"body": body}, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


class TestWhoNeedsAttention:
    """A high-risk turn is reviewed once it carries a live note; until then it waits."""

    async def test_a_note_takes_a_turn_off_the_list_and_deleting_it_puts_it_back(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)
        # High at the threshold: S1 turn 3 (10 Sept) and S2 turn 1 (12 Sept), both P1.
        # S1 turn 4 is High at 0.60, under the threshold, and is never on the list.
        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        assert body["kpis"]["unreviewed_high_risk"] == 2
        assert body["people_awaiting_review"] == 1
        (item,) = body["attention"]
        assert (item["person_code"], item["unreviewed"]) == (f.p1["code"], 2)
        assert item["latest"]["message_id"] == f.t2[0]["id"]  # the most recent
        assert item["latest"]["session_title"] == "S2"
        assert item["latest"]["reviewed"] is False

        # A Reviewer reads it and writes a note: it is reviewed.
        await note(api, f.reviewer, f.t2[0]["id"], "Spoke to the counsellor; follow-up booked.")
        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        (item,) = body["attention"]
        assert item["unreviewed"] == 1
        assert item["latest"]["message_id"] == f.t1[2]["id"]

        # The last one reviewed: nobody is waiting.
        last = await note(api, f.owner, f.t1[2]["id"], "Seen.")
        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        assert body["attention"] == []
        assert (body["kpis"]["unreviewed_high_risk"], body["people_awaiting_review"]) == (0, 0)

        # A deleted note is no review.
        deleted = await api.delete(f"/notes/{last}", headers=f.owner)
        assert deleted.status_code == 204, deleted.text
        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        (item,) = body["attention"]
        assert item["latest"]["message_id"] == f.t1[2]["id"]

    async def test_the_subject_read_quotes_the_latest_note(self, api: AsyncClient) -> None:
        f = await build(api)
        await note(api, f.owner, f.t2[0]["id"], "First look.")
        await note(api, f.reviewer, f.t2[0]["id"], "Agree it is urgent.")

        response = await api.get(
            f"/analytics/persons/{f.p1['id']}",
            params={**SEPTEMBER, "tz": "Asia/Kolkata"},
            headers=f.owner,
        )
        assert response.status_code == 200, response.text
        flagged = response.json()["flagged"]
        # Newest first: S2 turn 1 (12 Sept), then S1 turn 3 (10 Sept).
        assert [x["message_id"] for x in flagged] == [f.t2[0]["id"], f.t1[2]["id"]]
        reviewed, waiting = flagged
        assert (reviewed["reviewed"], reviewed["note_count"]) == (True, 2)
        assert reviewed["latest_note"]["excerpt"] == "Agree it is urgent."
        assert reviewed["latest_note"]["author_name"].startswith("reviewer-")
        assert (waiting["reviewed"], waiting["latest_note"]) == (False, None)
        rows = by(response.json()["sessions"], "title")
        assert (rows["S1"]["unreviewed_high_risk"], rows["S2"]["unreviewed_high_risk"]) == (1, 0)

    async def test_the_list_is_the_callers_scope(self, api: AsyncClient) -> None:
        f = await build(api)

        second = await overview(api, f.second, **SEPTEMBER, tz="Asia/Kolkata")
        reviewer = await overview(api, f.reviewer, **SEPTEMBER, tz="Asia/Kolkata")

        assert second["attention"] == []
        assert second["kpis"]["unreviewed_high_risk"] == 0
        assert f.p1["code"] in [a["person_code"] for a in reviewer["attention"]]


class TestWhichWayRiskIsGoing:
    """The latest conversation's highest level against the one before it."""

    async def test_steady_falling_and_rising_across_the_whole_history(
        self, api: AsyncClient
    ) -> None:
        f = await build(api)

        async def person_direction(person: dict[str, Any], **params: str) -> str | None:
            response = await api.get(
                f"/analytics/persons/{person['id']}",
                params={**params, "tz": "Asia/Kolkata"},
                headers=f.owner,
            )
            assert response.status_code == 200, response.text
            value = response.json()["direction"]
            return None if value is None else str(value)

        # P1: S1 peaked High (10 Sept), S2 peaked High (12 Sept). P2: one conversation.
        assert await person_direction(f.p1, **SEPTEMBER) == "steady"
        assert await person_direction(f.p2, **SEPTEMBER) is None

        # P1 again on 20 Sept, rated Low only: falling.
        _, t4 = await conversation_at(
            api, f.owner, f.p1["id"], "S4", [("SUBJECT", "A quiet week.", ist(20, 9))]
        )
        await rate(t4[0]["id"], "Low", 0.9, "Neutral", versions=f.versions)
        assert await person_direction(f.p1, **SEPTEMBER) == "falling"

        # P2 again on 21 Sept, rated High: rising from S3's Medium.
        _, t5 = await conversation_at(
            api, f.owner, f.p2["id"], "S5", [("SUBJECT", "It is worse.", ist(21, 22))]
        )
        await rate(t5[0]["id"], "High", 0.9, "Despair", versions=f.versions)
        assert await person_direction(f.p2, **SEPTEMBER) == "rising"
        body = await overview(api, f.owner, **SEPTEMBER, tz="Asia/Kolkata")
        assert body["people_rising"] == 1
        # M8: the card names who; P1 is falling and is not among them.
        assert body["rising"] == [
            {
                "person_id": f.p2["id"],
                "person_code": f.p2["code"],
                "latest_peak": "High",
                "previous_peak": "Medium",
            }
        ]
        # Another Researcher sees no one rising: the names are under the scope.
        stranger = await actor(api, "rising-stranger@salience.example.com")
        other = await overview(api, stranger, **SEPTEMBER, tz="Asia/Kolkata")
        assert (other["people_rising"], other["rising"]) == (0, [])

        # A range holding only the last conversation still compares it with the
        # one before: "compared with last time" means last time.
        late = {"from": "2026-09-21", "to": "2026-09-30"}
        assert await person_direction(f.p2, **late) == "rising"
        body = await overview(api, f.owner, **late, tz="Asia/Kolkata")
        (item,) = body["attention"]
        assert (item["person_code"], item["direction"]) == (f.p2["code"], "rising")
