"""The analytics engine's SQL (architecture §9, ADR-054).

**One statement per request.** On Neon a statement costs two round trips, about
0.2 s (ADR-042). A dashboard assembled from a dozen queries would spend more than
two seconds on the network before it computed anything, so each read here is a
single statement: a chain of common table expressions over
``v_message_analysis``, answered as one row of JSON documents. One statement is
also one snapshot, so every figure on a page describes the same moment — the
KPI cards can never disagree with the chart beside them, even while analyses are
committing (``tests/integration/test_analytics_flow.py`` races it).

**Why text, not the expression language.** The statement is assembled from the
named fragments below, each a constant that reads as the SQL it is. Only two
things vary between requests: which fragments are joined (all of them constants)
and the bound parameters. Nothing a caller sends is ever formatted into the SQL.

**The read scope is a WHERE clause.** ``owner_id`` comes from
``ConversationAccessPolicy.read_scope``; the subject or conversation a person
or session read addresses is found under that scope inside the same statement,
so a row the caller cannot read and a row that does not exist both come back as
nothing, and the service answers both with the same 404.

Every count of risk is over analysed turns: those whose latest COMPLETED
prediction exists (ADR-053). Activity counts every live turn.
"""

# S608 flags SQL built from strings. Every fragment joined below is a module
# constant, and every value a caller supplies travels as a bound parameter.
# ruff: noqa: S608

from __future__ import annotations

import json
import uuid
from datetime import datetime, time
from decimal import Decimal
from typing import Any, Final

from pydantic import TypeAdapter
from sqlalchemy import TextClause, text
from sqlalchemy.engine import Row
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.labels import EMOTIONS
from app.core.constants import (
    ANALYTICS_ATTENTION_LIMIT,
    ANALYTICS_EXCERPT_CHARS,
    ANALYTICS_FLAGGED_LIMIT,
    ANALYTICS_MOVING_AVERAGE_POINTS,
    ANALYTICS_SESSION_LIST_LIMIT,
)
from app.core.enums import SessionChannel, SessionStatus
from app.core.exceptions import ValidationFailedError
from app.repositories.protocols import (
    ActivityDayRow,
    AggregateRows,
    AnalyticsWindow,
    AttentionRow,
    FlaggedRow,
    KpiRow,
    OverviewRows,
    PersonRows,
    PersonTrendRow,
    RisingRow,
    SessionRows,
    SessionStatsRow,
    SpreadRow,
    TransitionRow,
    TrendBucketRow,
    TurnPointRow,
    TurnReferenceRow,
)

# ---------------------------------------------------------------- fragments --
#: The turns in scope. MATERIALIZED because every later fragment reads it, and
#: the view's per-turn lateral lookup should run once, not once per reader.
#: ``__WHERE__`` is replaced by one of the constant filters below.
_SCOPED = """
scoped AS MATERIALIZED (
    SELECT v.message_id, v.session_id, v.person_id, v.sequence_no,
           v.speaker::text AS speaker, v.sent_at,
           (v.sent_at AT TIME ZONE CAST(:tz AS text)) AS local_at,
           v.prediction_id, v.risk_level::text AS risk_level, v.risk_score,
           v.risk_confidence, v.primary_emotion, v.emotion_confidence
    FROM v_message_analysis AS v
    WHERE __WHERE__
)"""

_IN_WINDOW = "v.sent_at >= CAST(:start AS timestamptz) AND v.sent_at < CAST(:end AS timestamptz)"
_OWNED = " AND v.owner_id = CAST(:owner_id AS uuid)"

#: High risk is a High rating the model was at least as sure of as the
#: caller's threshold (ADR-056).
_IS_HIGH_RISK = "risk_level = 'High' AND risk_confidence >= CAST(:threshold AS numeric)"

#: The high-risk turns in scope, and whether anyone has reviewed each: a turn is
#: reviewed once it carries a live reviewer note (M6 review). The lateral count
#: reads ``ix_reviewer_notes_message_created``, one probe per flagged turn.
_FLAGGED = f"""
flagged AS (
    SELECT s.message_id, s.session_id, s.person_id, s.sequence_no, s.sent_at,
           s.risk_level, s.primary_emotion, nr.note_count, nr.latest_note_id
    FROM (SELECT * FROM scoped WHERE {_IS_HIGH_RISK}) AS s
    CROSS JOIN LATERAL (
        SELECT count(*) AS note_count,
               (array_agg(n.id ORDER BY n.created_at DESC, n.id DESC))[1] AS latest_note_id
        FROM reviewer_notes AS n
        WHERE n.message_id = s.message_id AND n.deleted_at IS NULL
    ) AS nr
),
flagged_rows AS (
    SELECT f.message_id, f.session_id, f.person_id, cs.title AS session_title,
           f.sequence_no, f.sent_at,
           rtrim(left(m.content, CAST(:excerpt AS integer))) AS excerpt,
           char_length(m.content) > CAST(:excerpt AS integer) AS excerpt_truncated,
           f.risk_level, f.primary_emotion, f.note_count,
           CASE WHEN n.id IS NULL THEN NULL ELSE json_build_object(
               'excerpt', rtrim(left(n.body, CAST(:excerpt AS integer))),
               'excerpt_truncated', char_length(n.body) > CAST(:excerpt AS integer),
               'author_name', u.full_name,
               'created_at', n.created_at
           ) END AS latest_note
    FROM flagged AS f
    JOIN messages AS m ON m.id = f.message_id
    JOIN conversation_sessions AS cs ON cs.id = f.session_id
    LEFT JOIN reviewer_notes AS n ON n.id = f.latest_note_id
    LEFT JOIN users AS u ON u.id = n.author_id
)"""

#: Whether a subject's risk is rising: the highest score of their latest
#: analysed conversation against the one before it. Over the subject's whole
#: history up to the range's end, not only the range, because "compared with
#: last time" means last time, however long ago. "Latest" is by when the
#: conversation started, the order the subject's timeline shows.
#:
#: Per subject, the two most recent conversations are found through
#: ``conversation_sessions (person_id, started_at DESC)``, and only those two are
#: scored. If the latest has no analysed turn yet, its peak is null and the
#: direction is unknown: the page says so rather than reach back past it.
#:
#: The first version grouped the subject's whole history through the view: on
#: 99,000 turns that cost 380 ms, and its row estimate pushed the statement over
#: PostgreSQL's JIT threshold, which then spent 3 s compiling it (module record
#: §2, ADR-061). ``__TREND_PEOPLE__`` names the subjects, every one already inside
#: the caller's scope.
_PERSON_TREND = """
trend_people AS (__TREND_PEOPLE__),
person_trend AS (
    SELECT tp.person_id,
           max(l.peak) FILTER (WHERE l.rn = 1) AS latest_peak,
           max(l.peak) FILTER (WHERE l.rn = 2) AS previous_peak
    FROM trend_people AS tp
    CROSS JOIN LATERAL (
        SELECT row_number() OVER (ORDER BY c.started_at DESC, c.id DESC) AS rn,
               (SELECT max(v.risk_score) FROM v_message_analysis AS v
                WHERE v.session_id = c.id AND v.prediction_id IS NOT NULL
                  AND v.sent_at < CAST(:end AS timestamptz)) AS peak
        FROM (
            SELECT cs.id, cs.started_at
            FROM conversation_sessions AS cs
            WHERE cs.person_id = tp.person_id AND cs.deleted_at IS NULL
              AND cs.started_at < CAST(:end AS timestamptz)
            ORDER BY cs.started_at DESC, cs.id DESC
            LIMIT 2
        ) AS c
    ) AS l
    GROUP BY tp.person_id
)"""

#: Conversations and subjects with a turn in scope. Grouped by conversation
#: first: ``count(DISTINCT …)`` over every turn sorts them all, which was about
#: a tenth of a year's dashboard at 10⁵ turns (module record §2).
_KPIS = f"""
active AS (
    SELECT count(*) AS sessions, count(DISTINCT person_id) AS people
    FROM (SELECT session_id, person_id FROM scoped GROUP BY session_id, person_id) AS per_session
),
kpis AS (
    SELECT count(*) AS turns,
           count(*) FILTER (WHERE speaker = 'SUBJECT') AS subject_turns,
           count(prediction_id) AS analysed,
           (SELECT sessions FROM active) AS sessions_active,
           (SELECT people FROM active) AS people_active,
           count(*) FILTER (WHERE {_IS_HIGH_RISK}) AS high_risk,
           (SELECT count(*) FROM flagged WHERE note_count = 0) AS unreviewed_high_risk,
           json_build_object('mean', avg(risk_score)::float8,
                             'sd', stddev_samp(risk_score)::float8) AS risk,
           json_build_object('mean', avg(risk_confidence)::float8,
                             'sd', stddev_samp(risk_confidence)::float8) AS confidence
    FROM scoped
)"""

_DISTRIBUTIONS = """
risk_counts AS (
    SELECT risk_level, count(*) AS n FROM scoped
    WHERE prediction_id IS NOT NULL GROUP BY risk_level
),
emotion_counts AS (
    SELECT primary_emotion, count(*) AS n FROM scoped
    WHERE prediction_id IS NOT NULL GROUP BY primary_emotion
)"""

#: Highest risk: the highest score, the one the model was surest of, the most
#: recent. Lowest: the lowest score, again the surest, the most recent. Every
#: tie is broken, so the same data always names the same turn.
_EXTREMES = """
highest AS (
    SELECT * FROM scoped WHERE prediction_id IS NOT NULL
    ORDER BY risk_score DESC, risk_confidence DESC, sent_at DESC, message_id DESC
    LIMIT 1
),
lowest AS (
    SELECT * FROM scoped WHERE prediction_id IS NOT NULL
    ORDER BY risk_score ASC, risk_confidence DESC, sent_at DESC, message_id DESC
    LIMIT 1
),
extremes AS (
    SELECT x.which, x.message_id, x.session_id, x.person_id,
           p.code AS person_code, cs.title AS session_title,
           x.sequence_no, x.sent_at,
           rtrim(left(m.content, CAST(:excerpt AS integer))) AS excerpt,
           char_length(m.content) > CAST(:excerpt AS integer) AS excerpt_truncated,
           x.risk_level, x.risk_confidence::float8 AS risk_confidence, x.primary_emotion
    FROM (
        SELECT 'highest' AS which, * FROM highest
        UNION ALL
        SELECT 'lowest' AS which, * FROM lowest
    ) AS x
    JOIN messages AS m ON m.id = x.message_id
    JOIN conversation_sessions AS cs ON cs.id = x.session_id
    JOIN persons AS p ON p.id = x.person_id
)"""

#: Consecutive analysed turns of one conversation, in reading order. A turn
#: that was not analysed is skipped, not counted as a break, and no transition
#: crosses from one conversation into another (ADR-056).
_TRANSITIONS = """
transitions AS (
    SELECT previous AS from_level, risk_level AS to_level, count(*) AS count
    FROM (
        SELECT risk_level,
               lag(risk_level) OVER (PARTITION BY session_id ORDER BY sequence_no) AS previous
        FROM scoped WHERE prediction_id IS NOT NULL
    ) AS steps
    WHERE previous IS NOT NULL
    GROUP BY previous, risk_level
)"""

#: Buckets come from the calendar, not from the data, so a week with no turns
#: is a gap in the line rather than a missing point. The moving average is over
#: the trailing buckets' means; ``avg`` skips the empty ones.
_TREND = f"""
buckets AS (
    SELECT CAST(b AS date) AS bucket
    FROM generate_series(
        date_trunc(CAST(:granularity AS text), CAST(:first_local AS timestamp)),
        date_trunc(CAST(:granularity AS text), CAST(:last_local AS timestamp)),
        CAST('1 ' || CAST(:granularity AS text) AS interval)
    ) AS b
),
by_bucket AS (
    SELECT CAST(date_trunc(CAST(:granularity AS text), local_at) AS date) AS bucket,
           count(*) AS turns,
           count(prediction_id) AS analysed,
           count(*) FILTER (WHERE {_IS_HIGH_RISK}) AS high_risk,
           avg(risk_score)::float8 AS risk_mean,
           count(*) FILTER (WHERE risk_level = 'High') AS high,
           count(*) FILTER (WHERE risk_level = 'Medium') AS medium,
           count(*) FILTER (WHERE risk_level = 'Low') AS low,
           avg(risk_confidence)::float8 AS confidence_mean,
           stddev_samp(risk_confidence)::float8 AS confidence_sd
    FROM scoped GROUP BY 1
),
emotion_by_bucket AS (
    SELECT bucket, json_object_agg(primary_emotion, n) AS emotions
    FROM (
        SELECT CAST(date_trunc(CAST(:granularity AS text), local_at) AS date) AS bucket,
               primary_emotion, count(*) AS n
        FROM scoped WHERE prediction_id IS NOT NULL GROUP BY 1, 2
    ) AS e
    GROUP BY bucket
),
trend AS (
    SELECT b.bucket,
           coalesce(t.turns, 0) AS turns,
           coalesce(t.analysed, 0) AS analysed,
           coalesce(t.high_risk, 0) AS high_risk,
           t.risk_mean,
           avg(t.risk_mean) OVER preceding_buckets AS risk_moving_average,
           json_build_object('High', coalesce(t.high, 0), 'Medium', coalesce(t.medium, 0),
                             'Low', coalesce(t.low, 0)) AS risk_counts,
           json_build_object('mean', t.confidence_mean, 'sd', t.confidence_sd) AS confidence,
           avg(t.confidence_mean) OVER preceding_buckets AS confidence_moving_average,
           coalesce(e.emotions, '{{}}'::json) AS emotion_counts
    FROM buckets AS b
    LEFT JOIN by_bucket AS t USING (bucket)
    LEFT JOIN emotion_by_bucket AS e USING (bucket)
    WINDOW preceding_buckets AS (
        ORDER BY b.bucket
        ROWS BETWEEN {ANALYTICS_MOVING_AVERAGE_POINTS - 1} PRECEDING AND CURRENT ROW
    )
)"""

_ACTIVITY = """
days AS (
    SELECT CAST(d AS date) AS day
    FROM generate_series(CAST(:first_local AS timestamp), CAST(:last_local AS timestamp),
                         interval '1 day') AS d
),
by_day AS (
    SELECT CAST(local_at AS date) AS day, count(*) AS turns FROM scoped GROUP BY 1
),
activity AS (
    SELECT d.day, coalesce(b.turns, 0) AS turns
    FROM days AS d LEFT JOIN by_day AS b USING (day)
)"""

#: Each conversation's figures, with its dominant emotion: the most frequent,
#: ties broken by the ADR-015 order (``:emotion_order``), as the service does.
_SESSION_ROWS = f"""
session_stats AS (
    SELECT session_id, person_id,
           count(*) AS turns,
           count(*) FILTER (WHERE speaker = 'SUBJECT') AS subject_turns,
           count(prediction_id) AS analysed,
           count(*) FILTER (WHERE {_IS_HIGH_RISK}) AS high_risk,
           avg(risk_score)::float8 AS risk_mean,
           max(risk_score) AS peak_score,
           max(sent_at) AS last_activity_at
    FROM scoped GROUP BY session_id, person_id
),
session_emotions AS (
    SELECT DISTINCT ON (session_id) session_id, primary_emotion
    FROM (
        SELECT session_id, primary_emotion, count(*) AS n
        FROM scoped WHERE prediction_id IS NOT NULL GROUP BY 1, 2
    ) AS e
    ORDER BY session_id, n DESC,
             array_position(CAST(:emotion_order AS text[]), primary_emotion)
),
session_unreviewed AS (
    SELECT session_id, count(*) AS unreviewed FROM flagged WHERE note_count = 0
    GROUP BY session_id
),
session_rows AS (
    SELECT st.session_id, st.person_id, p.code AS person_code, cs.title,
           cs.status::text AS status, cs.started_at, st.last_activity_at,
           st.turns, st.subject_turns, st.analysed, st.high_risk,
           coalesce(su.unreviewed, 0) AS unreviewed_high_risk, st.risk_mean,
           st.peak_score,
           se.primary_emotion AS dominant_emotion
    FROM session_stats AS st
    JOIN conversation_sessions AS cs ON cs.id = st.session_id
    JOIN persons AS p ON p.id = st.person_id
    LEFT JOIN session_emotions AS se USING (session_id)
    LEFT JOIN session_unreviewed AS su USING (session_id)
)"""

#: The document columns every read selects.
_AGGREGATE_COLUMNS = """
    (SELECT row_to_json(k) FROM kpis AS k) AS kpis,
    (SELECT coalesce(json_object_agg(risk_level, n), '{}'::json) FROM risk_counts) AS risk_counts,
    (SELECT coalesce(json_object_agg(primary_emotion, n), '{}'::json) FROM emotion_counts)
        AS emotion_counts,
    (SELECT coalesce(json_agg(row_to_json(x)), '[]'::json) FROM extremes AS x) AS extremes,
    (SELECT coalesce(json_agg(row_to_json(t)), '[]'::json) FROM transitions AS t) AS transitions"""

_WINDOWED_COLUMNS = """
    (SELECT json_agg(row_to_json(t) ORDER BY t.bucket) FROM trend AS t) AS trend,
    (SELECT json_agg(row_to_json(a) ORDER BY a.day) FROM activity AS a) AS activity"""

_OVERVIEW = f"""
WITH {_SCOPED},
{_FLAGGED},
{_PERSON_TREND},
{_KPIS},
{_DISTRIBUTIONS},
{_EXTREMES},
{_TRANSITIONS},
{_TREND},
{_ACTIVITY},
{_SESSION_ROWS},
attention AS (
    -- Per subject, the latest unreviewed high-risk turn and how many there are.
    -- The window runs before DISTINCT ON, so the count is over all of them.
    SELECT DISTINCT ON (r.person_id) r.*, count(*) OVER (PARTITION BY r.person_id) AS unreviewed
    FROM flagged_rows AS r WHERE r.note_count = 0
    ORDER BY r.person_id, r.sent_at DESC, r.message_id DESC
)
SELECT
    (SELECT count(*) FROM persons AS p WHERE p.deleted_at IS NULL __PEOPLE_SCOPE__) AS people,
    {_AGGREGATE_COLUMNS},
    {_WINDOWED_COLUMNS},
    (SELECT coalesce(json_agg(row_to_json(r)), '[]'::json) FROM (
        SELECT * FROM session_rows
        ORDER BY last_activity_at DESC, session_id DESC
        LIMIT CAST(:list_limit AS integer)
    ) AS r) AS recent_sessions,
    (SELECT coalesce(json_agg(row_to_json(r)), '[]'::json) FROM (
        SELECT * FROM session_rows WHERE high_risk > 0
        ORDER BY high_risk DESC, risk_mean DESC NULLS LAST, last_activity_at DESC, session_id DESC
        LIMIT CAST(:list_limit AS integer)
    ) AS r) AS high_risk_sessions,
    (SELECT coalesce(json_agg(row_to_json(a) ORDER BY a.sent_at DESC, a.message_id DESC),
                     '[]'::json)
     FROM (
        SELECT a.*, p.code AS person_code,
               t.latest_peak, t.previous_peak
        FROM attention AS a
        JOIN persons AS p ON p.id = a.person_id
        LEFT JOIN person_trend AS t ON t.person_id = a.person_id
        ORDER BY a.sent_at DESC, a.message_id DESC
        LIMIT CAST(:attention_limit AS integer)
    ) AS a) AS attention,
    (SELECT count(*) FROM attention) AS people_awaiting_review,
    (SELECT count(*) FROM person_trend WHERE latest_peak > previous_peak) AS people_rising,
    -- Who is rising (M8): the dashboard's card names them. The highest latest
    -- peak first, then the widest climb.
    (SELECT coalesce(json_agg(row_to_json(r)), '[]'::json) FROM (
        SELECT t.person_id, p.code AS person_code, t.latest_peak, t.previous_peak
        FROM person_trend AS t
        JOIN persons AS p ON p.id = t.person_id
        WHERE t.latest_peak > t.previous_peak
        ORDER BY t.latest_peak DESC, t.latest_peak - t.previous_peak DESC, p.code, p.id
        LIMIT CAST(:attention_limit AS integer)
    ) AS r) AS rising
"""

#: The subject is looked up under the caller's scope in the same statement; no
#: row means absent or unreadable, and the two are deliberately the same.
_PERSON = f"""
WITH target AS (
    SELECT p.id, p.code FROM persons AS p
    WHERE p.id = CAST(:person_id AS uuid) AND p.deleted_at IS NULL __TARGET_SCOPE__
),
{_SCOPED},
{_FLAGGED},
{_PERSON_TREND},
{_KPIS},
{_DISTRIBUTIONS},
{_EXTREMES},
{_TRANSITIONS},
{_TREND},
{_ACTIVITY},
{_SESSION_ROWS}
SELECT
    (SELECT row_to_json(t) FROM target AS t) AS target,
    {_AGGREGATE_COLUMNS},
    {_WINDOWED_COLUMNS},
    (SELECT coalesce(json_agg(row_to_json(r) ORDER BY r.started_at, r.session_id), '[]'::json)
     FROM session_rows AS r) AS sessions,
    (SELECT coalesce(json_agg(row_to_json(f) ORDER BY f.sent_at DESC, f.message_id DESC),
                     '[]'::json)
     FROM (SELECT * FROM flagged_rows ORDER BY sent_at DESC, message_id DESC
           LIMIT CAST(:flagged_limit AS integer)) AS f) AS flagged,
    (SELECT row_to_json(t) FROM person_trend AS t) AS trend_peaks
"""

_SESSION = f"""
WITH target AS (
    SELECT cs.id, cs.person_id, p.code AS person_code, cs.title,
           cs.status::text AS status, cs.channel::text AS channel,
           cs.started_at, cs.ended_at
    FROM conversation_sessions AS cs
    JOIN persons AS p ON p.id = cs.person_id
    WHERE cs.id = CAST(:session_id AS uuid)
      AND cs.deleted_at IS NULL AND p.deleted_at IS NULL __TARGET_SCOPE__
),
{_SCOPED},
{_FLAGGED},
{_KPIS},
{_DISTRIBUTIONS},
{_EXTREMES},
{_TRANSITIONS},
words AS (
    SELECT json_build_object('mean', avg(w)::float8, 'sd', stddev_samp(w)::float8) AS spread
    FROM (
        SELECT array_length(regexp_split_to_array(btrim(m.content), '\\s+'), 1) AS w
        FROM messages AS m
        WHERE m.session_id = CAST(:session_id AS uuid) AND m.deleted_at IS NULL
    ) AS counted
),
turn_points AS (
    SELECT message_id, sequence_no, sent_at, risk_level, risk_score,
           risk_confidence::float8 AS risk_confidence, primary_emotion,
           emotion_confidence::float8 AS emotion_confidence
    FROM scoped WHERE prediction_id IS NOT NULL
)
SELECT
    (SELECT row_to_json(t) FROM target AS t) AS target,
    (SELECT min(sent_at) FROM scoped) AS first_turn_at,
    (SELECT max(sent_at) FROM scoped) AS last_turn_at,
    (SELECT spread FROM words) AS words,
    {_AGGREGATE_COLUMNS},
    (SELECT coalesce(json_agg(row_to_json(tp) ORDER BY tp.sequence_no), '[]'::json)
     FROM turn_points AS tp) AS turns,
    (SELECT coalesce(json_agg(row_to_json(f) ORDER BY f.sequence_no), '[]'::json)
     FROM (SELECT * FROM flagged_rows ORDER BY sequence_no
           LIMIT CAST(:flagged_limit AS integer)) AS f) AS flagged
"""

_TARGET_SCOPE: Final[str] = " AND p.owner_id = CAST(:owner_id AS uuid)"

#: PostgreSQL's ``invalid_parameter_value``, which ``AT TIME ZONE`` raises for a
#: zone its own tz database lacks.
_INVALID_PARAMETER_VALUE: Final[str] = "22023"

# ------------------------------------------------------------------ parsing --
_KPI = TypeAdapter(KpiRow)
_SPREAD = TypeAdapter(SpreadRow)
_TURN_REFERENCE = TypeAdapter(TurnReferenceRow)
_TRANSITIONS_ADAPTER = TypeAdapter(tuple[TransitionRow, ...])
_TREND_ADAPTER = TypeAdapter(tuple[TrendBucketRow, ...])
_ACTIVITY_ADAPTER = TypeAdapter(tuple[ActivityDayRow, ...])
_SESSIONS_ADAPTER = TypeAdapter(tuple[SessionStatsRow, ...])
_TURN_POINTS = TypeAdapter(tuple[TurnPointRow, ...])
_FLAGGED_ADAPTER = TypeAdapter(tuple[FlaggedRow, ...])
_PERSON_TREND_ADAPTER = TypeAdapter(PersonTrendRow)
_RISING_ADAPTER = TypeAdapter(tuple[RisingRow, ...])


def _attention(items: Any) -> tuple[AttentionRow, ...]:
    """Each document is a flagged turn with its subject's count and peaks beside it."""
    rows = []
    for item in _document(items):
        trend = (
            PersonTrendRow(
                person_id=uuid.UUID(item["person_id"]),
                latest_peak=item["latest_peak"],
                previous_peak=item["previous_peak"],
            )
            if item["latest_peak"] is not None
            else None
        )
        rows.append(
            AttentionRow(
                person_id=uuid.UUID(item["person_id"]),
                person_code=item["person_code"],
                unreviewed=int(item["unreviewed"]),
                latest=_FLAGGED_ADAPTER.validate_python([item])[0],
                trend=trend,
            )
        )
    return tuple(rows)


def _document(value: Any) -> Any:
    """asyncpg hands ``json`` back as text; anything else is already a value."""
    return json.loads(value) if isinstance(value, str) else value


def _aggregate(row: Any) -> AggregateRows:
    extremes = {item["which"]: item for item in _document(row.extremes)}
    return AggregateRows(
        kpis=_KPI.validate_python(_document(row.kpis)),
        risk_counts=dict(_document(row.risk_counts)),
        emotion_counts=dict(_document(row.emotion_counts)),
        highest=_TURN_REFERENCE.validate_python(extremes["highest"])
        if "highest" in extremes
        else None,
        lowest=_TURN_REFERENCE.validate_python(extremes["lowest"])
        if "lowest" in extremes
        else None,
        transitions=_TRANSITIONS_ADAPTER.validate_python(_document(row.transitions)),
    )


def _compose(
    template: str,
    *,
    where: str,
    people_scope: str = "",
    target_scope: str = "",
    trend_people: str = "",
) -> str:
    """Join constant fragments into one statement. Only constants are ever joined."""
    return (
        template.replace("__WHERE__", where)
        .replace("__PEOPLE_SCOPE__", people_scope)
        .replace("__TARGET_SCOPE__", target_scope)
        .replace("__TREND_PEOPLE__", trend_people)
    )


#: Whose trend the overview and the subject read compute.
_TREND_PEOPLE_IN_SCOPE: Final[str] = "SELECT DISTINCT person_id FROM scoped"
_TREND_PEOPLE_TARGET: Final[str] = "SELECT id AS person_id FROM target"


def _window_parameters(window: AnalyticsWindow) -> dict[str, Any]:
    return {
        "tz": window.timezone,
        "start": window.start,
        "end": window.end,
        "first_local": datetime.combine(window.first_day, time.min),
        "last_local": datetime.combine(window.last_day, time.min),
        "granularity": window.granularity.value,
        "threshold": window.threshold,
        "excerpt": ANALYTICS_EXCERPT_CHARS,
        "emotion_order": list(EMOTIONS),
        "flagged_limit": ANALYTICS_FLAGGED_LIMIT,
    }


def _is_unknown_zone(exc: DBAPIError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == _INVALID_PARAMETER_VALUE and "time zone" in str(
        exc.orig
    )


class AnalyticsRepository:
    """Read-only. Every method is one statement over ``v_message_analysis``."""

    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def _one(self, statement: TextClause, parameters: dict[str, Any]) -> Row[Any]:
        """Run the one statement; a zone the database refuses is the caller's 422.

        The service has already resolved the zone to a canonical IANA name
        (``app/core/timezones.py``), which every PostgreSQL measured accepts. A
        server whose tz data is older than the ``tzdata`` package could still
        lack a newly added zone, and that is a request this server cannot
        answer, not a fault in it.
        """
        try:
            return (await self._db.execute(statement, parameters)).one()
        except DBAPIError as exc:
            if not _is_unknown_zone(exc):
                raise
            raise ValidationFailedError(
                f"The database does not know the time zone {parameters.get('tz')!r}.",
                code="INVALID_TIMEZONE",
                errors=[{"field": "query.tz", "message": "Use an IANA zone, e.g. Asia/Kolkata"}],
            ) from exc

    async def overview(self, window: AnalyticsWindow) -> OverviewRows:
        where = _IN_WINDOW
        people_scope = ""
        parameters = _window_parameters(window) | {
            "list_limit": ANALYTICS_SESSION_LIST_LIMIT,
            "attention_limit": ANALYTICS_ATTENTION_LIMIT,
        }
        if window.owner_id is not None:
            where += _OWNED
            people_scope = _TARGET_SCOPE
            parameters["owner_id"] = window.owner_id
        statement = text(
            _compose(
                _OVERVIEW,
                where=where,
                people_scope=people_scope,
                trend_people=_TREND_PEOPLE_IN_SCOPE,
            )
        )
        row = await self._one(statement, parameters)
        return OverviewRows(
            people=int(row.people),
            aggregate=_aggregate(row),
            trend=_TREND_ADAPTER.validate_python(_document(row.trend)),
            activity=_ACTIVITY_ADAPTER.validate_python(_document(row.activity)),
            recent_sessions=_SESSIONS_ADAPTER.validate_python(_document(row.recent_sessions)),
            high_risk_sessions=_SESSIONS_ADAPTER.validate_python(_document(row.high_risk_sessions)),
            attention=_attention(row.attention),
            people_awaiting_review=int(row.people_awaiting_review),
            people_rising=int(row.people_rising),
            rising=_RISING_ADAPTER.validate_python(_document(row.rising)),
        )

    async def person(self, person_id: uuid.UUID, window: AnalyticsWindow) -> PersonRows | None:
        # The scope is already applied to the subject itself; every turn below
        # belongs to it, so the turns need only the subject and the window.
        where = _IN_WINDOW + " AND v.person_id IN (SELECT id FROM target)"
        target_scope = ""
        parameters = _window_parameters(window) | {"person_id": person_id}
        if window.owner_id is not None:
            target_scope = _TARGET_SCOPE
            parameters["owner_id"] = window.owner_id
        statement = text(
            _compose(
                _PERSON,
                where=where,
                target_scope=target_scope,
                trend_people=_TREND_PEOPLE_TARGET,
            )
        )
        row = await self._one(statement, parameters)
        target = _document(row.target)
        if target is None:
            return None
        return PersonRows(
            person_id=uuid.UUID(target["id"]),
            person_code=target["code"],
            aggregate=_aggregate(row),
            trend=_TREND_ADAPTER.validate_python(_document(row.trend)),
            activity=_ACTIVITY_ADAPTER.validate_python(_document(row.activity)),
            sessions=_SESSIONS_ADAPTER.validate_python(_document(row.sessions)),
            flagged=_FLAGGED_ADAPTER.validate_python(_document(row.flagged)),
            trend_peaks=_PERSON_TREND_ADAPTER.validate_python(_document(row.trend_peaks))
            if _document(row.trend_peaks) is not None
            else None,
        )

    async def session(
        self, session_id: uuid.UUID, *, owner_id: uuid.UUID | None, threshold: Decimal
    ) -> SessionRows | None:
        where = "v.session_id IN (SELECT id FROM target)"
        target_scope = ""
        parameters: dict[str, Any] = {
            "session_id": session_id,
            "threshold": threshold,
            "excerpt": ANALYTICS_EXCERPT_CHARS,
            "flagged_limit": ANALYTICS_FLAGGED_LIMIT,
            # No buckets are drawn for one conversation; the zone only names
            # ``local_at``, which nothing in this read uses.
            "tz": "UTC",
        }
        if owner_id is not None:
            target_scope = _TARGET_SCOPE
            parameters["owner_id"] = owner_id
        statement = text(_compose(_SESSION, where=where, target_scope=target_scope))
        row = await self._one(statement, parameters)
        target = _document(row.target)
        if target is None:
            return None
        return SessionRows(
            session_id=uuid.UUID(target["id"]),
            person_id=uuid.UUID(target["person_id"]),
            person_code=target["person_code"],
            title=target["title"],
            status=SessionStatus(target["status"]),
            channel=SessionChannel(target["channel"]),
            started_at=datetime.fromisoformat(target["started_at"]),
            ended_at=datetime.fromisoformat(target["ended_at"]) if target["ended_at"] else None,
            first_turn_at=row.first_turn_at,
            last_turn_at=row.last_turn_at,
            words_per_turn=_SPREAD.validate_python(_document(row.words)),
            aggregate=_aggregate(row),
            turns=_TURN_POINTS.validate_python(_document(row.turns)),
            flagged=_FLAGGED_ADAPTER.validate_python(_document(row.flagged)),
        )
