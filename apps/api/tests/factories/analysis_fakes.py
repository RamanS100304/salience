"""In-memory doubles for the M4 repositories, and a scriptable AI provider.

Same contract as ``conversation_fakes.py``: each fake satisfies its protocol in
``app.repositories.protocols`` and implements the *behaviour*, including the
parts that are subtle in PostgreSQL:

* at most one live (PENDING or COMPLETED) prediction per message per model
  triple — the partial unique index — so ``try_add_pending`` returns ``None``
  exactly when the real ``ON CONFLICT DO NOTHING`` would;
* a prediction leaves PENDING once and is never touched again — the trigger —
  so ``complete`` and ``fail`` on a terminal row return ``None`` rather than
  quietly rewriting it, and the fake *raises* if a service ever tried to write
  a terminal row any other way;
* at most one active model version per kind.

A fake that is easier to satisfy than the database lets a broken service pass.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from app.ai.contracts import (
    AnalysisResult,
    DistressPrediction,
    EmotionPrediction,
    ExplanationToken,
)
from app.ai.labels import Emotion, RiskLevel
from app.ai.pipeline import AnalysisPipeline, ProviderBundle
from app.core.enums import ModelKind, PredictionStatus, Speaker
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.models.message import Message
from app.models.model_version import ModelVersion
from app.models.prediction import Prediction, PredictionToken
from app.repositories.protocols import ModelIdentity, ModelVersionIds, SessionAnalysisProgress
from tests.factories.conversation_fakes import FakeMessageRepository


def _now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------- model versions --
class FakeModelVersionRepository:
    def __init__(self) -> None:
        self.rows: list[ModelVersion] = []

    async def find(self, identities: Sequence[ModelIdentity]) -> list[ModelVersion]:
        wanted = {(i.kind, i.provider, i.name, i.version) for i in identities}
        return [r for r in self.rows if (r.kind, r.provider, r.name, r.version) in wanted]

    async def insert_missing(self, identities: Sequence[ModelIdentity]) -> None:
        for identity in identities:
            if not await self.find([identity]):
                now = _now()
                self.rows.append(
                    ModelVersion(
                        id=uuid7(),
                        kind=identity.kind,
                        provider=identity.provider,
                        name=identity.name,
                        version=identity.version,
                        is_active=False,
                        metrics={},
                        created_at=now,
                        updated_at=now,
                    )
                )

    async def activate(self, entity: ModelVersion) -> ModelVersion:
        for row in self.rows:
            if row.kind is entity.kind and row.id != entity.id:
                row.is_active = False
        entity.is_active = True
        assert sum(1 for r in self.rows if r.kind is entity.kind and r.is_active) == 1
        return entity

    def by_id(self, model_version_id: uuid.UUID) -> ModelVersion:
        return next(r for r in self.rows if r.id == model_version_id)

    def active(self, kind: ModelKind) -> ModelVersion | None:
        return next((r for r in self.rows if r.kind is kind and r.is_active), None)


# ---------------------------------------------------------------- predictions --
class FakePredictionRepository:
    def __init__(
        self,
        messages: FakeMessageRepository,
        model_versions: FakeModelVersionRepository | None = None,
        *,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self.messages = messages
        self.model_versions = model_versions or FakeModelVersionRepository()
        self.rows: list[Prediction] = []
        self.clock = clock

    # ------------------------------------------------------------- reads --
    async def get_detailed(self, prediction_id: uuid.UUID) -> Prediction | None:
        return next((p for p in self.rows if p.id == prediction_id), None)

    async def get_live(self, message_id: uuid.UUID, models: ModelVersionIds) -> Prediction | None:
        return next(
            (
                p
                for p in self.rows
                if p.message_id == message_id
                and _bound(p, models)
                and p.status in (PredictionStatus.PENDING, PredictionStatus.COMPLETED)
            ),
            None,
        )

    async def history(
        self, message_id: uuid.UUID, params: PageParams
    ) -> tuple[list[Prediction], int]:
        rows = sorted(
            (p for p in self.rows if p.message_id == message_id),
            key=lambda p: (p.created_at, p.id),
            reverse=True,
        )
        return rows[params.offset : params.offset + params.limit], len(rows)

    async def latest_for_messages(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, Prediction]:
        latest: dict[uuid.UUID, Prediction] = {}
        for row in sorted(self.rows, key=lambda p: (p.created_at, p.id)):
            if row.message_id in message_ids:
                latest[row.message_id] = row
        return latest

    async def awaiting_analysis(
        self,
        session_id: uuid.UUID,
        models: ModelVersionIds,
        *,
        stale_before: datetime,
        limit: int,
    ) -> list[Message]:
        candidates = [
            m
            for m in self._subject_turns(session_id)
            if not self._completed(m.id, models) and not self._fresh(m.id, models, stale_before)
        ]
        return candidates[:limit]

    async def session_progress(
        self, session_id: uuid.UUID, models: ModelVersionIds, *, stale_before: datetime
    ) -> SessionAnalysisProgress:
        subject = self._subject_turns(session_id)
        live = [
            m for m in self.messages.messages if m.session_id == session_id and not m.deleted_at
        ]
        up_to_date = sum(1 for m in subject if self._completed(m.id, models))
        in_progress = sum(
            1
            for m in subject
            if not self._completed(m.id, models) and self._fresh(m.id, models, stale_before)
        )
        return SessionAnalysisProgress(
            subject_messages=len(subject),
            up_to_date=up_to_date,
            in_progress=in_progress,
            awaiting=len(subject) - up_to_date - in_progress,
            other_speakers=len(live) - len(subject),
        )

    # ------------------------------------------------------------ writes --
    async def try_add_pending(
        self, message_id: uuid.UUID, models: ModelVersionIds
    ) -> Prediction | None:
        if await self.get_live(message_id, models) is not None:
            return None
        prediction = Prediction(
            id=uuid7(),
            message_id=message_id,
            distress_model_version_id=models.distress,
            emotion_model_version_id=models.emotion,
            explainability_model_version_id=models.explainability,
            status=PredictionStatus.PENDING,
            created_at=self.clock(),
            completed_at=None,
            latency_ms=None,
            error_code=None,
            error_message=None,
            risk_level=None,
            risk_confidence=None,
            primary_emotion=None,
            emotion_confidence=None,
            raw_output=None,
        )
        prediction.tokens = []
        self._attach_models(prediction)
        self.rows.append(prediction)
        return prediction

    async def complete(
        self,
        prediction_id: uuid.UUID,
        *,
        result: AnalysisResult,
        latency_ms: int,
        raw_output: dict[str, Any],
    ) -> Prediction | None:
        row = await self.get_detailed(prediction_id)
        if row is None or row.status is not PredictionStatus.PENDING:
            return None
        row.tokens = [
            PredictionToken(
                id=uuid7(),
                prediction_id=row.id,
                position=position,
                word=token.word,
                weight=token.weight,
                type=token.type,
            )
            for position, token in enumerate(result.explainability)
        ]
        row.status = PredictionStatus.COMPLETED
        row.risk_level = result.risk_level
        row.risk_confidence = result.risk_confidence
        row.primary_emotion = result.primary_emotion
        row.emotion_confidence = result.emotion_confidence
        row.latency_ms = latency_ms
        row.raw_output = raw_output
        row.completed_at = self.clock()
        return row

    async def fail(
        self,
        prediction_id: uuid.UUID,
        *,
        code: str,
        message: str,
        latency_ms: int | None,
    ) -> Prediction | None:
        row = await self.get_detailed(prediction_id)
        if row is None or row.status is not PredictionStatus.PENDING:
            return None
        row.status = PredictionStatus.FAILED
        row.error_code = code
        row.error_message = message
        row.latency_ms = latency_ms
        row.completed_at = self.clock()
        return row

    # --------------------------------------------------------- internals --
    def _subject_turns(self, session_id: uuid.UUID) -> list[Message]:
        return sorted(
            (
                m
                for m in self.messages.messages
                if m.session_id == session_id
                and m.deleted_at is None
                and m.speaker is Speaker.SUBJECT
            ),
            key=lambda m: m.sequence_no,
        )

    def _completed(self, message_id: uuid.UUID, models: ModelVersionIds) -> bool:
        return any(
            p.message_id == message_id
            and _bound(p, models)
            and p.status is PredictionStatus.COMPLETED
            for p in self.rows
        )

    def _fresh(
        self, message_id: uuid.UUID, models: ModelVersionIds, stale_before: datetime
    ) -> bool:
        return any(
            p.message_id == message_id
            and _bound(p, models)
            and p.status is PredictionStatus.PENDING
            and p.created_at >= stale_before
            for p in self.rows
        )

    def _attach_models(self, prediction: Prediction) -> None:
        prediction.distress_model = self.model_versions.by_id(prediction.distress_model_version_id)
        prediction.emotion_model = self.model_versions.by_id(prediction.emotion_model_version_id)
        prediction.explainability_model = self.model_versions.by_id(
            prediction.explainability_model_version_id
        )


def _bound(prediction: Prediction, models: ModelVersionIds) -> bool:
    return (
        prediction.distress_model_version_id == models.distress
        and prediction.emotion_model_version_id == models.emotion
        and prediction.explainability_model_version_id == models.explainability
    )


# ------------------------------------------------------- a scriptable provider --
class ScriptedProvider:
    """Three components that return whatever a test tells them to.

    ``fail_with`` makes the distress stage raise; ``calls`` counts inferences,
    so a test can prove that a returned prediction did *not* run the models;
    ``during_inference`` runs inside the distress stage, so a test can observe
    what had — and had not — been committed while the model was running.
    """

    def __init__(
        self,
        *,
        version: str = "1.0.0",
        risk_level: RiskLevel = "High",
        emotion: Emotion = "Despair",
    ) -> None:
        self.version = version
        self.risk_level: RiskLevel = risk_level
        self.emotion: Emotion = emotion
        self.fail_with: Exception | None = None
        self.during_inference: Callable[[], None] | None = None
        self.calls = 0

    def bundle(self) -> ProviderBundle:
        return ProviderBundle(
            distress=_ScriptedDistress(self),
            emotion=_ScriptedEmotion(self),
            explainability=_ScriptedExplainer(self),
        )

    def pipeline(self, provider: str = "scripted") -> AnalysisPipeline:
        return AnalysisPipeline(provider, self.bundle())


class _ScriptedDistress:
    name = "scripted-distress"

    def __init__(self, script: ScriptedProvider) -> None:
        self._script = script
        self.version = script.version

    def predict(self, text: str) -> DistressPrediction:
        self._script.calls += 1
        if self._script.during_inference is not None:
            self._script.during_inference()
        if self._script.fail_with is not None:
            raise self._script.fail_with
        return DistressPrediction(risk_level=self._script.risk_level, risk_confidence=0.91)


class _ScriptedEmotion:
    name = "scripted-emotion"

    def __init__(self, script: ScriptedProvider) -> None:
        self._script = script
        self.version = script.version

    def predict(self, text: str) -> EmotionPrediction:
        return EmotionPrediction(primary_emotion=self._script.emotion, emotion_confidence=0.82)


class _ScriptedExplainer:
    name = "scripted-explainer"

    def __init__(self, script: ScriptedProvider) -> None:
        self.version = script.version

    def generate(
        self, text: str, *, risk_level: RiskLevel, emotion: Emotion
    ) -> list[ExplanationToken]:
        first = text.split(maxsplit=1)[0].strip(".,!?")
        return [ExplanationToken(word=first, weight=0.5, type="risk_driver")]
