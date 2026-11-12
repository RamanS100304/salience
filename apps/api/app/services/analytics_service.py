"""The analytics engine's use cases (architecture §9, M6).

The repository computes; this layer decides what a figure *means*: which range
and zone a request covers, whose threshold counts as high risk, what "dominant"
is when two emotions tie, and that a distribution names every label even when
it counted none. Authorization is the caller's read scope from
``ConversationAccessPolicy``, applied inside the repository's one statement.

**No cache** (ADR-057). §9 planned a 60-second cache; at one statement per read
it is not needed yet, and a dashboard that lags the analysis a researcher just
ran would contradict the workspace beside it (ADR-046). Measure before adding
one.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast

from app.ai.labels import EMOTIONS, RISK_LEVELS, SCORE_TO_RISK, Emotion, RiskLevel
from app.core.exceptions import NotFoundError
from app.models.user import User
from app.models.user_settings import DEFAULT_HIGH_RISK_THRESHOLD
from app.repositories.protocols import (
    AggregateRows,
    AnalyticsRepositoryProtocol,
    AnalyticsWindow,
    AttentionRow,
    FlaggedRow,
    PersonTrendRow,
    SessionStatsRow,
    TransitionRow,
    TrendBucketRow,
    TurnReferenceRow,
)
from app.schemas.analytics import (
    ActivityDay,
    AnalyticsKpis,
    AnalyticsOverview,
    AnalyticsRange,
    AttentionItem,
    EmotionCount,
    FlaggedMessage,
    PersonAnalytics,
    PersonReference,
    ReviewNote,
    RisingPerson,
    RiskCount,
    RiskDirection,
    RiskTransition,
    SessionAnalytics,
    SessionAnalyticsHeader,
    SessionAnalyticsRow,
    Spread,
    TrendPoint,
    TurnPoint,
    TurnReference,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.analytics_range import RangeRequest, ResolvedRange, resolve_range
from app.services.analytics_summary import SummaryInputs, compose_session_summary, rank_emotions

#: Settings are created with every account, but a user loaded without them
#: (a test double, a future service account) still gets defined behaviour.
_FALLBACK_ZONE = "UTC"


def _threshold(user: User) -> Decimal:
    settings = getattr(user, "settings", None)
    value = settings.high_risk_threshold if settings is not None else DEFAULT_HIGH_RISK_THRESHOLD
    return Decimal(str(value))


def _zone(user: User) -> str:
    settings = getattr(user, "settings", None)
    return settings.timezone if settings is not None else _FALLBACK_ZONE


# ------------------------------------------------------------------ shaping --
def _risk_counts(counts: dict[str, int], analysed: int) -> list[RiskCount]:
    return [
        RiskCount(
            level=level,
            count=counts.get(level, 0),
            share=counts.get(level, 0) / analysed if analysed else 0.0,
        )
        for level in RISK_LEVELS
    ]


def _emotion_counts(counts: dict[str, int], analysed: int) -> list[EmotionCount]:
    return [
        EmotionCount(
            emotion=emotion,
            count=counts.get(emotion, 0),
            share=counts.get(emotion, 0) / analysed if analysed else 0.0,
        )
        for emotion in EMOTIONS
    ]


def _transitions(rows: Sequence[TransitionRow]) -> list[RiskTransition]:
    found = {(row.from_level, row.to_level): row.count for row in rows}
    return [
        RiskTransition(from_level=start, to_level=end, count=found.get((start, end), 0))
        for start in RISK_LEVELS
        for end in RISK_LEVELS
    ]


def _reference(row: TurnReferenceRow | None) -> TurnReference | None:
    return None if row is None else TurnReference.model_validate(row, from_attributes=True)


def _kpis(aggregate: AggregateRows, *, people: int, threshold: Decimal) -> AnalyticsKpis:
    k = aggregate.kpis
    return AnalyticsKpis(
        people=people,
        people_active=k.people_active,
        sessions_active=k.sessions_active,
        turns=k.turns,
        subject_turns=k.subject_turns,
        analysed=k.analysed,
        awaiting=max(k.subject_turns - k.analysed, 0),
        high_risk=k.high_risk,
        high_risk_threshold=float(threshold),
        unreviewed_high_risk=k.unreviewed_high_risk,
        risk=Spread(mean=k.risk.mean, sd=k.risk.sd),
        confidence=Spread(mean=k.confidence.mean, sd=k.confidence.sd),
        dominant_emotion=rank_emotions(cast(dict[Emotion, int], aggregate.emotion_counts)),
        highest=_reference(aggregate.highest),
        lowest=_reference(aggregate.lowest),
    )


def _trend(rows: Sequence[TrendBucketRow]) -> list[TrendPoint]:
    return [
        TrendPoint(
            bucket=row.bucket,
            turns=row.turns,
            analysed=row.analysed,
            high_risk=row.high_risk,
            risk_mean=row.risk_mean,
            risk_moving_average=row.risk_moving_average,
            risk=_risk_counts(row.risk_counts, row.analysed),
            confidence=Spread(mean=row.confidence.mean, sd=row.confidence.sd),
            confidence_moving_average=row.confidence_moving_average,
            emotions=_emotion_counts(row.emotion_counts, row.analysed),
        )
        for row in rows
    ]


def _session_row(row: SessionStatsRow) -> SessionAnalyticsRow:
    return SessionAnalyticsRow(
        session_id=row.session_id,
        person_id=row.person_id,
        person_code=row.person_code,
        title=row.title,
        status=row.status,
        started_at=row.started_at,
        last_activity_at=row.last_activity_at,
        turns=row.turns,
        subject_turns=row.subject_turns,
        analysed=row.analysed,
        high_risk=row.high_risk,
        unreviewed_high_risk=row.unreviewed_high_risk,
        risk_mean=row.risk_mean,
        peak_risk=SCORE_TO_RISK[row.peak_score] if row.peak_score is not None else None,
        dominant_emotion=cast(Emotion | None, row.dominant_emotion),
    )


def direction(trend: PersonTrendRow | None) -> RiskDirection | None:
    """Rising, steady or falling: the latest conversation's peak against the last one's.

    Peaks, not means: "the highest level reached" is what the subject's timeline
    shows for each conversation, so the arrow beside it agrees with what the
    reader can see. With only one analysed conversation there is nothing to
    compare, and the answer is unknown rather than steady.
    """
    if trend is None or trend.latest_peak is None or trend.previous_peak is None:
        return None
    if trend.latest_peak > trend.previous_peak:
        return "rising"
    if trend.latest_peak < trend.previous_peak:
        return "falling"
    return "steady"


def _flagged(row: FlaggedRow) -> FlaggedMessage:
    note = row.latest_note
    return FlaggedMessage(
        message_id=row.message_id,
        session_id=row.session_id,
        person_id=row.person_id,
        session_title=row.session_title,
        sequence_no=row.sequence_no,
        sent_at=row.sent_at,
        excerpt=row.excerpt,
        excerpt_truncated=row.excerpt_truncated,
        risk_level=cast(RiskLevel, row.risk_level),
        primary_emotion=cast(Emotion, row.primary_emotion),
        note_count=row.note_count,
        reviewed=row.note_count > 0,
        latest_note=None
        if note is None
        else ReviewNote(
            excerpt=note.excerpt,
            excerpt_truncated=note.excerpt_truncated,
            author_name=note.author_name,
            created_at=note.created_at,
        ),
    )


def _attention(row: AttentionRow) -> AttentionItem:
    return AttentionItem(
        person_id=row.person_id,
        person_code=row.person_code,
        unreviewed=row.unreviewed,
        latest=_flagged(row.latest),
        direction=direction(row.trend),
    )


def _range(resolved: ResolvedRange, max_days: int) -> AnalyticsRange:
    return AnalyticsRange(
        start_date=resolved.start_date,
        end_date=resolved.end_date,
        days=resolved.days,
        timezone=resolved.timezone,
        granularity=resolved.granularity,
        max_days=max_days,
    )


def _seconds(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    return int((end - start).total_seconds())


class AnalyticsService:
    def __init__(
        self,
        analytics: AnalyticsRepositoryProtocol,
        *,
        max_range_days: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._analytics = analytics
        self._max_range_days = max_range_days
        self._clock = clock

    def _window(self, request: RangeRequest, actor: User) -> tuple[ResolvedRange, AnalyticsWindow]:
        resolved = resolve_range(
            request, fallback_zone=_zone(actor), now=self._clock(), max_days=self._max_range_days
        )
        window = AnalyticsWindow(
            owner_id=ConversationAccessPolicy.read_scope(actor),
            start=resolved.start,
            end=resolved.end,
            first_day=resolved.start_date,
            last_day=resolved.end_date,
            timezone=resolved.timezone,
            granularity=resolved.granularity,
            threshold=_threshold(actor),
        )
        return resolved, window

    async def overview(self, request: RangeRequest, actor: User) -> AnalyticsOverview:
        resolved, window = self._window(request, actor)
        rows = await self._analytics.overview(window)
        analysed = rows.aggregate.kpis.analysed
        return AnalyticsOverview(
            range=_range(resolved, self._max_range_days),
            kpis=_kpis(rows.aggregate, people=rows.people, threshold=window.threshold),
            risk_distribution=_risk_counts(rows.aggregate.risk_counts, analysed),
            emotion_distribution=_emotion_counts(rows.aggregate.emotion_counts, analysed),
            trend=_trend(rows.trend),
            activity=[ActivityDay(day=row.day, turns=row.turns) for row in rows.activity],
            transitions=_transitions(rows.aggregate.transitions),
            recent_sessions=[_session_row(row) for row in rows.recent_sessions],
            high_risk_sessions=[_session_row(row) for row in rows.high_risk_sessions],
            attention=[_attention(row) for row in rows.attention],
            people_awaiting_review=rows.people_awaiting_review,
            people_rising=rows.people_rising,
            rising=[
                RisingPerson(
                    person_id=row.person_id,
                    person_code=row.person_code,
                    latest_peak=SCORE_TO_RISK[row.latest_peak],
                    previous_peak=SCORE_TO_RISK[row.previous_peak],
                )
                for row in rows.rising
            ],
        )

    async def person(
        self, person_id: uuid.UUID, request: RangeRequest, actor: User
    ) -> PersonAnalytics:
        resolved, window = self._window(request, actor)
        rows = await self._analytics.person(person_id, window)
        if rows is None:
            raise NotFoundError.for_entity("Person", person_id)
        analysed = rows.aggregate.kpis.analysed
        return PersonAnalytics(
            person=PersonReference(id=rows.person_id, code=rows.person_code),
            range=_range(resolved, self._max_range_days),
            kpis=_kpis(rows.aggregate, people=1, threshold=window.threshold),
            risk_distribution=_risk_counts(rows.aggregate.risk_counts, analysed),
            emotion_distribution=_emotion_counts(rows.aggregate.emotion_counts, analysed),
            trend=_trend(rows.trend),
            activity=[ActivityDay(day=row.day, turns=row.turns) for row in rows.activity],
            transitions=_transitions(rows.aggregate.transitions),
            sessions=[_session_row(row) for row in rows.sessions],
            flagged=[_flagged(row) for row in rows.flagged],
            direction=direction(rows.trend_peaks),
        )

    async def session(self, session_id: uuid.UUID, actor: User) -> SessionAnalytics:
        threshold = _threshold(actor)
        rows = await self._analytics.session(
            session_id, owner_id=ConversationAccessPolicy.read_scope(actor), threshold=threshold
        )
        if rows is None:
            raise NotFoundError.for_entity("Session", session_id)

        aggregate = rows.aggregate
        analysed = aggregate.kpis.analysed
        kpis = _kpis(aggregate, people=1, threshold=threshold)
        transitions = _transitions(aggregate.transitions)
        summary = compose_session_summary(
            SummaryInputs(
                subject_turns=kpis.subject_turns,
                analysed=analysed,
                risk_counts=cast(dict[RiskLevel, int], aggregate.risk_counts),
                high_risk=kpis.high_risk,
                unreviewed=kpis.unreviewed_high_risk,
                emotion_counts=cast(dict[Emotion, int], aggregate.emotion_counts),
                dominant_emotion=kpis.dominant_emotion,
                scores=[turn.risk_score for turn in rows.turns],
                steps_up_to_high=sum(
                    t.count for t in transitions if t.to_level == "High" and t.from_level != "High"
                ),
            )
        )
        return SessionAnalytics(
            session=SessionAnalyticsHeader(
                id=rows.session_id,
                person_id=rows.person_id,
                person_code=rows.person_code,
                title=rows.title,
                status=rows.status,
                channel=rows.channel,
                started_at=rows.started_at,
                ended_at=rows.ended_at,
                duration_seconds=_seconds(rows.started_at, rows.ended_at),
                first_turn_at=rows.first_turn_at,
                last_turn_at=rows.last_turn_at,
                turn_span_seconds=_seconds(rows.first_turn_at, rows.last_turn_at),
            ),
            kpis=kpis,
            words_per_turn=Spread(mean=rows.words_per_turn.mean, sd=rows.words_per_turn.sd),
            risk_distribution=_risk_counts(aggregate.risk_counts, analysed),
            emotion_distribution=_emotion_counts(aggregate.emotion_counts, analysed),
            turns=[TurnPoint.model_validate(turn, from_attributes=True) for turn in rows.turns],
            transitions=transitions,
            flagged=[_flagged(row) for row in rows.flagged],
            summary=summary,
        )
