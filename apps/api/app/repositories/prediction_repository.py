"""Data access for predictions and their explanation tokens.

The write methods here are shaped by ADR-009 more than by convenience. There is
no ``update``: a prediction is inserted ``PENDING`` by ``try_add_pending`` and
leaves that state exactly once, through ``complete`` or ``fail``, each of which
only ever touches a row that is still ``PENDING``. The database triggers from
migration ``0004`` refuse anything else, so these methods are written to never
ask for it.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import joinedload, selectinload

from app.ai.contracts import AnalysisResult
from app.core.enums import PredictionStatus, Speaker
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.models.message import Message
from app.models.prediction import Prediction, PredictionToken
from app.repositories.base import BaseRepository
from app.repositories.protocols import ModelVersionIds, SessionAnalysisProgress

#: The predicate of ``uq_predictions_live_per_models``, repeated verbatim so
#: PostgreSQL can infer that index as the ``ON CONFLICT`` arbiter.
_LIVE_PREDICATE = text("status IN ('PENDING', 'COMPLETED')")


class PredictionRepository(BaseRepository[Prediction]):
    model = Prediction

    # ----------------------------------------------------------------- reads --
    async def get_detailed(self, prediction_id: uuid.UUID) -> Prediction | None:
        """One prediction with its tokens and all three model versions loaded.

        ``populate_existing`` because the terminal transition is written with a
        bulk UPDATE, which does not refresh an instance already in the identity
        map; without it, a caller could serialise the stale ``PENDING`` copy.
        """
        query = _detailed().where(Prediction.id == prediction_id)
        query = query.execution_options(populate_existing=True)
        return (await self.session.execute(query)).unique().scalar_one_or_none()

    async def get_live(self, message_id: uuid.UUID, models: ModelVersionIds) -> Prediction | None:
        """The ``PENDING`` or ``COMPLETED`` prediction for this message and model triple."""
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
        self, message_id: uuid.UUID, models: ModelVersionIds
    ) -> Prediction | None:
        """Insert a ``PENDING`` prediction, or return ``None`` if one is already live.

        ``ON CONFLICT DO NOTHING`` against the partial unique index rather than
        check-then-insert. Two concurrent analyses of one message both pass any
        check made before the insert; only the index can decide between them,
        and doing it in the statement keeps the loser's transaction usable
        instead of aborting it with a unique violation.
        """
        statement = (
            pg_insert(Prediction)
            .values(
                id=uuid7(),
                message_id=message_id,
                distress_model_version_id=models.distress,
                emotion_model_version_id=models.emotion,
                explainability_model_version_id=models.explainability,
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
            .returning(Prediction.id)
        )
        inserted = (await self.session.execute(statement)).scalar_one_or_none()
        if inserted is None:
            return None
        return await self.get_detailed(inserted)

    async def complete(
        self,
        prediction_id: uuid.UUID,
        *,
        result: AnalysisResult,
        latency_ms: int,
        raw_output: dict[str, Any],
    ) -> Prediction | None:
        """Record a successful analysis, or return ``None`` if it was abandoned meanwhile.

        The row is locked first. If it is no longer ``PENDING`` — the analysis
        outlived the stale-pending timeout and another request failed it — the
        result is discarded rather than written over a terminal row, which the
        trigger would refuse anyway.

        Tokens are written *before* the status changes, because the token trigger
        only admits an explanation for a prediction that is still pending.
        """
        status = (
            await self.session.execute(
                select(Prediction.status).where(Prediction.id == prediction_id).with_for_update()
            )
        ).scalar_one_or_none()
        if status is not PredictionStatus.PENDING:
            return None

        if result.explainability:
            await self.session.execute(
                insert(PredictionToken),
                [
                    {
                        "id": uuid7(),
                        "prediction_id": prediction_id,
                        "position": position,
                        "word": token.word,
                        "weight": token.weight,
                        "type": token.type,
                    }
                    for position, token in enumerate(result.explainability)
                ],
            )

        await self.session.execute(
            update(Prediction)
            .where(Prediction.id == prediction_id)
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
            .execution_options(synchronize_session=False)
        )
        await self.session.flush()
        return await self.get_detailed(prediction_id)

    async def fail(
        self,
        prediction_id: uuid.UUID,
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
        """
        affected = await self.execute_dml(
            update(Prediction)
            .where(Prediction.id == prediction_id, Prediction.status == PredictionStatus.PENDING)
            .values(
                status=PredictionStatus.FAILED,
                error_code=code,
                error_message=message,
                latency_ms=latency_ms,
                completed_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
        if not affected:
            return None
        return await self.get_detailed(prediction_id)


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
