"""Wire schemas for analysis: predictions, model versions, and the transcript row.

The frozen AI contract, ``AnalysisResult``, is not redeclared here — it is
imported from ``app.ai.contracts`` and nested, whole, under ``result``. Lifecycle
metadata (status, timings, model versions, the error) sits beside it rather than
inside it, so the JSON the brief specifies reaches the frontend exactly as
specified, whichever provider produced it.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, get_args

from pydantic import BaseModel, ConfigDict, Field

from app.ai.contracts import AnalysisResult
from app.ai.description import ModelDescription
from app.ai.labels import Emotion
from app.core.enums import ModelKind, PredictionStatus
from app.models.prediction import Prediction
from app.schemas.annotation import AppliedTag
from app.schemas.message import MessageRead


class ModelVersionRead(BaseModel):
    """One component that produced a prediction (ADR-009)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: ModelKind
    provider: str = Field(description="The AI_PROVIDER it was registered under")
    name: str
    version: str
    is_active: bool = Field(description="Whether the running configuration serves it")
    metrics: dict[str, Any] = Field(description="Evaluation results; empty until there are any")
    created_at: datetime


class PredictionModels(BaseModel):
    """The three components behind one prediction."""

    distress: ModelVersionRead
    emotion: ModelVersionRead
    explainability: ModelVersionRead


class PredictionError(BaseModel):
    """Why an analysis failed. Present only on a FAILED prediction."""

    code: str = Field(examples=["INFERENCE_FAILED"])
    message: str = Field(examples=["emotion stage failed: RuntimeError: CUDA out of memory"])


class PredictionRead(BaseModel):
    """One analysis of one message — immutable once it leaves PENDING."""

    id: uuid.UUID
    message_id: uuid.UUID
    status: PredictionStatus
    result: AnalysisResult | None = Field(
        description="The frozen AI contract. Present exactly when status is COMPLETED."
    )
    error: PredictionError | None = Field(description="Present exactly when status is FAILED.")
    models: PredictionModels
    secondary_emotion: Emotion | None = Field(
        default=None,
        description=(
            "A second emotion the model was also confident of (ADR-079). Beside "
            "`result`, not in it, because the contract carries one emotion. Null "
            "when there is none, the provider does not offer one, or the analysis "
            "is not COMPLETED."
        ),
    )
    latency_ms: int | None = Field(description="Inference time; null while PENDING")
    created_at: datetime
    completed_at: datetime | None

    @classmethod
    def from_entity(cls, prediction: Prediction) -> PredictionRead:
        """Build the wire shape from a row loaded by ``PredictionRepository``.

        The relationships are ``lazy="raise"``, so this fails immediately — not
        in a serialiser three frames away — if a read path forgot to load them.
        """
        result: AnalysisResult | None = None
        if prediction.status is PredictionStatus.COMPLETED:
            result = AnalysisResult.model_validate(
                {
                    "risk_level": prediction.risk_level,
                    "risk_confidence": prediction.risk_confidence,
                    "primary_emotion": prediction.primary_emotion,
                    "emotion_confidence": prediction.emotion_confidence,
                    "explainability": [
                        {"word": token.word, "weight": token.weight, "type": token.type}
                        for token in prediction.tokens
                    ],
                }
            )
        error: PredictionError | None = None
        if prediction.status is PredictionStatus.FAILED:
            error = PredictionError(
                code=prediction.error_code or "INFERENCE_FAILED",
                message=prediction.error_message or "",
            )
        return cls(
            id=prediction.id,
            message_id=prediction.message_id,
            status=prediction.status,
            result=result,
            error=error,
            models=PredictionModels(
                distress=ModelVersionRead.model_validate(prediction.distress_model),
                emotion=ModelVersionRead.model_validate(prediction.emotion_model),
                explainability=ModelVersionRead.model_validate(prediction.explainability_model),
            ),
            secondary_emotion=(
                secondary_emotion_from(prediction.raw_output) if result is not None else None
            ),
            latency_ms=prediction.latency_ms,
            created_at=prediction.created_at,
            completed_at=prediction.completed_at,
        )


def secondary_emotion_from(raw_output: dict[str, Any] | None) -> Emotion | None:
    """The second emotion recorded in a prediction's diagnostics, if it is one of the eight.

    ``raw_output`` is JSONB written by the pipeline; anything that is not a
    known label (an older row, a provider without the field) reads as none.
    """
    if not raw_output:
        return None
    value = raw_output.get("secondary_emotion")
    if isinstance(value, str) and value in get_args(Emotion):
        return value  # type: ignore[return-value]  # narrowed by the membership test
    return None


class TranscriptMessage(MessageRead):
    """A turn as the transcript returns it: the message, its latest analysis, and
    since M5a its tags and note count.

    Every addition is optional with a default, so a plain ``Message`` is still
    assignable to an item and code written against an earlier shape compiles.
    """

    analysis: PredictionRead | None = Field(
        default=None,
        description=(
            "The most recent analysis of this turn, whatever its status — so a "
            "failed retry is shown as failed rather than hidden behind an older "
            "success. Null if it has never been analysed, which is always the case "
            "for COUNSELOR and SYSTEM turns. Earlier analyses are at "
            "GET /messages/{id}/predictions."
        ),
    )
    tags: list[AppliedTag] = Field(
        default_factory=list,
        description=(
            "Every tag on this turn, by everyone, oldest first, each with who "
            "applied it. Change your own with PUT /messages/{id}/tags."
        ),
    )
    # ``default_factory`` rather than ``default=0`` on purpose: a literal default
    # is published in the schema, and openapi-typescript then makes the field
    # *required* in TypeScript, so an M3b ``Message`` would stop being
    # assignable to a transcript item. A factory publishes no default, and the
    # field stays optional on the wire contract, as ``tags`` and ``analysis`` are.
    note_count: int = Field(
        default_factory=int,
        ge=0,
        description="Live reviewer notes on this turn; the thread is GET /messages/{id}/notes.",
    )


class ModelComponent(BaseModel):
    """One component of the running pipeline."""

    kind: ModelKind
    provider: str
    name: str
    version: str
    model_version_id: uuid.UUID | None = Field(
        description="Its model_versions row, or null if it has not analysed anything yet"
    )


class ActiveModels(BaseModel):
    """What ``AI_PROVIDER`` currently serves.

    Compare a prediction's ``models`` against this by name and version to tell
    whether it was made by the models running now.
    """

    provider: str = Field(examples=["mock"])
    distress: ModelComponent
    emotion: ModelComponent
    explainability: ModelComponent


class ModelInformation(BaseModel):
    """What the Model Information page shows about the running models (M9, ADR-080).

    Names and versions are ``GET /models``'s; this is everything else, as the
    running provider describes it. Nothing here is written in the application:
    the ``bert`` provider reads it from its model card and the notes beside it.
    """

    provider: str = Field(examples=["bert"])
    description: ModelDescription | None = Field(
        description=(
            "Null when the running provider describes nothing about its models, as the mock does"
        )
    )


class MessageAnalysisOutcome(BaseModel):
    """What happened to one turn during a conversation re-analysis."""

    message_id: uuid.UUID
    sequence_no: int = Field(ge=1)
    prediction_id: uuid.UUID
    status: PredictionStatus
    error_code: str | None = None


class SessionAnalysisProgressRead(BaseModel):
    """Where a conversation stands against the current models."""

    model_config = ConfigDict(from_attributes=True)

    subject_messages: int = Field(ge=0, description="Live SUBJECT turns — the analysable ones")
    up_to_date: int = Field(ge=0, description="Turns with a completed prediction from these models")
    in_progress: int = Field(ge=0, description="Turns another request is analysing right now")
    awaiting: int = Field(ge=0, description="Turns still to analyse, including failed ones")
    other_speakers: int = Field(ge=0, description="COUNSELOR and SYSTEM turns, never analysed")


class SessionAnalysisResult(BaseModel):
    """One bounded batch of a conversation re-analysis.

    Call again while ``progress.awaiting`` is above zero. Each call analyses at
    most ``limit`` turns, so no single request grows with the length of the
    transcript; turns already analysed by the current models are skipped, so
    repeating a call is always safe.
    """

    session_id: uuid.UUID
    attempted: int = Field(ge=0)
    completed: int = Field(ge=0)
    failed: int = Field(ge=0)
    outcomes: list[MessageAnalysisOutcome]
    progress: SessionAnalysisProgressRead
