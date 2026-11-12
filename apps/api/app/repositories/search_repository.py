"""Search (M8, ADR-076): one statement per read, over ``v_message_analysis``.

**Words.** ``websearch_to_tsquery('english', …)`` reads the text the way a
search box is read — words, "quoted phrases", ``or``, ``-excluded`` — and
matches it against ``messages.content_tsv`` through its GIN index. A fragment
of three characters or more also matches inside words (``ILIKE``, through the
trigram index), so "rapp" finds "trapped"; such a match ranks after every
whole-word match.

**Facets** are ``AND``-ed; the values within one facet are ``OR``-ed. Each is a
constant fragment with bound parameters: only constants are ever joined into
the statement, as in ``analytics_repository``.

**The scope** is a ``WHERE`` clause on the view's ``owner_id`` (backend
invariant 16), written in or left out — never ``owner_id = :x OR :x IS NULL``,
which measured 77 ms against 1.5 ms on 99,000 messages because the planner
cannot use the text indexes under it (module record §2).

**One statement.** The matches are counted and the page is taken from the
same CTE, so the total and the page can never disagree, and a page past the
end still knows the total. Only the page's rows are joined to their notes,
tags and names, and only they are marked up by ``ts_headline``.
"""

# S608: the statements are composed from constant fragments only; every value a
# caller supplies travels as a bound parameter.
# ruff: noqa: S608

from __future__ import annotations

import json
import uuid
from typing import Any, Final

from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import SEARCH_MATCH_CLOSE as MATCH_CLOSE
from app.core.constants import SEARCH_MATCH_OPEN as MATCH_OPEN
from app.core.enums import ReviewState, SearchSort
from app.repositories.protocols import (
    ConversationHitRow,
    MessageHitRow,
    MessageSearchCriteria,
    NoteAuthorRow,
    PersonHitRow,
    QuickSearchRows,
    SearchFacetRows,
    TagFacetRow,
)

_HITS_ADAPTER = TypeAdapter(tuple[MessageHitRow, ...])
_PEOPLE_ADAPTER = TypeAdapter(tuple[PersonHitRow, ...])
_CONVERSATIONS_ADAPTER = TypeAdapter(tuple[ConversationHitRow, ...])
_AUTHORS_ADAPTER = TypeAdapter(tuple[NoteAuthorRow, ...])
_TAGS_ADAPTER = TypeAdapter(tuple[TagFacetRow, ...])

#: ``ts_headline`` over the whole message, every match marked (the snippet's
#: window is cut in ``search_snippet``). The marks are stripped from the text
#: first, so a mark in the result is always PostgreSQL's.
_HEADLINE_OPTIONS: Final[str] = f"HighlightAll=true, StartSel={MATCH_OPEN}, StopSel={MATCH_CLOSE}"

_LIVE_NOTE: Final[str] = (
    "SELECT 1 FROM reviewer_notes AS n WHERE n.message_id = v.message_id AND n.deleted_at IS NULL"
)

_SCOPE: Final[str] = " AND v.owner_id = :owner_id"
_WORDS: Final[str] = " AND v.content_tsv @@ query.q"
_WORDS_OR_PARTIAL: Final[str] = (
    " AND (v.content_tsv @@ query.q OR v.content ILIKE :pattern ESCAPE '\\')"
)
_RISK: Final[str] = " AND v.risk_level = ANY(CAST(CAST(:risk AS text[]) AS risk_level[]))"
_EMOTION: Final[str] = " AND v.primary_emotion = ANY(CAST(:emotion AS text[]))"
_UNCERTAIN: Final[str] = " AND v.risk_confidence < :threshold"
_AWAITING: Final[str] = (
    f" AND v.risk_level = 'High' AND v.risk_confidence >= :threshold AND NOT EXISTS ({_LIVE_NOTE})"
)
_REVIEWED: Final[str] = f" AND EXISTS ({_LIVE_NOTE})"
_AUTHORS: Final[str] = f" AND EXISTS ({_LIVE_NOTE} AND n.author_id = ANY(CAST(:authors AS uuid[])))"
_TAGS: Final[str] = (
    " AND EXISTS (SELECT 1 FROM message_tags AS mt JOIN tags AS t ON t.id = mt.tag_id"
    " WHERE mt.message_id = v.message_id"
    " AND t.name = ANY(CAST(CAST(:tags AS text[]) AS citext[])))"
)
_FROM: Final[str] = " AND v.sent_at >= :start"
_UNTIL: Final[str] = " AND v.sent_at < :end"

_RANKED: Final[str] = "ts_rank_cd(v.content_tsv, query.q)"
_UNRANKED: Final[str] = "0.0"

_ORDER: Final[dict[SearchSort, str]] = {
    SearchSort.RELEVANCE: "h.rank DESC, h.sent_at DESC, h.message_id DESC",
    SearchSort.NEWEST: "h.sent_at DESC, h.message_id DESC",
    SearchSort.OLDEST: "h.sent_at ASC, h.message_id ASC",
}

#: The matches, then one page of them in order with their position.
_HITS: Final[str] = """
query AS (SELECT websearch_to_tsquery('english', CAST(:q AS text)) AS q),
hits AS (
    SELECT v.message_id, v.session_id, v.person_id, v.sequence_no, v.speaker, v.sent_at,
           v.risk_level, v.risk_confidence, v.primary_emotion, v.emotion_confidence,
           __RANK__ AS rank
    FROM v_message_analysis AS v CROSS JOIN query
    WHERE TRUE__WHERE__
),
page AS (
    SELECT h.*, row_number() OVER (ORDER BY __ORDER__) AS position
    FROM hits AS h
    ORDER BY __ORDER__
    LIMIT CAST(:limit AS integer) OFFSET CAST(:offset AS integer)
),
page_rows AS (
    SELECT pg.position, pg.message_id, pg.session_id, pg.person_id,
           p.code AS person_code, cs.title AS session_title, pg.sequence_no,
           pg.speaker::text AS speaker, pg.sent_at,
           __HEADLINE__ AS headline,
           pg.risk_level::text AS risk_level, pg.risk_confidence,
           pg.primary_emotion, pg.emotion_confidence,
           (SELECT count(*) FROM reviewer_notes AS n
            WHERE n.message_id = pg.message_id AND n.deleted_at IS NULL) AS note_count,
           (SELECT coalesce(json_agg(json_build_object('name', x.name, 'color', x.color)
                                     ORDER BY x.name), '[]'::json)
            FROM (
                SELECT DISTINCT ON (t.name) t.name::text AS name, t.color::text AS color
                FROM message_tags AS mt JOIN tags AS t ON t.id = mt.tag_id
                WHERE mt.message_id = pg.message_id
                ORDER BY t.name, (t.owner_id = :caller_id) DESC, t.created_at
            ) AS x) AS tags
    FROM page AS pg
    CROSS JOIN query
    JOIN messages AS m ON m.id = pg.message_id
    JOIN conversation_sessions AS cs ON cs.id = pg.session_id
    JOIN persons AS p ON p.id = pg.person_id
)"""

_HEADLINE: Final[str] = (
    "ts_headline('english', translate(m.content, :marks, ''), query.q, :headline_options)"
)
_PLAIN: Final[str] = "m.content"

_PAGE_COLUMNS: Final[str] = """
    (SELECT count(*) FROM hits) AS total,
    (SELECT coalesce(json_agg(row_to_json(r) ORDER BY r.position), '[]'::json)
     FROM page_rows AS r) AS items"""

_MESSAGES: Final[str] = f"WITH {_HITS}\nSELECT {_PAGE_COLUMNS}"

#: The palette: the closest people and the latest conversations by name, and
#: the page above, in one statement.
_QUICK: Final[str] = f"""
WITH {_HITS},
people AS (
    SELECT p.id, p.code, p.description
    FROM persons AS p
    WHERE p.deleted_at IS NULL__PEOPLE_SCOPE__
      AND (p.code ILIKE :pattern ESCAPE '\\' OR p.description ILIKE :pattern ESCAPE '\\')
    ORDER BY lower(p.code) = lower(CAST(:q AS text)) DESC,
             p.code ILIKE :prefix ESCAPE '\\' DESC, p.code, p.id
    LIMIT CAST(:limit AS integer)
),
conversations AS (
    SELECT cs.id, cs.person_id, p.code AS person_code, cs.title, cs.started_at
    FROM conversation_sessions AS cs
    JOIN persons AS p ON p.id = cs.person_id AND p.deleted_at IS NULL
    WHERE cs.deleted_at IS NULL__PEOPLE_SCOPE__
      AND cs.title ILIKE :pattern ESCAPE '\\'
    ORDER BY cs.started_at DESC, cs.id DESC
    LIMIT CAST(:limit AS integer)
)
SELECT {_PAGE_COLUMNS},
    (SELECT coalesce(json_agg(row_to_json(x)), '[]'::json) FROM people AS x) AS people,
    (SELECT coalesce(json_agg(row_to_json(x)), '[]'::json) FROM conversations AS x)
        AS conversations"""

_PEOPLE_SCOPE: Final[str] = " AND p.owner_id = :owner_id"

#: Who wrote notes, and which tags are on, the messages the caller can read.
#: Driven from the notes and the tags, which are few, never from the messages.
_FACETS: Final[str] = """
WITH authors AS (
    SELECT n.author_id AS id, count(DISTINCT n.message_id) AS messages
    FROM reviewer_notes AS n
    JOIN messages AS m ON m.id = n.message_id AND m.deleted_at IS NULL
    JOIN conversation_sessions AS cs ON cs.id = m.session_id AND cs.deleted_at IS NULL
    JOIN persons AS p ON p.id = cs.person_id AND p.deleted_at IS NULL__PEOPLE_SCOPE__
    WHERE n.deleted_at IS NULL
    GROUP BY n.author_id
),
tag_names AS (
    SELECT t.name::text AS name,
           (array_agg(t.color::text ORDER BY (t.owner_id = :caller_id) DESC, t.created_at))[1]
               AS color,
           count(DISTINCT mt.message_id) AS messages
    FROM message_tags AS mt
    JOIN tags AS t ON t.id = mt.tag_id
    JOIN messages AS m ON m.id = mt.message_id AND m.deleted_at IS NULL
    JOIN conversation_sessions AS cs ON cs.id = m.session_id AND cs.deleted_at IS NULL
    JOIN persons AS p ON p.id = cs.person_id AND p.deleted_at IS NULL__PEOPLE_SCOPE__
    GROUP BY t.name
)
SELECT
    (SELECT coalesce(json_agg(json_build_object(
                'id', a.id, 'full_name', u.full_name, 'role', u.role, 'messages', a.messages)
            ORDER BY u.full_name, a.id), '[]'::json)
     FROM authors AS a JOIN users AS u ON u.id = a.id) AS authors,
    (SELECT coalesce(json_agg(row_to_json(x) ORDER BY x.name), '[]'::json)
     FROM tag_names AS x) AS tags"""


def escape_like(value: str) -> str:
    """Neutralise LIKE metacharacters in user input."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _document(value: Any) -> Any:
    """asyncpg hands ``json`` back as text; anything else is already a value."""
    return json.loads(value) if isinstance(value, str) else value


def _where(criteria: MessageSearchCriteria) -> str:
    """The constant fragments this search needs, in a fixed order."""
    where = ""
    if criteria.owner_id is not None:
        where += _SCOPE
    if criteria.text is not None:
        where += _WORDS_OR_PARTIAL if criteria.partial else _WORDS
    if criteria.risk:
        where += _RISK
    if criteria.emotion:
        where += _EMOTION
    if criteria.uncertain:
        where += _UNCERTAIN
    if criteria.review is ReviewState.AWAITING:
        where += _AWAITING
    elif criteria.review is ReviewState.REVIEWED:
        where += _REVIEWED
    if criteria.authors:
        where += _AUTHORS
    if criteria.tags:
        where += _TAGS
    if criteria.start is not None:
        where += _FROM
    if criteria.end is not None:
        where += _UNTIL
    return where


def _compose(template: str, criteria: MessageSearchCriteria) -> str:
    """Join constant fragments into one statement. Only constants are ever joined."""
    ranked = criteria.text is not None
    sort = criteria.sort if ranked or criteria.sort is not SearchSort.RELEVANCE else None
    order = _ORDER[sort or SearchSort.NEWEST]
    return (
        template.replace("__WHERE__", _where(criteria))
        .replace("__RANK__", _RANKED if ranked else _UNRANKED)
        .replace("__ORDER__", order)
        .replace("__HEADLINE__", _HEADLINE if ranked else _PLAIN)
        .replace("__PEOPLE_SCOPE__", _PEOPLE_SCOPE if criteria.owner_id is not None else "")
    )


def _parameters(criteria: MessageSearchCriteria, *, offset: int, limit: int) -> dict[str, Any]:
    """Every parameter the fragments name; unused ones are left out of the statement."""
    parameters: dict[str, Any] = {
        "q": criteria.text,
        "caller_id": criteria.caller_id,
        "offset": offset,
        "limit": limit,
    }
    if criteria.text is not None:
        parameters |= {"marks": MATCH_OPEN + MATCH_CLOSE, "headline_options": _HEADLINE_OPTIONS}
        if criteria.partial:
            parameters["pattern"] = f"%{escape_like(criteria.text)}%"
    if criteria.owner_id is not None:
        parameters["owner_id"] = criteria.owner_id
    if criteria.risk:
        parameters["risk"] = list(criteria.risk)
    if criteria.emotion:
        parameters["emotion"] = list(criteria.emotion)
    if criteria.uncertain or criteria.review is ReviewState.AWAITING:
        parameters["threshold"] = criteria.threshold
    if criteria.authors:
        parameters["authors"] = list(criteria.authors)
    if criteria.tags:
        parameters["tags"] = list(criteria.tags)
    if criteria.start is not None:
        parameters["start"] = criteria.start
    if criteria.end is not None:
        parameters["end"] = criteria.end
    return parameters


class SearchRepository:
    """Read-only. Every method is one statement."""

    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def messages(
        self, criteria: MessageSearchCriteria, *, offset: int, limit: int
    ) -> tuple[list[MessageHitRow], int]:
        statement = text(_compose(_MESSAGES, criteria))
        row = (
            await self._db.execute(statement, _parameters(criteria, offset=offset, limit=limit))
        ).one()
        return list(_HITS_ADAPTER.validate_python(_document(row.items))), int(row.total)

    async def quick(self, criteria: MessageSearchCriteria, *, limit: int) -> QuickSearchRows:
        """``criteria.text`` is required: the palette searches names and words together."""
        if criteria.text is None:
            raise ValueError("a quick search needs text")
        parameters = _parameters(criteria, offset=0, limit=limit) | {
            "pattern": f"%{escape_like(criteria.text)}%",
            "prefix": f"{escape_like(criteria.text)}%",
        }
        row = (await self._db.execute(text(_compose(_QUICK, criteria)), parameters)).one()
        return QuickSearchRows(
            people=_PEOPLE_ADAPTER.validate_python(_document(row.people)),
            conversations=_CONVERSATIONS_ADAPTER.validate_python(_document(row.conversations)),
            messages=_HITS_ADAPTER.validate_python(_document(row.items)),
            message_total=int(row.total),
        )

    async def facets(self, *, owner_id: uuid.UUID | None, caller_id: uuid.UUID) -> SearchFacetRows:
        statement = _FACETS.replace(
            "__PEOPLE_SCOPE__", " AND p.owner_id = :owner_id" if owner_id is not None else ""
        )
        parameters: dict[str, Any] = {"caller_id": caller_id}
        if owner_id is not None:
            parameters["owner_id"] = owner_id
        row = (await self._db.execute(text(statement), parameters)).one()
        return SearchFacetRows(
            authors=_AUTHORS_ADAPTER.validate_python(_document(row.authors)),
            tags=_TAGS_ADAPTER.validate_python(_document(row.tags)),
        )
