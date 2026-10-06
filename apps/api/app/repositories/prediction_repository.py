"""Data access for predictions and their explanation tokens.

The write methods here are shaped by ADR-009 more than by convenience. There is
no ``update``: a prediction is inserted ``PENDING`` by ``try_add_pending`` and
leaves that state exactly once, through ``complete`` or ``fail``, each of which
only ever touches a row that is still ``PENDING``. The database triggers from
migration ``0004`` refuse anything else, so these methods are written to never
ask for it.

**Writes answer from what they wrote (M5a, ADR-042).** Each transition returns
the prediction as it now stands without reading it back: the columns the
database generates come back through ``RETURNING`` in the same statement, the
tokens are the ones just written, and the three model versions are the rows the
caller resolved. Reading back cost two statements per transition — about 0.8 s
per transition on Neon — to learn what was already known. The returned object is
*transient*: built in memory, never added to the session, so nothing can flush
it over a row the triggers protect. The byte-for-byte equality of a returned
prediction and the same prediction read back later is asserted against
PostgreSQL in ``tests/integration/test_analysis_flow.py``.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    column,
    exists,
    func,
    insert,
    select,
    text,
    true,
    update,
    values,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import joinedload, selectinload

from app.ai.contracts import AnalysisResult
from app.core.enums import PredictionStatus, Speaker
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.models.message import Message
from app.models.prediction import Prediction, PredictionToken
from app.repositories.base import BaseRepository
from app.repositories.protocols import ModelVersionIds, ResolvedModels, SessionAnalysisProgress

#: The predicate of ``uq_predictions_live_per_models``, repeated verbatim so
#: PostgreSQL can infer that index as the ``ON CONFLICT`` arbiter.
_LIVE_PREDICATE = text("status IN ('PENDING', 'COMPLETED')")


class PredictionRepository(BaseRepository[Prediction]):
    model = Prediction

    # ----------------------------------------------------------------- reads --
    async def get_live(self, message_id: uuid.UUID, models: ModelVersionIds) -> Prediction | None:
        """The ``PENDING`` or ``COMPLETED`` prediction for this message and model triple.

        ``populate_existing`` because the terminal transitions are bulk UPDATEs,
        which do not refresh an instance already in the identity map; without
        it, a caller could be handed a stale ``PENDING`` copy.
        """
        query = _detailed().where(
            Prediction.message_id == message_id,
            _bound_to(models),
            Prediction.status.in_((PredictionStatus.PENDING, PredictionStatus.COMPLETED)),
        )
        query = query.execution_options(populate_existing=True)
        return (await self.session.execute(query)).unique().scalar_one_or_none()

    async def history(
        self, message_id: uuid.UUID, params: PageParams
    ) -> tuple[list[Prediction], int]:
        """Every prediction ever made for one message, newest first."""
        total = (
            await self.session.execute(
                select(func.count())
                .select_from(Prediction)
                .where(Prediction.message_id == message_id)
            )
        ).scalar_one()
        query = (
            _detailed()
            .where(Prediction.message_id == message_id)
            .order_by(Prediction.created_at.desc(), Prediction.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        rows = (await self.session.execute(query)).unique().scalars().all()
        return list(rows), int(total)

    async def latest_for_messages(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, Prediction]:
        """The most recent prediction of each message, whatever its status.

        ``DISTINCT ON`` walks ``ix_predictions_message_created`` once per
        message rather than sorting every prediction the slice has ever had.
        """
        if not message_ids:
            return {}
        query = (
            _detailed()
            .where(Prediction.message_id.in_(message_ids))
            .distinct(Prediction.message_id)
            .order_by(Prediction.message_id, Prediction.created_at.desc(), Prediction.id.desc())
        )
        rows = (await self.session.execute(query)).unique().scalars().all()
        return {row.message_id: row for row in rows}

    async def awaiting_analysis(
        self,
        session_id: uuid.UUID,
        models: ModelVersionIds,
        *,
        stale_before: datetime,
        limit: int,
    ) -> list[Message]:
        """Subject turns with no live prediction under these models, in reading order.

        A ``PENDING`` prediction older than ``stale_before`` does not count as
        live: its analysis was abandoned, and the turn is due another attempt.
        """
        query = (
            select(Message)
            .where(
                Message.session_id == session_id,
                Message.deleted_at.is_(None),
                Message.speaker == Speaker.SUBJECT,
                ~_has_completed(models),
                ~_has_fresh_pending(models, stale_before),
            )
            .order_by(Message.sequence_no.asc())
            .limit(limit)
        )
        return list((await self.session.execute(query)).scalars().all())

    async def session_progress(
        self, session_id: uuid.UUID, models: ModelVersionIds, *, stale_before: datetime
    ) -> SessionAnalysisProgress:
        """How much of a conversation the current models have analysed, in one query."""
        is_subject = Message.speaker == Speaker.SUBJECT
        completed = _has_completed(models)
        pending = _has_fresh_pending(models, stale_before)
        query = select(
            func.count().filter(is_subject),
            func.count().filter(and_(is_subject, completed)),
            func.count().filter(and_(is_subject, ~completed, pending)),
            func.count().filter(~is_subject),
        ).where(Message.session_id == session_id, Message.deleted_at.is_(None))
        subject, up_to_date, in_progress, other = (await self.session.execute(query)).one()
        return SessionAnalysisProgress(
            subject_messages=int(subject),
            up_to_date=int(up_to_date),
            in_progress=int(in_progress),
            awaiting=int(subject) - int(up_to_date) - int(in_progress),
            other_speakers=int(other),
        )

    # ---------------------------------------------------------------- writes --
    async def try_add_pending(
        self, message_id: uuid.UUID, models: ResolvedModels
    ) -> Prediction | None:
        """Insert a ``PENDING`` prediction, or return ``None`` if one is already live.

        ``ON CONFLICT DO NOTHING`` against the partial unique index rather than
        check-then-insert. Two concurrent analyses of one message both pass any
        check made before the insert; only the index can decide between them,
        and doing it in the statement keeps the loser's transaction usable
        instead of aborting it with a unique violation.
        """
        ids = models.ids
        prediction_id = uuid7()
        statement = (
            pg_insert(Prediction)
            .values(
                id=prediction_id,
                message_id=message_id,
                distress_model_version_id=ids.distress,
                emotion_model_version_id=ids.emotion,
                explainability_model_version_id=ids.explainability,
                status=PredictionStatus.PENDING,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    Prediction.message_id,
                    Prediction.distress_model_version_id,
                    Prediction.emotion_model_version_id,
                    Prediction.explainability_model_version_id,
                ],
                index_where=_LIVE_PREDICATE,
            )
            .returning(Prediction.created_at)
        )
        created_at = (await self.session.execute(statement)).scalar_one_or_none()
        if created_at is None:
            return None
        pending = Prediction(
            id=prediction_id,
            message_id=message_id,
            distress_model_version_id=ids.distress,
            emotion_model_version_id=ids.emotion,
            explainability_model_version_id=ids.explainability,
            status=PredictionStatus.PENDING,
            risk_level=None,
            risk_confidence=None,
            primary_emotion=None,
            emotion_confidence=None,
            latency_ms=None,
            error_code=None,
            error_message=None,
            raw_output=None,
            created_at=created_at,
            completed_at=None,
        )
        pending.tokens = []
        pending.distress_model = models.distress
        pending.emotion_model = models.emotion
        pending.explainability_model = models.explainability
        return pending

    async def complete(
        self,
        pending: Prediction,
        *,
        result: AnalysisResult,
        latency_ms: int,
        raw_output: dict[str, Any],
    ) -> Prediction | None:
        """Record a successful analysis, or return ``None`` if it was abandoned meanwhile.

        Two statements, and the order is the trigger's: tokens are admitted only
        while their prediction is still pending, so they go first.

        1. The tokens are inserted by ``INSERT … SELECT`` from a sub-select that
           takes ``FOR UPDATE`` on the prediction *and* requires it to be
           ``PENDING``. If another request has already failed it as abandoned,
           the sub-select is empty and nothing is inserted; if not, the row is
           now locked by this transaction and cannot be reaped underneath it.
        2. The status moves by an ``UPDATE`` conditional on ``PENDING``, with
           ``RETURNING``. No row back means the attempt was abandoned, and the
           caller discards the result — it is never written over a terminal row.

        This replaces a separate ``SELECT … FOR UPDATE`` and two read-backs: five
        statements become two, with the same guarantee (ADR-035, ADR-042).
        """
        if result.explainability:
            locked = (
                select(Prediction.id)
                .where(Prediction.id == pending.id, Prediction.status == PredictionStatus.PENDING)
                .with_for_update()
                .subquery("locked")
            )
            rows = values(
                column("id", PredictionToken.__table__.c.id.type),
                column("position", PredictionToken.__table__.c.position.type),
                column("word", PredictionToken.__table__.c.word.type),
                column("weight", PredictionToken.__table__.c.weight.type),
                column("type", PredictionToken.__table__.c.type.type),
                name="token",
            ).data(
                [
                    (uuid7(), position, token.word, token.weight, token.type)
                    for position, token in enumerate(result.explainability)
                ]
            )
            await self.session.execute(
                insert(PredictionToken).from_select(
                    ["id", "prediction_id", "position", "word", "weight", "type"],
                    select(
                        rows.c.id,
                        locked.c.id,
                        rows.c.position,
                        rows.c.word,
                        rows.c.weight,
                        rows.c.type,
                    ).select_from(locked.join(rows, true())),
                )
            )

        completed_at = (
            await self.session.execute(
                update(Prediction)
                .where(Prediction.id == pending.id, Prediction.status == PredictionStatus.PENDING)
                .values(
                    status=PredictionStatus.COMPLETED,
                    risk_level=result.risk_level,
                    risk_confidence=result.risk_confidence,
                    primary_emotion=result.primary_emotion,
                    emotion_confidence=result.emotion_confidence,
                    latency_ms=latency_ms,
                    raw_output=raw_output,
                    completed_at=func.now(),
                )
                .returning(Prediction.completed_at)
                .execution_options(synchronize_session=False)
            )
        ).scalar_one_or_none()
        if completed_at is None:
            return None

        completed = _transient_copy(
            pending,
            status=PredictionStatus.COMPLETED,
            risk_level=result.risk_level,
            risk_confidence=result.risk_confidence,
            primary_emotion=result.primary_emotion,
            emotion_confidence=result.emotion_confidence,
            latency_ms=latency_ms,
            raw_output=raw_output,
            completed_at=completed_at,
        )
        completed.tokens = [
            PredictionToken(
                prediction_id=pending.id,
                position=position,
                word=token.word,
                weight=token.weight,
                type=token.type,
            )
            for position, token in enumerate(result.explainability)
        ]
        return completed

    async def fail(
        self,
        prediction: Prediction,
        *,
        code: str,
        message: str,
        latency_ms: int | None,
    ) -> Prediction | None:
        """Record a failure, or return ``None`` if the row was no longer pending.

        Conditional on ``status = 'PENDING'`` in the statement itself, so two
        requests reaping the same abandoned prediction cannot both succeed: the
        second waits for the first's row lock, re-evaluates the condition, and
        matches nothing.

        ``prediction`` must carry its three model versions, as everything this
        repository returns does; the failed prediction is answered from it and
        the ``RETURNING`` clause, without a read-back.
        """
        completed_at = (
            await self.session.execute(
                update(Prediction)
                .where(
                    Prediction.id == prediction.id,
                    Prediction.status == PredictionStatus.PENDING,
                )
                .values(
                    status=PredictionStatus.FAILED,
                    error_code=code,
                    error_message=message,
                    latency_ms=latency_ms,
                    completed_at=func.now(),
                )
                .returning(Prediction.completed_at)
                .execution_options(synchronize_session=False)
            )
        ).scalar_one_or_none()
        if completed_at is None:
            return None
        failed = _transient_copy(
            prediction,
            status=PredictionStatus.FAILED,
            error_code=code,
            error_message=message,
            latency_ms=latency_ms,
            completed_at=completed_at,
        )
        failed.tokens = []
        return failed


def _transient_copy(source: Prediction, **changes: Any) -> Prediction:
    """A new, never-persisted ``Prediction`` with ``source``'s columns and ``changes``.

    Never a mutation of ``source``: that may be a persistent row in the session,
    and a dirty attribute on it would be flushed as an UPDATE the immutability
    trigger refuses.
    """
    columns = {attr.key: getattr(source, attr.key) for attr in Prediction.__mapper__.column_attrs}
    columns.update(changes)
    copy = Prediction(**columns)
    copy.distress_model = source.distress_model
    copy.emotion_model = source.emotion_model
    copy.explainability_model = source.explainability_model
    return copy


def _detailed() -> Select[tuple[Prediction]]:
    return select(Prediction).options(
        selectinload(Prediction.tokens),
        joinedload(Prediction.distress_model),
        joinedload(Prediction.emotion_model),
        joinedload(Prediction.explainability_model),
    )


def _bound_to(models: ModelVersionIds) -> ColumnElement[bool]:
    return and_(
        Prediction.distress_model_version_id == models.distress,
        Prediction.emotion_model_version_id == models.emotion,
        Prediction.explainability_model_version_id == models.explainability,
    )


def _has_completed(models: ModelVersionIds) -> ColumnElement[bool]:
    return exists().where(
        Prediction.message_id == Message.id,
        _bound_to(models),
        Prediction.status == PredictionStatus.COMPLETED,
    )


def _has_fresh_pending(models: ModelVersionIds, stale_before: datetime) -> ColumnElement[bool]:
    return exists().where(
        Prediction.message_id == Message.id,
        _bound_to(models),
        Prediction.status == PredictionStatus.PENDING,
        Prediction.created_at >= stale_before,
    )
