"""The analytics service against a recording fake repository (M6).

What the service decides, rather than the SQL: whose scope a read covers, whose
threshold and zone apply, that a distribution names every label, that a missing
subject or conversation is a 404, and how the summary is fed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.ai.labels import EMOTIONS, RISK_LEVELS
from app.core.enums import Granularity, SessionChannel, SessionStatus
from app.core.exceptions import NotFoundError, ValidationFailedError
from app.core.ids import uuid7
from app.core.permissions import Role
from app.models.user import User
from app.models.user_settings import UserSettings
from app.repositories.protocols import (
    ActivityDayRow,
    AggregateRows,
    AnalyticsWindow,
    AttentionRow,
    FlaggedNoteRow,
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
from app.services.analytics_range import RangeRequest
from app.services.analytics_service import AnalyticsService, direction
from tests.factories.conversation_builders import make_user

NOW = datetime(2026, 10, 6, 19, 0, tzinfo=UTC)
T = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)

RISING_ID = uuid7()


def reference(level: str, sequence_no: int = 3, confidence: float = 0.8) -> TurnReferenceRow:
    return TurnReferenceRow(
        message_id=uuid7(),
        session_id=uuid7(),
        person_id=uuid7(),
        person_code="P1",
        session_title="S1",
        sequence_no=sequence_no,
        sent_at=T,
        excerpt="I feel trapped",
        excerpt_truncated=False,
        risk_level=level,
        risk_confidence=confidence,
        primary_emotion="Despair",
    )


def aggregate(*, analysed: int = 4, empty: bool = False) -> AggregateRows:
    if empty:
        return AggregateRows(
            kpis=KpiRow(
                turns=0,
                subject_turns=0,
                analysed=0,
                sessions_active=0,
                people_active=0,
                high_risk=0,
                unreviewed_high_risk=0,
                risk=SpreadRow(mean=None, sd=None),
                confidence=SpreadRow(mean=None, sd=None),
            ),
            risk_counts={},
            emotion_counts={},
            highest=None,
            lowest=None,
            transitions=(),
        )
    return AggregateRows(
        kpis=KpiRow(
            turns=6,
            subject_turns=5,
            analysed=analysed,
            sessions_active=1,
            people_active=1,
            high_risk=1,
            unreviewed_high_risk=1,
            risk=SpreadRow(mean=2.25, sd=0.96),
            confidence=SpreadRow(mean=0.7, sd=0.17),
        ),
        risk_counts={"High": 2, "Medium": 1, "Low": 1},
        emotion_counts={"Despair": 2, "Hope": 2},
        highest=reference("High"),
        lowest=reference("Low", sequence_no=1, confidence=0.9),
        transitions=(
            TransitionRow(from_level="Low", to_level="High", count=1),
            TransitionRow(from_level="High", to_level="High", count=1),
            TransitionRow(from_level="High", to_level="Medium", count=1),
        ),
    )


def stats(peak: int | None = 3) -> SessionStatsRow:
    return SessionStatsRow(
        session_id=uuid7(),
        person_id=uuid7(),
        person_code="P1",
        title="S1",
        status=SessionStatus.CLOSED,
        started_at=T,
        last_activity_at=T,
        turns=6,
        subject_turns=5,
        analysed=4,
        high_risk=1,
        unreviewed_high_risk=1,
        risk_mean=2.25,
        peak_score=peak,
        dominant_emotion="Despair",
    )


def flagged(*, reviewed: bool = False, sequence_no: int = 3) -> FlaggedRow:
    return FlaggedRow(
        message_id=uuid7(),
        session_id=uuid7(),
        person_id=uuid7(),
        session_title="S1",
        sequence_no=sequence_no,
        sent_at=T,
        excerpt="I feel trapped",
        excerpt_truncated=False,
        risk_level="High",
        primary_emotion="Despair",
        note_count=2 if reviewed else 0,
        latest_note=FlaggedNoteRow(
            excerpt="Called them back",
            excerpt_truncated=False,
            author_name="Ravi Reviewer",
            created_at=T,
        )
        if reviewed
        else None,
    )


def peaks(latest: int | None, previous: int | None) -> PersonTrendRow:
    return PersonTrendRow(person_id=uuid7(), latest_peak=latest, previous_peak=previous)


class RecordingAnalytics:
    """Answers with canned rows and remembers what it was asked."""

    def __init__(self) -> None:
        self.windows: list[AnalyticsWindow] = []
        self.session_calls: list[tuple[uuid.UUID, uuid.UUID | None, Decimal]] = []
        self.person_found = True
        self.session_found = True
        self.empty = False

    async def overview(self, window: AnalyticsWindow) -> OverviewRows:
        self.windows.append(window)
        return OverviewRows(
            people=2,
            aggregate=aggregate(empty=self.empty),
            trend=(
                TrendBucketRow(
                    bucket=date(2026, 10, 1),
                    turns=6,
                    analysed=4,
                    high_risk=1,
                    risk_mean=2.25,
                    risk_moving_average=2.25,
                    risk_counts={"High": 2, "Medium": 1, "Low": 1},
                    confidence=SpreadRow(mean=0.7, sd=0.17),
                    confidence_moving_average=0.7,
                    emotion_counts={"Despair": 2, "Hope": 2},
                ),
                TrendBucketRow(
                    bucket=date(2026, 10, 2),
                    turns=0,
                    analysed=0,
                    high_risk=0,
                    risk_mean=None,
                    risk_moving_average=2.25,
                    risk_counts={"High": 0, "Medium": 0, "Low": 0},
                    confidence=SpreadRow(mean=None, sd=None),
                    confidence_moving_average=0.7,
                    emotion_counts={},
                ),
            ),
            activity=(ActivityDayRow(day=date(2026, 10, 1), turns=6),),
            recent_sessions=(stats(),),
            high_risk_sessions=(stats(),),
            attention=(
                AttentionRow(
                    person_id=uuid7(),
                    person_code="P1",
                    unreviewed=2,
                    latest=flagged(),
                    trend=peaks(3, 2),
                ),
            ),
            people_awaiting_review=1,
            people_rising=1,
            rising=(
                RisingRow(person_id=RISING_ID, person_code="P1", latest_peak=3, previous_peak=2),
            ),
        )

    async def person(self, person_id: uuid.UUID, window: AnalyticsWindow) -> PersonRows | None:
        self.windows.append(window)
        if not self.person_found:
            return None
        return PersonRows(
            person_id=person_id,
            person_code="P1",
            aggregate=aggregate(),
            trend=(),
            activity=(),
            sessions=(stats(peak=None),),
            flagged=(flagged(reviewed=True), flagged()),
            trend_peaks=peaks(1, 3),
        )

    async def session(
        self, session_id: uuid.UUID, *, owner_id: uuid.UUID | None, threshold: Decimal
    ) -> SessionRows | None:
        self.session_calls.append((session_id, owner_id, threshold))
        if not self.session_found:
            return None
        return SessionRows(
            session_id=session_id,
            person_id=uuid7(),
            person_code="P1",
            title="S1",
            status=SessionStatus.CLOSED,
            channel=SessionChannel.CHAT,
            started_at=T,
            ended_at=datetime(2026, 10, 1, 9, 30, tzinfo=UTC),
            first_turn_at=T,
            last_turn_at=datetime(2026, 10, 1, 9, 5, tzinfo=UTC),
            words_per_turn=SpreadRow(mean=5.5, sd=2.1),
            aggregate=aggregate(),
            turns=tuple(
                TurnPointRow(
                    message_id=uuid7(),
                    sequence_no=n,
                    sent_at=T,
                    risk_level=level,
                    risk_score=score,
                    risk_confidence=0.8,
                    primary_emotion="Despair",
                    emotion_confidence=0.6,
                )
                for n, level, score in (
                    (1, "Low", 1),
                    (3, "High", 3),
                    (4, "High", 3),
                    (5, "Medium", 2),
                )
            ),
            flagged=(flagged(sequence_no=3), flagged(reviewed=True, sequence_no=4)),
        )


def user(role: Role = Role.RESEARCHER, *, zone: str = "UTC", threshold: str = "0.70") -> User:
    actor = make_user(role=role)
    actor.settings = UserSettings(timezone=zone, high_risk_threshold=Decimal(threshold))
    return actor


def service(repo: RecordingAnalytics, max_days: int = 731) -> AnalyticsService:
    return AnalyticsService(repo, max_range_days=max_days, clock=lambda: NOW)


# --------------------------------------------------------------- the scope --
class TestTheReadScope:
    async def test_a_researcher_reads_their_own(self) -> None:
        repo = RecordingAnalytics()
        actor = user()

        await service(repo).overview(RangeRequest(), actor)

        assert repo.windows[0].owner_id == actor.id

    @pytest.mark.parametrize("role", [Role.ADMIN, Role.REVIEWER])
    async def test_an_admin_and_a_reviewer_read_everything(self, role: Role) -> None:
        repo = RecordingAnalytics()

        await service(repo).overview(RangeRequest(), user(role))

        assert repo.windows[0].owner_id is None

    async def test_a_conversation_is_read_under_the_same_scope(self) -> None:
        repo = RecordingAnalytics()
        actor = user()
        session_id = uuid7()

        await service(repo).session(session_id, actor)

        assert repo.session_calls == [(session_id, actor.id, Decimal("0.70"))]


class TestNotFound:
    async def test_a_subject_outside_the_scope_or_missing_is_a_404(self) -> None:
        repo = RecordingAnalytics()
        repo.person_found = False

        with pytest.raises(NotFoundError) as caught:
            await service(repo).person(uuid7(), RangeRequest(), user())
        assert caught.value.code == "PERSON_NOT_FOUND"

    async def test_a_conversation_outside_the_scope_or_missing_is_a_404(self) -> None:
        repo = RecordingAnalytics()
        repo.session_found = False

        with pytest.raises(NotFoundError) as caught:
            await service(repo).session(uuid7(), user())
        assert caught.value.code == "SESSION_NOT_FOUND"


# ------------------------------------------------- the caller's preferences --
class TestTheCallersSettings:
    async def test_the_threshold_is_the_callers_own(self) -> None:
        repo = RecordingAnalytics()

        body = await service(repo).overview(RangeRequest(), user(threshold="0.55"))

        assert repo.windows[0].threshold == Decimal("0.55")
        assert body.kpis.high_risk_threshold == pytest.approx(0.55)

    async def test_without_a_zone_the_settings_zone_applies(self) -> None:
        repo = RecordingAnalytics()

        body = await service(repo).overview(RangeRequest(), user(zone="Asia/Kolkata"))

        assert repo.windows[0].timezone == "Asia/Kolkata"
        assert body.range.end_date == date(2026, 10, 7)

    async def test_the_requested_zone_wins_and_is_echoed_canonically(self) -> None:
        repo = RecordingAnalytics()

        body = await service(repo).overview(RangeRequest(timezone="Asia/Calcutta"), user())

        assert repo.windows[0].timezone == "Asia/Kolkata"
        assert body.range.timezone == "Asia/Kolkata"

    async def test_a_user_loaded_without_settings_still_gets_defined_behaviour(self) -> None:
        repo = RecordingAnalytics()
        actor = make_user()

        body = await service(repo).overview(RangeRequest(), actor)

        assert body.range.timezone == "UTC"
        assert body.kpis.high_risk_threshold == pytest.approx(0.70)

    async def test_the_longest_range_is_the_one_the_service_was_given(self) -> None:
        repo = RecordingAnalytics()
        request = RangeRequest(start_date=date(2026, 9, 1), end_date=date(2026, 9, 11))

        with pytest.raises(ValidationFailedError):
            await service(repo, max_days=10).overview(request, user())
        assert repo.windows == []
        body = await service(repo, max_days=11).overview(request, user())
        assert body.range.max_days == 11


# ------------------------------------------------------------- the shaping --
class TestTheShape:
    async def test_distributions_name_every_label_in_order_with_shares(self) -> None:
        body = await service(RecordingAnalytics()).overview(RangeRequest(), user())

        assert [r.level for r in body.risk_distribution] == list(RISK_LEVELS)
        assert [r.count for r in body.risk_distribution] == [2, 1, 1]
        assert body.risk_distribution[0].share == pytest.approx(0.5)
        assert [e.emotion for e in body.emotion_distribution] == list(EMOTIONS)
        assert {e.emotion: e.count for e in body.emotion_distribution if e.count} == {
            "Despair": 2,
            "Hope": 2,
        }

    async def test_the_matrix_has_all_nine_cells(self) -> None:
        body = await service(RecordingAnalytics()).overview(RangeRequest(), user())

        cells = {(t.from_level, t.to_level): t.count for t in body.transitions}
        assert len(cells) == 9
        assert cells[("Low", "High")] == 1
        assert cells[("Medium", "Low")] == 0

    async def test_kpis(self) -> None:
        body = await service(RecordingAnalytics()).overview(RangeRequest(), user())

        k = body.kpis
        assert (k.people, k.turns, k.subject_turns, k.analysed, k.awaiting) == (2, 6, 5, 4, 1)
        # Despair and Hope tie; ADR-015 lists Despair first.
        assert k.dominant_emotion == "Despair"
        assert k.highest is not None and k.highest.risk_level == "High"

    async def test_an_empty_scope_is_nulls_and_zeros_never_invented_values(self) -> None:
        repo = RecordingAnalytics()
        repo.empty = True

        body = await service(repo).overview(RangeRequest(), user())

        assert body.kpis.risk.mean is None
        assert body.kpis.dominant_emotion is None
        assert body.kpis.highest is None
        assert all(r.count == 0 and r.share == 0 for r in body.risk_distribution)
        assert all(t.count == 0 for t in body.transitions)

    async def test_an_empty_bucket_keeps_its_nulls_and_lists_every_label(self) -> None:
        body = await service(RecordingAnalytics()).overview(RangeRequest(), user())

        empty = body.trend[1]
        assert empty.risk_mean is None
        assert empty.confidence.mean is None
        assert [r.count for r in empty.risk] == [0, 0, 0]
        assert len(empty.emotions) == len(EMOTIONS)

    async def test_peak_risk_is_a_level_and_none_is_none(self) -> None:
        overview = await service(RecordingAnalytics()).overview(RangeRequest(), user())
        person = await service(RecordingAnalytics()).person(uuid7(), RangeRequest(), user())

        assert overview.recent_sessions[0].peak_risk == "High"
        assert person.sessions[0].peak_risk is None
        assert person.kpis.people == 1

    async def test_a_conversation_row_counts_the_subjects_turns_apart(self) -> None:
        """A row's analysed count is read against the analysable turns, not all turns."""
        overview = await service(RecordingAnalytics()).overview(RangeRequest(), user())
        row = overview.recent_sessions[0]

        assert (row.turns, row.subject_turns, row.analysed) == (6, 5, 4)

    async def test_the_granularity_reaches_the_repository(self) -> None:
        repo = RecordingAnalytics()

        await service(repo).overview(RangeRequest(granularity=Granularity.WEEK), user())

        assert repo.windows[0].granularity is Granularity.WEEK


class TestOneConversation:
    async def test_lengths_and_the_summary(self) -> None:
        body = await service(RecordingAnalytics()).session(uuid7(), user())

        assert body.session.duration_seconds == 30 * 60
        assert body.session.turn_span_seconds == 5 * 60
        assert [t.sequence_no for t in body.turns] == [1, 3, 4, 5]
        assert body.words_per_turn.mean == pytest.approx(5.5)
        assert body.summary.startswith(
            "4 of the person's 5 messages have been analysed; 1 is still waiting."
        )
        # Low→High is one escalation into High; High→High is not.
        assert "Risk escalated to high once during the conversation." in body.summary
        # Two High ratings, one at the reader's threshold: the other is explained.
        assert "1 more message was rated high, but the model was unsure" in body.summary


class TestReviewAndDirection:
    """The M6 review's additions: who needs attention, and which way risk is going."""

    @pytest.mark.parametrize(
        ("latest", "previous", "expected"),
        [
            (3, 2, "rising"),
            (2, 2, "steady"),
            (1, 3, "falling"),
            (3, None, None),
            (None, None, None),
        ],
    )
    def test_direction_compares_the_latest_conversation_with_the_one_before(
        self, latest: int | None, previous: int | None, expected: str | None
    ) -> None:
        assert direction(peaks(latest, previous)) == expected

    def test_no_history_is_no_direction(self) -> None:
        assert direction(None) is None

    async def test_the_overview_lists_who_needs_attention(self) -> None:
        body = await service(RecordingAnalytics()).overview(RangeRequest(), user())

        (item,) = body.attention
        assert (item.person_code, item.unreviewed, item.direction) == ("P1", 2, "rising")
        assert item.latest.reviewed is False
        assert item.latest.latest_note is None
        assert (body.people_awaiting_review, body.people_rising) == (1, 1)
        # M8: the card names who is rising, peaks as words.
        assert [
            (r.person_id, r.person_code, r.latest_peak, r.previous_peak) for r in body.rising
        ] == [(RISING_ID, "P1", "High", "Medium")]
        assert body.kpis.unreviewed_high_risk == 1
        assert body.recent_sessions[0].unreviewed_high_risk == 1

    async def test_a_turn_with_a_note_is_reviewed_and_quotes_it(self) -> None:
        body = await service(RecordingAnalytics()).person(uuid7(), RangeRequest(), user())

        reviewed, unreviewed = body.flagged
        assert (reviewed.reviewed, reviewed.note_count) == (True, 2)
        assert reviewed.latest_note is not None
        assert (reviewed.latest_note.excerpt, reviewed.latest_note.author_name) == (
            "Called them back",
            "Ravi Reviewer",
        )
        assert (unreviewed.reviewed, unreviewed.latest_note) == (False, None)
        assert body.direction == "falling"

    async def test_the_summary_is_told_how_many_are_unreviewed(self) -> None:
        body = await service(RecordingAnalytics()).session(uuid7(), user())

        assert [f.sequence_no for f in body.flagged] == [3, 4]
        assert body.summary.endswith("1 high-risk message has no reviewer note yet.")
