"""The text a report prints (M7, ADR-068) — one statement per report.

The figures in a report come from ``AnalyticsService`` and are never computed
here (ADR-054, ADR-056). What this reader adds is what the analytics reads leave
out on purpose, because a page needs excerpts and a document needs the whole:

* every live message of a conversation, whole, in reading order;
* for a person, each high-risk message the analytics read flagged, with the
  messages either side of it;
* each message's latest completed analysis — the one the figures counted,
  because both read ``v_message_analysis`` (ADR-053) — with the words its
  explanation rested on;
* every live reviewer note, and every applied tag;
* the model versions behind the ratings, for the cover (§10).

**One statement each**, as a row of JSON documents, for the reason the
analytics reads are (ADR-054): on Neon a statement is two round trips. The
generator runs both this and the analytics read in one REPEATABLE READ
transaction, so the log and the figures describe the same moment.

**The read scope is a WHERE clause** on the view, from
``ConversationAccessPolicy.read_scope``, exactly as in the analytics reads.
"""

# Every fragment joined below is a module constant; every value a caller
# supplies travels as a bound parameter.
# ruff: noqa: S608

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Final

from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.protocols import (
    ConversationContent,
    FlaggedContext,
    ModelUseRow,
    PersonContent,
    ReportMessageRow,
    ReportNoteRow,
    ReportTokenRow,
)

_SCOPE = "(CAST(:owner_id AS uuid) IS NULL OR v.owner_id = CAST(:owner_id AS uuid))"

#: The view's columns a message needs, with the conversation's title.
_COLUMNS = """
    v.message_id, v.session_id, s.title AS session_title, v.sequence_no,
    v.speaker::text AS speaker, v.sent_at, v.content, v.prediction_id,
    v.risk_level::text AS risk_level, v.risk_confidence, v.primary_emotion,
    v.emotion_confidence"""

#: Which model versions rated the rows of ``rated``, and how many each.
_MODELS = """
models AS (
    SELECT d.name || ' ' || d.version AS distress,
           e.name || ' ' || e.version AS emotion,
           x.name || ' ' || x.version AS explainability,
           count(*) AS messages
    FROM rated AS r
    JOIN predictions AS p ON p.id = r.prediction_id
    JOIN model_versions AS d ON d.id = p.distress_model_version_id
    JOIN model_versions AS e ON e.id = p.emotion_model_version_id
    JOIN model_versions AS x ON x.id = p.explainability_model_version_id
    GROUP BY 1, 2, 3
)"""

_MODELS_JSON = """COALESCE((
        SELECT json_agg(json_build_object(
                   'distress', distress, 'emotion', emotion,
                   'explainability', explainability, 'messages', messages
               ) ORDER BY messages DESC, distress, emotion, explainability)
        FROM models
    ), '[]'::json)"""


def _message_json(alias: str) -> str:
    """One message as a JSON document: the message, its analysis, its annotations.

    ``alias`` names any relation with ``_COLUMNS``. Only ever called with a
    constant from this module.
    """
    return """
json_build_object(
    'message_id', @@.message_id,
    'session_id', @@.session_id,
    'session_title', @@.session_title,
    'sequence_no', @@.sequence_no,
    'speaker', @@.speaker,
    'sent_at', @@.sent_at,
    'content', @@.content,
    'risk_level', @@.risk_level,
    'risk_confidence', @@.risk_confidence,
    'primary_emotion', @@.primary_emotion,
    'emotion_confidence', @@.emotion_confidence,
    'tokens', COALESCE((
        SELECT json_agg(json_build_object('word', t.word, 'type', t.type) ORDER BY t.position)
        FROM explanation_tokens AS t
        WHERE t.prediction_id = @@.prediction_id
    ), '[]'::json),
    'notes', COALESCE((
        SELECT json_agg(json_build_object(
                   'author_name', u.full_name,
                   'created_at', n.created_at,
                   'edited', n.edited_at IS NOT NULL,
                   'body', n.body
               ) ORDER BY n.created_at, n.id)
        FROM reviewer_notes AS n
        JOIN users AS u ON u.id = n.author_id
        WHERE n.message_id = @@.message_id AND n.deleted_at IS NULL
    ), '[]'::json),
    'tags', COALESCE((
        SELECT json_agg(g.name::text ORDER BY mt.created_at, g.name)
        FROM message_tags AS mt
        JOIN tags AS g ON g.id = mt.tag_id
        WHERE mt.message_id = @@.message_id
    ), '[]'::json)
)""".replace("@@", alias)


CONVERSATION: Final = f"""
WITH log AS MATERIALIZED (
    SELECT {_COLUMNS}
    FROM v_message_analysis AS v
    JOIN conversation_sessions AS s ON s.id = v.session_id
    WHERE v.session_id = CAST(:session_id AS uuid) AND {_SCOPE}
),
rated AS (SELECT prediction_id FROM log WHERE prediction_id IS NOT NULL),
{_MODELS}
SELECT
    COALESCE((SELECT json_agg({_message_json("m")} ORDER BY m.sequence_no) FROM log AS m),
             '[]'::json) AS messages,
    {_MODELS_JSON} AS models
"""

PERSON: Final = f"""
WITH anchors AS MATERIALIZED (
    SELECT {_COLUMNS}
    FROM v_message_analysis AS v
    JOIN conversation_sessions AS s ON s.id = v.session_id
    WHERE v.message_id = ANY(CAST(:message_ids AS uuid[]))
      AND v.person_id = CAST(:person_id AS uuid) AND {_SCOPE}
),
context AS (
    SELECT a.message_id AS anchor_id, 'before' AS side, c.*
    FROM anchors AS a
    CROSS JOIN LATERAL (
        SELECT {_COLUMNS}
        FROM v_message_analysis AS v
        JOIN conversation_sessions AS s ON s.id = v.session_id
        WHERE v.session_id = a.session_id AND v.sequence_no < a.sequence_no
        ORDER BY v.sequence_no DESC
        LIMIT CAST(:context AS integer)
    ) AS c
    UNION ALL
    SELECT a.message_id AS anchor_id, 'after' AS side, c.*
    FROM anchors AS a
    CROSS JOIN LATERAL (
        SELECT {_COLUMNS}
        FROM v_message_analysis AS v
        JOIN conversation_sessions AS s ON s.id = v.session_id
        WHERE v.session_id = a.session_id AND v.sequence_no > a.sequence_no
        ORDER BY v.sequence_no
        LIMIT CAST(:context AS integer)
    ) AS c
),
rated AS (
    SELECT v.prediction_id
    FROM v_message_analysis AS v
    WHERE v.person_id = CAST(:person_id AS uuid) AND {_SCOPE}
      AND v.prediction_id IS NOT NULL
      AND v.sent_at >= CAST(:start AS timestamptz) AND v.sent_at < CAST(:end AS timestamptz)
),
{_MODELS}
SELECT
    COALESCE((
        SELECT json_agg(json_build_object(
                   'message', {_message_json("m")},
                   'before', COALESCE((
                       SELECT json_agg({_message_json("b")} ORDER BY b.sequence_no)
                       FROM context AS b WHERE b.anchor_id = m.message_id AND b.side = 'before'
                   ), '[]'::json),
                   'after', COALESCE((
                       SELECT json_agg({_message_json("f")} ORDER BY f.sequence_no)
                       FROM context AS f WHERE f.anchor_id = m.message_id AND f.side = 'after'
                   ), '[]'::json)
               ) ORDER BY m.sent_at, m.sequence_no)
        FROM anchors AS m
    ), '[]'::json) AS flagged,
    {_MODELS_JSON} AS models
"""


_DOCUMENTS: Final = TypeAdapter(list[dict[str, Any]])


def _document(value: Any) -> list[dict[str, Any]]:
    # asyncpg hands ``json`` back as text; a test double may hand back a list.
    return _DOCUMENTS.validate_python(json.loads(value) if isinstance(value, str) else value)


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _message(raw: dict[str, Any]) -> ReportMessageRow:
    return ReportMessageRow(
        message_id=uuid.UUID(raw["message_id"]),
        session_id=uuid.UUID(raw["session_id"]),
        session_title=raw["session_title"],
        sequence_no=int(raw["sequence_no"]),
        speaker=raw["speaker"],
        sent_at=datetime.fromisoformat(raw["sent_at"]),
        content=raw["content"],
        risk_level=raw["risk_level"],
        risk_confidence=_float(raw["risk_confidence"]),
        primary_emotion=raw["primary_emotion"],
        emotion_confidence=_float(raw["emotion_confidence"]),
        tokens=tuple(ReportTokenRow(word=t["word"], type=t["type"]) for t in raw["tokens"]),
        notes=tuple(
            ReportNoteRow(
                author_name=n["author_name"],
                created_at=datetime.fromisoformat(n["created_at"]),
                edited=bool(n["edited"]),
                body=n["body"],
            )
            for n in raw["notes"]
        ),
        tags=tuple(str(tag) for tag in raw["tags"]),
    )


def _models(value: Any) -> tuple[ModelUseRow, ...]:
    return tuple(
        ModelUseRow(
            distress=row["distress"],
            emotion=row["emotion"],
            explainability=row["explainability"],
            messages=int(row["messages"]),
        )
        for row in _document(value)
    )


class ReportContentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def conversation(
        self, session_id: uuid.UUID, *, owner_id: uuid.UUID | None
    ) -> ConversationContent:
        row = (
            await self.session.execute(
                text(CONVERSATION),
                {"session_id": str(session_id), "owner_id": _id(owner_id)},
            )
        ).one()
        return ConversationContent(
            messages=tuple(_message(raw) for raw in _document(row.messages)),
            models=_models(row.models),
        )

    async def person(
        self,
        person_id: uuid.UUID,
        *,
        owner_id: uuid.UUID | None,
        message_ids: Sequence[uuid.UUID],
        start: datetime,
        end: datetime,
        context: int,
    ) -> PersonContent:
        row = (
            await self.session.execute(
                text(PERSON),
                {
                    "person_id": str(person_id),
                    "owner_id": _id(owner_id),
                    "message_ids": [str(identifier) for identifier in message_ids],
                    "start": start,
                    "end": end,
                    "context": context,
                },
            )
        ).one()
        return PersonContent(
            flagged=tuple(
                FlaggedContext(
                    before=tuple(_message(raw) for raw in entry["before"]),
                    message=_message(entry["message"]),
                    after=tuple(_message(raw) for raw in entry["after"]),
                )
                for entry in _document(row.flagged)
            ),
            models=_models(row.models),
        )


def _id(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)
