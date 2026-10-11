"""Builders for the report's inputs: M6's figures and the content reader's rows.

The figures are the real response models, built from plain values, so a test
of the report reads exactly what ``AnalyticsService`` would hand it.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.ai.labels import EMOTIONS, RISK_LEVELS
from app.repositories.protocols import ReportMessageRow, ReportNoteRow, ReportTokenRow
from app.schemas.analytics import PersonAnalytics, SessionAnalytics

SESSION_ID = uuid.UUID("01a12b80-0000-7000-8000-000000000001")
PERSON_ID = uuid.UUID("01a12b80-0000-7000-8000-000000000002")
START = datetime(2026, 9, 21, 17, 10, tzinfo=UTC)  # 22:40 in Asia/Kolkata


def message(
    sequence_no: int,
    content: str,
    *,
    speaker: str = "SUBJECT",
    risk: str | None = None,
    risk_confidence: float = 0.9,
    emotion: str | None = None,
    emotion_confidence: float = 0.8,
    tokens: Sequence[tuple[str, str]] = (),
    notes: Sequence[str] = (),
    tags: Sequence[str] = (),
    session_id: uuid.UUID = SESSION_ID,
    title: str = "Escalation",
    message_id: uuid.UUID | None = None,
) -> ReportMessageRow:
    analysed = risk is not None
    return ReportMessageRow(
        message_id=message_id or uuid.uuid5(session_id, str(sequence_no)),
        session_id=session_id,
        session_title=title,
        sequence_no=sequence_no,
        speaker=speaker,
        sent_at=START + timedelta(minutes=3 * sequence_no),
        content=content,
        risk_level=risk,
        risk_confidence=risk_confidence if analysed else None,
        primary_emotion=(emotion or "Despair") if analysed else None,
        emotion_confidence=emotion_confidence if analysed else None,
        tokens=tuple(ReportTokenRow(word=w, type=t) for w, t in tokens),
        notes=tuple(
            ReportNoteRow(
                author_name="Ravi Reviewer",
                created_at=START + timedelta(days=1),
                edited=False,
                body=body,
            )
            for body in notes
        ),
        tags=tuple(tags),
    )


def _kpis(**overrides: Any) -> dict[str, Any]:
    kpis: dict[str, Any] = {
        "people": 1,
        "people_active": 1,
        "sessions_active": 1,
        "turns": 7,
        "subject_turns": 4,
        "analysed": 4,
        "awaiting": 0,
        "high_risk": 3,
        "high_risk_threshold": 0.7,
        "unreviewed_high_risk": 2,
        "risk": {"mean": 3.0, "sd": 0.0},
        "confidence": {"mean": 0.85, "sd": 0.1},
        "dominant_emotion": "Despair",
        "highest": None,
        "lowest": None,
    }
    kpis.update(overrides)
    return kpis


def _risk(counts: dict[str, int]) -> list[dict[str, Any]]:
    total = sum(counts.values())
    return [
        {
            "level": level,
            "count": counts.get(level, 0),
            "share": counts.get(level, 0) / total if total else 0.0,
        }
        for level in RISK_LEVELS
    ]


def _emotions(counts: dict[str, int]) -> list[dict[str, Any]]:
    total = sum(counts.values())
    return [
        {
            "emotion": e,
            "count": counts.get(e, 0),
            "share": counts.get(e, 0) / total if total else 0.0,
        }
        for e in EMOTIONS
    ]


def session_figures(
    rows: Sequence[ReportMessageRow],
    *,
    threshold: float = 0.7,
    summary: str = "All 4 of the person's messages were analysed.",
    reviewed: Sequence[int] = (),
) -> SessionAnalytics:
    """M6's conversation read, consistent with ``rows`` and ``threshold``."""
    analysed = [r for r in rows if r.risk_level is not None]
    flagged = [
        r for r in analysed if r.risk_level == "High" and (r.risk_confidence or 0) >= threshold
    ]
    emotions: dict[str, int] = {}
    for r in analysed:
        emotions[str(r.primary_emotion)] = emotions.get(str(r.primary_emotion), 0) + 1
    levels: dict[str, int] = {}
    for r in analysed:
        levels[str(r.risk_level)] = levels.get(str(r.risk_level), 0) + 1
    return SessionAnalytics.model_validate(
        {
            "session": {
                "id": SESSION_ID,
                "person_id": PERSON_ID,
                "person_code": "Demo B",
                "title": "Escalation",
                "status": "CLOSED",
                "channel": "CHAT",
                "started_at": START,
                "ended_at": START + timedelta(minutes=20),
                "duration_seconds": 1200,
                "first_turn_at": rows[0].sent_at if rows else None,
                "last_turn_at": rows[-1].sent_at if rows else None,
                "turn_span_seconds": 1080,
            },
            "kpis": _kpis(
                turns=len(rows),
                subject_turns=sum(1 for r in rows if r.speaker == "SUBJECT"),
                analysed=len(analysed),
                high_risk=len(flagged),
                high_risk_threshold=threshold,
                unreviewed_high_risk=sum(1 for r in flagged if r.sequence_no not in reviewed),
            ),
            "words_per_turn": {"mean": 8.0, "sd": 2.0},
            "risk_distribution": _risk(levels),
            "emotion_distribution": _emotions(emotions),
            "turns": [
                {
                    "message_id": r.message_id,
                    "sequence_no": r.sequence_no,
                    "sent_at": r.sent_at,
                    "risk_level": r.risk_level,
                    "risk_score": {"Low": 1, "Medium": 2, "High": 3}[str(r.risk_level)],
                    "risk_confidence": r.risk_confidence,
                    "primary_emotion": r.primary_emotion,
                    "emotion_confidence": r.emotion_confidence,
                }
                for r in analysed
            ],
            "transitions": [
                {"from_level": a, "to_level": b, "count": 0}
                for a in RISK_LEVELS
                for b in RISK_LEVELS
            ],
            "flagged": [
                {
                    "message_id": r.message_id,
                    "session_id": r.session_id,
                    "person_id": PERSON_ID,
                    "session_title": r.session_title,
                    "sequence_no": r.sequence_no,
                    "sent_at": r.sent_at,
                    "excerpt": r.content[:160],
                    "excerpt_truncated": False,
                    "risk_level": "High",
                    "primary_emotion": r.primary_emotion,
                    "note_count": 1 if r.sequence_no in reviewed else 0,
                    "reviewed": r.sequence_no in reviewed,
                    "latest_note": None,
                }
                for r in flagged
            ],
            "summary": summary,
        }
    )


def session_row(
    session_id: uuid.UUID, title: str, started: datetime, *, peak: str | None, high_risk: int
) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "person_id": PERSON_ID,
        "person_code": "Demo B",
        "title": title,
        "status": "CLOSED",
        "started_at": started,
        "last_activity_at": started + timedelta(minutes=20),
        "turns": 6,
        "subject_turns": 3,
        "analysed": 3 if peak else 0,
        "high_risk": high_risk,
        "unreviewed_high_risk": high_risk,
        "risk_mean": 2.0 if peak else None,
        "peak_risk": peak,
        "dominant_emotion": "Despair" if peak else None,
    }


def person_figures(
    *,
    sessions: Sequence[dict[str, Any]] = (),
    trend: Sequence[dict[str, Any]] = (),
    high_risk: int = 0,
    direction: str | None = "steady",
    granularity: str = "week",
    flagged_ids: Sequence[uuid.UUID] = (),
) -> PersonAnalytics:
    return PersonAnalytics.model_validate(
        {
            "person": {"id": PERSON_ID, "code": "Demo B"},
            "range": {
                "start_date": date(2026, 7, 14),
                "end_date": date(2026, 10, 11),
                "days": 90,
                "timezone": "Asia/Kolkata",
                "granularity": granularity,
                "max_days": 731,
            },
            "kpis": _kpis(sessions_active=len(sessions), high_risk=high_risk),
            "risk_distribution": _risk({}),
            "emotion_distribution": _emotions({"Despair": 2, "Neutral": 1}),
            "trend": list(trend),
            "activity": [],
            "transitions": [
                {"from_level": a, "to_level": b, "count": 1 if (a, b) == ("Medium", "High") else 0}
                for a in RISK_LEVELS
                for b in RISK_LEVELS
            ],
            "sessions": list(sessions),
            "flagged": [
                {
                    "message_id": identifier,
                    "session_id": SESSION_ID,
                    "person_id": PERSON_ID,
                    "session_title": "Escalation",
                    "sequence_no": 1,
                    "sent_at": START,
                    "excerpt": "",
                    "excerpt_truncated": False,
                    "risk_level": "High",
                    "primary_emotion": "Despair",
                    "note_count": 0,
                    "reviewed": False,
                    "latest_note": None,
                }
                for identifier in flagged_ids
            ],
            "direction": direction,
        }
    )


def trend_point(bucket: date, *, high: int, medium: int, low: int, counted: int) -> dict[str, Any]:
    analysed = high + medium + low
    return {
        "bucket": bucket,
        "turns": analysed,
        "analysed": analysed,
        "high_risk": counted,
        "risk_mean": None,
        "risk_moving_average": None,
        "risk": _risk({"High": high, "Medium": medium, "Low": low}),
        "confidence": {"mean": None, "sd": None},
        "confidence_moving_average": None,
        "emotions": _emotions({}),
    }
