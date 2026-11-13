"""Analysis use cases — running the AI pipeline and recording what it said.

This is the orchestration §7.5 of the architecture draws, and the only service
that touches ``app.ai``. It knows the pipeline's *contract* and nothing about
any provider: swapping the mock for MentalBERT changes which pipeline the
composition root hands in, and not one line here.

**The lifecycle (ADR-003).** One analysis is two short transactions with the
inference between them:

1. resolve the model versions, insert a ``PENDING`` prediction, **commit** — the
   attempt now exists and is visible;
2. run the pipeline on a worker thread, holding no database connection;
3. write ``COMPLETED`` with its tokens, or ``FAILED`` with the reason, audit it,
   **commit**.

A provider failure is therefore recorded before the 502 is raised, which is what
makes it auditable rather than merely logged.

**Re-analysis (ADR-009, ADR-036).** At most one live prediction exists per
message per model triple. Analysing a message the current models have already
analysed returns that prediction — a deterministic model asked the same
question twice has nothing new to say, and a second identical row would only
make "the prediction for this message" ambiguous. A *different* model triple
gets a new row; a FAILED attempt is retried with a new row. No row is ever
rewritten.

**Abandoned attempts.** A process that dies mid-inference leaves a ``PENDING``
row behind. After ``PENDING_TIMEOUT`` the next request for that message marks it
``FAILED`` with ``ANALYSIS_ABANDONED`` and tries again, so a crash costs one
timeout rather than blocking the message forever.

**Only SUBJECT turns are analysed.** A counsellor's words run through a distress
model would be attributed to the person being assessed.

**Round trips (M5a, ADR-042).** On a database 195 ms away, waiting is the cost,
not computing. One analysis now makes seven statements where it made fifteen:
the turn, its conversation and its subject arrive in one statement; the PENDING
insert is tried *first*, and the live prediction is read only when it conflicts;
and every transition answers from what it wrote rather than reading it back.
Nothing about *when* things commit changed — PENDING is still committed before
the model runs, and the races are still decided by the same index and the same
conditional updates.

**Conversation batches are bounded by time as well as count (ADR-043).** A turn
is started only while the turns so far suggest it will finish inside
``ANALYSIS_BATCH_BUDGET_MS``, so one request stays inside the web app's timeout
however far away the database is or however slow the model.
"""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from app.ai.pipeline import (
    AnalysisPipeline,
    ComponentIdentity,
    InferenceError,
    PipelineIdentity,
)
from app.core.context import RequestContext
from app.core.enums import ModelKind, PredictionStatus, Speaker
from app.core.exceptions import AIProviderError, ConflictError, ValidationFailedError
from app.core.pagination import Page, PageParams
from app.models.audit_log import AuditAction
from app.models.message import Message
from app.models.model_version import ModelVersion
from app.models.prediction import Prediction
from app.models.user import User
from app.repositories.protocols import (
    MessageRepositoryProtocol,
    ModelIdentity,
    ModelVersionRepositoryProtocol,
    PredictionRepositoryProtocol,
    ResolvedModels,
)
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.analysis import (
    ActiveModels,
    MessageAnalysisOutcome,
    ModelComponent,
    ModelInformation,
    PredictionRead,
    SessionAnalysisProgressRead,
    SessionAnalysisResult,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from app.services.turns import readable_turn

#: How long a PENDING prediction may run before another request may declare it
#: abandoned. Generous: it must exceed the slowest honest inference, and the
#: cost of being too generous is only that a crashed attempt blocks its message
#: for this long.
PENDING_TIMEOUT: Final[timedelta] = timedelta(minutes=5)

#: Error codes stored on FAILED predictions.
INFERENCE_FAILED: Final[str] = "INFERENCE_FAILED"
ANALYSIS_ABANDONED: Final[str] = "ANALYSIS_ABANDONED"

#: Bounds on one conversation re-analysis request (``limit``). The count is a
#: ceiling; the time budget (``ANALYSIS_BATCH_BUDGET_MS``) is what keeps a
#: request inside the web app's timeout. 25 turns at the 6 s each M4 measured on
#: Neon would have taken two and a half minutes (ADR-043).
DEFAULT_SESSION_BATCH: Final[int] = 10
MAX_SESSION_BATCH: Final[int] = 100

#: The budget when none is configured — the default of ``ANALYSIS_BATCH_BUDGET_MS``.
DEFAULT_BATCH_BUDGET: Final[timedelta] = timedelta(seconds=8)


@dataclass(frozen=True, slots=True)
class MessageAnalysis:
    """The result of analysing one message.

    ``created`` is False when the current models had already analysed it and
    the existing prediction was returned — the endpoint answers 200 rather than
    201, the same distinction ADR-027 draws for a replayed append.
    """

    prediction: PredictionRead
    created: bool


@dataclass(frozen=True, slots=True)
class _Attempt:
    prediction: Prediction
    created: bool


class AnalysisService:
    def __init__(
        self,
        *,
        messages: MessageRepositoryProtocol,
        session_service: SessionService,
        predictions: PredictionRepositoryProtocol,
        model_versions: ModelVersionRepositoryProtocol,
        pipeline: AnalysisPipeline,
        audit: AuditService,
        uow: UnitOfWork,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        batch_budget: timedelta = DEFAULT_BATCH_BUDGET,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        self._messages = messages
        self._session_service = session_service
        self._predictions = predictions
        self._model_versions = model_versions
        self._pipeline = pipeline
        self._audit = audit
        self._uow = uow
        self._clock = clock
        self._batch_budget = batch_budget.total_seconds()
        self._timer = timer

    # -------------------------------------------------------------- writes --
    async def analyse_message(
        self, message_id: uuid.UUID, actor: User, context: RequestContext
    ) -> MessageAnalysis:
        """Analyse one turn, or return the analysis the current models already made.

        Raises ``AIProviderError`` (502) if the pipeline fails — after the
        FAILED prediction has been committed, so the failure is on record.
        """
        message = await self._writable_message(message_id, actor)
        if message.speaker is not Speaker.SUBJECT:
            raise ValidationFailedError(
                f"Only SUBJECT turns are analysed; this turn is {message.speaker.value}. "
                "A distress model run over a counsellor's words would attribute them to "
                "the person being assessed.",
                code="MESSAGE_NOT_ANALYSABLE",
            )

        models = await self._resolve_models()
        attempt = await self._attempt(message, models, actor, context)
        prediction = PredictionRead.from_entity(attempt.prediction)

        if prediction.status is PredictionStatus.FAILED:
            reason = prediction.error.message if prediction.error else "unknown failure"
            raise AIProviderError(
                f"The analysis provider failed ({reason}). The attempt is recorded as "
                f"prediction {prediction.id}; analysing the message again retries it."
            )
        return MessageAnalysis(prediction=prediction, created=attempt.created)

    async def analyse_session(
        self,
        session_id: uuid.UUID,
        actor: User,
        context: RequestContext,
        *,
        limit: int = DEFAULT_SESSION_BATCH,
    ) -> SessionAnalysisResult:
        """Analyse up to ``limit`` turns the current models have not, in reading order.

        Bounded on purpose, by count and by time. Inference runs inside the
        request (ADR-003), so an unbounded re-analysis would make the request as
        long as the transcript. A caller loops while ``progress.awaiting`` is
        above zero; turns already done are skipped, so every call is safe to
        repeat.

        **The time budget (ADR-043).** The first turn always runs, so every call
        makes progress. Each later turn starts only if the time spent so far plus
        the slowest turn so far still fits in the budget — so the request ends
        within roughly one turn of it, wherever the database is.

        A provider failure on one turn is recorded and reported in ``outcomes``;
        it does not stop the batch. The batch is the unit of progress, not of
        success.
        """
        if not 1 <= limit <= MAX_SESSION_BATCH:
            raise ValidationFailedError(f"limit must be between 1 and {MAX_SESSION_BATCH}")
        started = self._timer()

        session = await self._session_service.get_entity(session_id, actor)
        ConversationAccessPolicy.assert_writable(session.person, actor)

        models = await self._resolve_models()

        batch = await self._predictions.awaiting_analysis(
            session.id, models.ids, stale_before=self._stale_before(), limit=limit
        )
        outcomes: list[MessageAnalysisOutcome] = []
        slowest = 0.0
        for index, message in enumerate(batch):
            elapsed = self._timer() - started
            if index > 0 and elapsed + slowest > self._batch_budget:
                break
            turn_started = self._timer()
            try:
                attempt = await self._attempt(message, models, actor, context)
            except ConflictError:
                # Another request got there first, or this attempt was
                # abandoned under it. Either way the turn is not ours to report;
                # ``progress`` below says where it stands.
                await self._uow.rollback()
                continue
            finally:
                slowest = max(slowest, self._timer() - turn_started)
            if not attempt.created:
                continue
            outcomes.append(
                MessageAnalysisOutcome(
                    message_id=message.id,
                    sequence_no=message.sequence_no,
                    prediction_id=attempt.prediction.id,
                    status=attempt.prediction.status,
                    error_code=attempt.prediction.error_code,
                )
            )

        # Progress first, then the batch's audit entry, so both share one
        # transaction rather than paying for a second.
        progress = await self._predictions.session_progress(
            session.id, models.ids, stale_before=self._stale_before()
        )
        completed = sum(1 for item in outcomes if item.status is PredictionStatus.COMPLETED)
        failed = len(outcomes) - completed
        if outcomes:
            await self._audit.record(
                action=AuditAction.SESSION_ANALYZED,
                context=context,
                actor_id=actor.id,
                entity_type="conversation_session",
                entity_id=session.id,
                changes={
                    "attempted": len(outcomes),
                    "completed": completed,
                    "failed": failed,
                    "provider": self._pipeline.identity.provider,
                },
            )
            await self._uow.commit()

        return SessionAnalysisResult(
            session_id=session.id,
            attempted=len(outcomes),
            completed=completed,
            failed=failed,
            outcomes=outcomes,
            progress=SessionAnalysisProgressRead.model_validate(progress),
        )

    # --------------------------------------------------------------- reads --
    async def history(
        self, message_id: uuid.UUID, actor: User, params: PageParams
    ) -> Page[PredictionRead]:
        """Every analysis of one turn, newest first, across every model version."""
        message = await self._readable_message(message_id, actor)

        rows, total = await self._predictions.history(message.id, params)
        return Page[PredictionRead].build(
            items=[PredictionRead.from_entity(row) for row in rows],
            params=params,
            total_items=total,
        )

    async def active_models(self) -> ActiveModels:
        """The components ``AI_PROVIDER`` serves, with their rows if they have any.

        Read-only: a component is registered by the first analysis it runs,
        never by someone looking at a settings page.
        """
        identity = self._pipeline.identity
        registered = {
            (row.kind, row.name, row.version): row.id
            for row in await self._model_versions.find(_identities(identity))
        }

        def component(kind: ModelKind, part: ComponentIdentity) -> ModelComponent:
            return ModelComponent(
                kind=kind,
                provider=part.provider,
                name=part.name,
                version=part.version,
                model_version_id=registered.get((kind, part.name, part.version)),
            )

        return ActiveModels(
            provider=identity.provider,
            distress=component(ModelKind.DISTRESS, identity.distress),
            emotion=component(ModelKind.EMOTION, identity.emotion),
            explainability=component(ModelKind.EXPLAINABILITY, identity.explainability),
        )

    def model_information(self) -> ModelInformation:
        """What the running provider says about its models (ADR-080).

        Read from the pipeline built at startup: no database, no file read per
        request, and the same answer until the server restarts with other models.
        """
        return ModelInformation(
            provider=self._pipeline.identity.provider,
            description=self._pipeline.description,
        )

    # ----------------------------------------------------------- internals --
    async def _readable_message(self, message_id: uuid.UUID, actor: User) -> Message:
        """A turn the caller may read, loaded with its conversation in one statement."""
        return await readable_turn(self._messages, self._session_service, message_id, actor)

    async def _writable_message(self, message_id: uuid.UUID, actor: User) -> Message:
        """A turn the caller may read *and* write beneath, or 404/403.

        Analysis creates rows under a subject, so it needs write reach — the
        same rule ``ConversationAccessPolicy`` applies to every other write.
        Unlike an append, it is allowed on a CLOSED conversation: analysing
        does not change the transcript, and re-running an old conversation
        under a new model is exactly what Semester 2 needs to do.
        """
        message = await self._readable_message(message_id, actor)
        ConversationAccessPolicy.assert_writable(message.session.person, actor)
        return message

    async def _resolve_models(self) -> ResolvedModels:
        """The ``model_versions`` rows of the running pipeline, registering them if new.

        One SELECT in the steady state. The INSERT and the activation happen
        only the first time a component runs — not on every analysis, which
        would make every analysis in the system contend for the same three
        rows' locks — and are committed at once when they do, so that a request
        which goes on to write nothing else does not discard them.
        """
        identities = _identities(self._pipeline.identity)
        rows = await self._model_versions.find(identities)
        registered = False
        if len(rows) < len(identities):
            await self._model_versions.insert_missing(identities)
            rows = await self._model_versions.find(identities)
            registered = True

        by_kind: dict[ModelKind, ModelVersion] = {}
        for row in rows:
            current = row
            if not current.is_active:
                current = await self._model_versions.activate(current)
                registered = True
            by_kind[current.kind] = current

        if registered:
            await self._uow.commit()

        return ResolvedModels(
            distress=by_kind[ModelKind.DISTRESS],
            emotion=by_kind[ModelKind.EMOTION],
            explainability=by_kind[ModelKind.EXPLAINABILITY],
        )

    async def _attempt(
        self,
        message: Message,
        models: ResolvedModels,
        actor: User,
        context: RequestContext,
    ) -> _Attempt:
        """One analysis of one message: PENDING → inference → COMPLETED or FAILED.

        The PENDING insert is tried first. Only when it conflicts — the turn
        already has a live prediction under these models — is that prediction
        read, to decide between returning it (COMPLETED), refusing (a fresh
        PENDING), or reaping it and trying again (a stale PENDING). The common
        case, a turn these models have not seen, is one statement rather than
        two (ADR-042); the outcomes are exactly those of reading first.
        """
        pending = await self._predictions.try_add_pending(message.id, models)
        if pending is None:
            live = await self._predictions.get_live(message.id, models.ids)
            if live is not None:
                if live.status is PredictionStatus.COMPLETED:
                    return _Attempt(prediction=live, created=False)
                if live.created_at > self._stale_before():
                    raise _in_progress()
                await self._reap(live, actor, context)
            # Either the live row was just reaped, or it failed between the
            # insert and the read; in both cases the turn is free again.
            pending = await self._predictions.try_add_pending(message.id, models)
            if pending is None:
                # Lost the race to a concurrent analysis of the same message.
                await self._uow.commit()
                winner = await self._predictions.get_live(message.id, models.ids)
                if winner is not None and winner.status is PredictionStatus.COMPLETED:
                    return _Attempt(prediction=winner, created=False)
                raise _in_progress()
        # Visible from here on: a reader sees PENDING, never nothing (ADR-003).
        await self._uow.commit()

        started = time.perf_counter()
        try:
            # A worker thread, so a provider holding the GIL for a forward pass
            # stalls this request and not every other one on the event loop.
            output = await asyncio.to_thread(self._pipeline.run, message.content)
        except InferenceError as exc:
            elapsed_ms = math.ceil((time.perf_counter() - started) * 1000)
            failed = await self._predictions.fail(
                pending, code=INFERENCE_FAILED, message=str(exc), latency_ms=elapsed_ms
            )
            if failed is None:
                await self._uow.commit()
                raise _abandoned() from exc
            await self._record(failed, message, actor, context)
            await self._uow.commit()
            return _Attempt(prediction=failed, created=True)

        completed = await self._predictions.complete(
            pending,
            result=output.result,
            latency_ms=output.latency_ms,
            raw_output=output.diagnostics,
        )
        if completed is None:
            await self._uow.commit()
            raise _abandoned()
        await self._record(completed, message, actor, context)
        await self._uow.commit()
        return _Attempt(prediction=completed, created=True)

    async def _reap(self, stale: Prediction, actor: User, context: RequestContext) -> None:
        """Fail an attempt that has been PENDING longer than ``PENDING_TIMEOUT``."""
        reaped = await self._predictions.fail(
            stale,
            code=ANALYSIS_ABANDONED,
            message=(
                f"Still PENDING after {int(PENDING_TIMEOUT.total_seconds())} seconds; the "
                "process running it most likely stopped. Superseded by a new attempt."
            ),
            latency_ms=None,
        )
        if reaped is not None:
            await self._audit.record(
                action=AuditAction.MESSAGE_ANALYZED,
                context=context,
                actor_id=actor.id,
                entity_type="message",
                entity_id=stale.message_id,
                changes={
                    "prediction_id": str(stale.id),
                    "status": PredictionStatus.FAILED.value,
                    "error_code": ANALYSIS_ABANDONED,
                },
            )

    async def _record(
        self, prediction: Prediction, message: Message, actor: User, context: RequestContext
    ) -> None:
        """Audit one terminal prediction.

        The outcome and the model, never the result: the audit trail says that
        a turn was analysed and by what, not what the model concluded about the
        person — that belongs to the prediction, behind the same access rules
        as the message itself.
        """
        changes: dict[str, object] = {
            "prediction_id": str(prediction.id),
            "session_id": str(message.session_id),
            "status": prediction.status.value,
            "provider": self._pipeline.identity.provider,
            "latency_ms": prediction.latency_ms,
        }
        if prediction.error_code:
            changes["error_code"] = prediction.error_code
        await self._audit.record(
            action=AuditAction.MESSAGE_ANALYZED,
            context=context,
            actor_id=actor.id,
            entity_type="message",
            entity_id=message.id,
            changes=changes,
        )

    def _stale_before(self) -> datetime:
        return self._clock() - PENDING_TIMEOUT


def _identities(identity: PipelineIdentity) -> list[ModelIdentity]:
    return [
        ModelIdentity(ModelKind.DISTRESS, *_parts(identity.distress)),
        ModelIdentity(ModelKind.EMOTION, *_parts(identity.emotion)),
        ModelIdentity(ModelKind.EXPLAINABILITY, *_parts(identity.explainability)),
    ]


def _parts(component: ComponentIdentity) -> tuple[str, str, str]:
    return component.provider, component.name, component.version


def _in_progress() -> ConflictError:
    return ConflictError(
        "This message is being analysed by another request. Read it again in a moment.",
        code="ANALYSIS_IN_PROGRESS",
    )


def _abandoned() -> ConflictError:
    return ConflictError(
        f"The analysis took longer than {int(PENDING_TIMEOUT.total_seconds())} seconds and "
        "was declared abandoned by another request. Analyse the message again.",
        code="ANALYSIS_ABANDONED",
    )
