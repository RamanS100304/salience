"""AnalysisService rules, against in-memory repositories and a scripted provider.

These pin the behaviour the analysis workspace in M5 will build on: when a
prediction is created and when an existing one is returned, what a failure
leaves behind, how an abandoned attempt is recovered, and who may do any of it.
The real-database versions of the concurrency rules are in
``tests/integration/test_analysis_flow.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.core.enums import ModelKind, PredictionStatus, SessionStatus, Speaker
from app.core.exceptions import (
    AIProviderError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.models.message import Message
from app.services.analysis_service import (
    ANALYSIS_ABANDONED,
    DEFAULT_BATCH_BUDGET,
    DEFAULT_SESSION_BATCH,
    INFERENCE_FAILED,
    PENDING_TIMEOUT,
    AnalysisService,
)
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from tests.factories.analysis_fakes import (
    FakeModelVersionRepository,
    FakePredictionRepository,
    ScriptedProvider,
)
from tests.factories.conversation_builders import (
    SYSTEM,
    make_message,
    make_person,
    make_session,
    make_user,
)
from tests.factories.conversation_fakes import (
    FakeConversationSessionRepository,
    FakeMessageRepository,
    FakePersonRepository,
)
from tests.factories.fakes import FakeAuditRepository, FakeUnitOfWork


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 6, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class World:
    """One researcher, one subject, one conversation, and the service over them."""

    def __init__(
        self,
        *,
        turns: list[tuple[Speaker, str]] | None = None,
        status: SessionStatus = SessionStatus.ACTIVE,
        provider: ScriptedProvider | None = None,
    ) -> None:
        self.owner = make_user()
        self.person = make_person(owner=self.owner)
        self.session = make_session(person=self.person, status=status)
        self.messages: list[Message] = [
            make_message(session=self.session, sequence_no=index, speaker=speaker, content=text)
            for index, (speaker, text) in enumerate(
                turns or [(Speaker.SUBJECT, "I feel trapped")], start=1
            )
        ]
        self.clock = Clock()
        self.provider = provider or ScriptedProvider()

        self.person_repo = FakePersonRepository([self.person])
        self.session_repo = FakeConversationSessionRepository(
            [self.session],  # type: ignore[list-item]
            persons=self.person_repo,  # type: ignore[arg-type]
        )
        self.message_repo = FakeMessageRepository(self.messages, sessions=self.session_repo)
        self.model_repo = FakeModelVersionRepository()
        self.prediction_repo = FakePredictionRepository(
            self.message_repo, self.model_repo, clock=self.clock
        )
        self.audit_repo = FakeAuditRepository()
        self.uow = FakeUnitOfWork()
        self.service = self.build(self.provider)

    def build(
        self,
        provider: ScriptedProvider,
        name: str = "scripted",
        *,
        budget: timedelta = DEFAULT_BATCH_BUDGET,
        timer: Callable[[], float] | None = None,
    ) -> AnalysisService:
        audit = AuditService(self.audit_repo)
        extra: dict[str, Any] = {} if timer is None else {"timer": timer}
        return AnalysisService(
            messages=self.message_repo,
            session_service=SessionService(self.session_repo, self.person_repo, audit, self.uow),  # type: ignore[arg-type]
            predictions=self.prediction_repo,
            model_versions=self.model_repo,
            pipeline=provider.pipeline(name),
            audit=audit,
            uow=self.uow,
            clock=self.clock,
            batch_budget=budget,
            **extra,
        )

    @property
    def turn(self) -> Message:
        return self.messages[0]

    def rows(self, message: Message | None = None) -> list[Any]:
        target = (message or self.turn).id
        return [p for p in self.prediction_repo.rows if p.message_id == target]


# ------------------------------------------------------------------ analyse --
class TestAnalysingOneMessage:
    async def test_a_subject_turn_gets_a_completed_prediction(self) -> None:
        world = World()

        outcome = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert outcome.created is True
        prediction = outcome.prediction
        assert prediction.status is PredictionStatus.COMPLETED
        assert prediction.result is not None
        assert prediction.result.risk_level == "High"
        assert prediction.result.primary_emotion == "Despair"
        assert [t.word for t in prediction.result.explainability] == ["I"]
        assert prediction.models.distress.name == "scripted-distress"
        assert prediction.error is None

    async def test_the_pending_row_is_committed_before_the_model_runs(self) -> None:
        """ADR-003: a reader sees PENDING while inference runs, never nothing."""
        world = World()
        seen: list[tuple[str, int]] = []
        world.provider.during_inference = lambda: seen.append(
            (world.rows()[0].status.value, world.uow.commits)
        )

        await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        status, commits_so_far = seen[0]
        assert status == "PENDING"
        assert commits_so_far >= 1
        assert world.uow.commits > commits_so_far

    async def test_the_same_models_never_analyse_a_turn_twice(self) -> None:
        world = World()
        first = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        second = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert second.created is False
        assert second.prediction == first.prediction
        assert world.provider.calls == 1
        assert len(world.rows()) == 1

    async def test_only_subject_turns_are_analysed(self) -> None:
        world = World(turns=[(Speaker.COUNSELOR, "How are you?"), (Speaker.SYSTEM, "Paused")])

        for message in world.messages:
            with pytest.raises(ValidationFailedError) as caught:
                await world.service.analyse_message(message.id, world.owner, SYSTEM)
            assert caught.value.code == "MESSAGE_NOT_ANALYSABLE"
        assert world.provider.calls == 0

    async def test_a_closed_conversation_can_be_analysed(self) -> None:
        world = World(status=SessionStatus.CLOSED)

        outcome = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert outcome.prediction.status is PredictionStatus.COMPLETED

    async def test_it_audits_the_outcome_once(self) -> None:
        world = World()

        await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert world.audit_repo.actions() == [AuditAction.MESSAGE_ANALYZED]
        entry = world.audit_repo.entries[0]
        assert entry.entity_id == world.turn.id
        assert entry.changes["status"] == "COMPLETED"
        assert "result" not in entry.changes
        assert "risk_level" not in entry.changes

    async def test_a_deleted_or_unknown_turn_is_not_found(self) -> None:
        world = World()
        world.turn.deleted_at = datetime.now(UTC)

        with pytest.raises(NotFoundError):
            await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)


# ---------------------------------------------------------------- failures --
class TestProviderFailure:
    async def test_the_failed_attempt_is_recorded_and_committed_before_the_502(self) -> None:
        world = World()
        world.provider.fail_with = RuntimeError("model weights missing")

        with pytest.raises(AIProviderError) as caught:
            await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        (row,) = world.rows()
        assert row.status is PredictionStatus.FAILED
        assert row.error_code == INFERENCE_FAILED
        assert "distress stage failed: RuntimeError: model weights missing" in row.error_message
        assert row.latency_ms is not None
        assert str(row.id) in caught.value.detail
        assert caught.value.status_code == 502
        assert caught.value.code == "AI_PROVIDER_ERROR"
        assert world.audit_repo.entries[-1].changes["error_code"] == INFERENCE_FAILED
        assert world.uow.commits >= 2

    async def test_a_failure_is_retried_with_a_new_row_and_kept_on_record(self) -> None:
        world = World()
        world.provider.fail_with = RuntimeError("transient")
        with pytest.raises(AIProviderError):
            await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        world.provider.fail_with = None
        outcome = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert outcome.created is True
        assert [row.status for row in world.rows()] == [
            PredictionStatus.FAILED,
            PredictionStatus.COMPLETED,
        ]


# ------------------------------------------------------------- re-analysis --
class TestANewModelVersion:
    async def test_new_models_add_a_prediction_and_leave_the_old_one_untouched(self) -> None:
        world = World()
        old = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)
        before = world.rows()[0].__dict__.copy()

        upgraded = world.build(ScriptedProvider(version="2.0.0", risk_level="Low"))
        new = await upgraded.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert new.created is True
        assert new.prediction.id != old.prediction.id
        assert new.prediction.models.distress.version == "2.0.0"
        assert new.prediction.result is not None
        assert new.prediction.result.risk_level == "Low"
        original = world.rows()[0]
        assert {k: v for k, v in original.__dict__.items() if not k.startswith("_")} == {
            k: v for k, v in before.items() if not k.startswith("_")
        }

    async def test_the_running_models_become_the_active_ones(self) -> None:
        world = World()
        await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)
        upgraded = world.build(ScriptedProvider(version="2.0.0"))
        await upgraded.analyse_message(world.turn.id, world.owner, SYSTEM)

        for kind in ModelKind:
            active = world.model_repo.active(kind)
            assert active is not None
            assert active.version == "2.0.0"
        assert len(world.model_repo.rows) == 6

    async def test_active_models_reports_registration_without_causing_it(self) -> None:
        world = World()

        before = await world.service.active_models()
        assert before.provider == "scripted"
        assert before.distress.model_version_id is None
        assert world.model_repo.rows == []

        await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)
        after = await world.service.active_models()
        assert after.distress.model_version_id is not None
        assert after.explainability.name == "scripted-explainer"


# ------------------------------------------------------- abandoned attempts --
class TestAbandonedAttempts:
    async def _strand(self, world: World) -> None:
        """Leave a PENDING row behind, as a process killed mid-inference would."""
        models = await world.service._resolve_models()
        await world.prediction_repo.try_add_pending(world.turn.id, models)

    async def test_a_fresh_pending_attempt_is_reported_as_in_progress(self) -> None:
        world = World()
        await self._strand(world)

        with pytest.raises(ConflictError) as caught:
            await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert caught.value.code == "ANALYSIS_IN_PROGRESS"
        assert world.provider.calls == 0

    async def test_a_stale_pending_attempt_is_failed_and_replaced(self) -> None:
        world = World()
        await self._strand(world)
        world.clock.now += PENDING_TIMEOUT + timedelta(seconds=1)

        outcome = await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert outcome.created is True
        stale, fresh = world.rows()
        assert stale.status is PredictionStatus.FAILED
        assert stale.error_code == ANALYSIS_ABANDONED
        assert fresh.status is PredictionStatus.COMPLETED

    async def test_an_attempt_abandoned_underneath_does_not_overwrite_the_reaper(self) -> None:
        """If this request's own attempt outlives the timeout and another request
        fails it, the late result is discarded rather than written over a
        terminal row — and the caller is told why."""
        world = World()

        def reaped_meanwhile() -> None:
            row = world.rows()[0]
            row.status = PredictionStatus.FAILED
            row.error_code = ANALYSIS_ABANDONED

        world.provider.during_inference = reaped_meanwhile

        with pytest.raises(ConflictError) as caught:
            await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)

        assert caught.value.code == "ANALYSIS_ABANDONED"
        (row,) = world.rows()
        assert row.status is PredictionStatus.FAILED
        assert row.risk_level is None


# ----------------------------------------------------- conversation batches --
class TestConversationReanalysis:
    def world(self) -> World:
        return World(
            turns=[
                (Speaker.SUBJECT, "one"),
                (Speaker.COUNSELOR, "two"),
                (Speaker.SUBJECT, "three"),
                (Speaker.SUBJECT, "four"),
                (Speaker.SYSTEM, "five"),
                (Speaker.SUBJECT, "six"),
            ]
        )

    async def test_a_batch_analyses_subject_turns_in_reading_order(self) -> None:
        world = self.world()

        result = await world.service.analyse_session(world.session.id, world.owner, SYSTEM, limit=2)

        assert [o.sequence_no for o in result.outcomes] == [1, 3]
        assert (result.attempted, result.completed, result.failed) == (2, 2, 0)
        assert result.progress.model_dump() == {
            "subject_messages": 4,
            "up_to_date": 2,
            "in_progress": 0,
            "awaiting": 2,
            "other_speakers": 2,
        }

    async def test_repeating_it_finishes_the_conversation_and_then_does_nothing(self) -> None:
        world = self.world()
        await world.service.analyse_session(world.session.id, world.owner, SYSTEM, limit=2)
        second = await world.service.analyse_session(world.session.id, world.owner, SYSTEM)
        third = await world.service.analyse_session(world.session.id, world.owner, SYSTEM)

        assert [o.sequence_no for o in second.outcomes] == [4, 6]
        assert third.attempted == 0
        assert third.progress.awaiting == 0
        assert world.provider.calls == 4

    async def test_a_failure_is_an_outcome_not_an_exception(self) -> None:
        world = self.world()
        world.provider.fail_with = RuntimeError("down")

        result = await world.service.analyse_session(world.session.id, world.owner, SYSTEM)

        assert result.failed == 4
        assert {o.error_code for o in result.outcomes} == {INFERENCE_FAILED}
        assert result.progress.awaiting == 4

    async def test_it_audits_the_batch_once_and_each_turn_once(self) -> None:
        world = self.world()

        await world.service.analyse_session(world.session.id, world.owner, SYSTEM)

        actions = world.audit_repo.actions()
        assert actions.count(AuditAction.MESSAGE_ANALYZED) == 4
        assert actions[-1] == AuditAction.SESSION_ANALYZED

    async def test_an_empty_batch_is_not_audited(self) -> None:
        world = World(turns=[(Speaker.COUNSELOR, "only the counsellor spoke")])

        result = await world.service.analyse_session(world.session.id, world.owner, SYSTEM)

        assert result.attempted == 0
        assert world.audit_repo.actions() == []

    @pytest.mark.parametrize("limit", [0, 101])
    async def test_the_batch_size_is_bounded(self, limit: int) -> None:
        world = self.world()
        with pytest.raises(ValidationFailedError):
            await world.service.analyse_session(world.session.id, world.owner, SYSTEM, limit=limit)


class TestTheTimeBudget:
    """ADR-043: a batch starts a turn only while the turns so far say it will fit."""

    def world(self, *, budget_seconds: float, turn_seconds: float) -> tuple[World, AnalysisService]:
        world = World(turns=[(Speaker.SUBJECT, f"turn {n}") for n in range(1, 7)])
        clock = [0.0]

        def one_turn() -> None:
            clock[0] += turn_seconds

        world.provider.during_inference = one_turn
        service = world.build(
            world.provider, budget=timedelta(seconds=budget_seconds), timer=lambda: clock[0]
        )
        return world, service

    async def test_turns_stop_starting_once_the_next_would_overrun(self) -> None:
        world, service = self.world(budget_seconds=8, turn_seconds=3)

        result = await service.analyse_session(world.session.id, world.owner, SYSTEM, limit=6)

        # 3 s, then 6 s; a third would end at 9 s, past the 8 s budget.
        assert result.attempted == 2
        assert result.progress.awaiting == 4

    async def test_the_first_turn_always_runs_so_every_call_progresses(self) -> None:
        world, service = self.world(budget_seconds=1, turn_seconds=5)

        result = await service.analyse_session(world.session.id, world.owner, SYSTEM, limit=6)

        assert result.attempted == 1

    async def test_a_fast_model_is_bounded_by_the_count_alone(self) -> None:
        world, service = self.world(budget_seconds=8, turn_seconds=0.01)

        result = await service.analyse_session(world.session.id, world.owner, SYSTEM, limit=4)

        assert result.attempted == 4

    def test_the_default_count_is_a_ceiling_not_a_promise(self) -> None:
        """25 turns at the 6 s M4 measured on Neon was two and a half minutes."""
        assert DEFAULT_SESSION_BATCH == 10
        assert DEFAULT_BATCH_BUDGET.total_seconds() == 8


# ------------------------------------------------------------------- reads --
class TestHistory:
    async def test_history_is_newest_first_across_versions(self) -> None:
        world = World()
        await world.service.analyse_message(world.turn.id, world.owner, SYSTEM)
        world.clock.now += timedelta(seconds=1)
        await world.build(ScriptedProvider(version="2")).analyse_message(
            world.turn.id, world.owner, SYSTEM
        )

        page = await world.service.history(world.turn.id, world.owner, PageParams())

        assert page.meta.total_items == 2
        assert [p.models.distress.version for p in page.items] == ["2", "1.0.0"]


# ------------------------------------------------------------------- roles --
class TestWhoMayAnalyse:
    async def test_a_researcher_cannot_reach_another_researchers_subject(self) -> None:
        world = World()
        with pytest.raises(NotFoundError) as analysing:
            await world.service.analyse_message(world.turn.id, make_user(), SYSTEM)
        with pytest.raises(NotFoundError) as reading:
            await world.service.history(world.turn.id, make_user(), PageParams())

        # The turn's own code, exactly as for a turn that does not exist — not
        # the conversation's, which would confirm the turn is real (M5a).
        assert analysing.value.code == reading.value.code == "MESSAGE_NOT_FOUND"

    async def test_a_reviewer_reads_but_cannot_analyse_even_past_the_route_guard(self) -> None:
        """The route refuses a Reviewer first (no ANALYSIS_RUN). This is the
        second layer, which must hold on its own (§6.3)."""
        world = World()
        reviewer = make_user(role=Role.REVIEWER)

        with pytest.raises(AuthorizationError):
            await world.service.analyse_message(world.turn.id, reviewer, SYSTEM)
        with pytest.raises(AuthorizationError):
            await world.service.analyse_session(world.session.id, reviewer, SYSTEM)
        page = await world.service.history(world.turn.id, reviewer, PageParams())
        assert page.items == []

    async def test_an_admin_analyses_anyone_s_subject(self) -> None:
        world = World()
        outcome = await world.service.analyse_message(
            world.turn.id, make_user(role=Role.ADMIN), SYSTEM
        )
        assert outcome.created is True
