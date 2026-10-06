"""Predictions and their explanation tokens — the record of what a model said.

**Immutable (ADR-009).** A prediction is inserted ``PENDING``, moves exactly once
to ``COMPLETED`` or ``FAILED``, and is never modified again. Re-analysing under
a different model inserts a new row; it never rewrites an old one. That is what
lets a report generated in October still show what the model said in October.

The rule is enforced in PostgreSQL, by triggers created in migration ``0004``,
not only by the code that happens to write here today:

* an UPDATE of a prediction that is no longer ``PENDING`` is refused, as is any
  UPDATE that changes which message or which models it belongs to;
* explanation tokens can be inserted only while their prediction is ``PENDING``
  — so an explanation cannot be extended after the fact — and can never be
  updated.

Deletion is left alone on purpose: the admin purge (ADR-007) hard-deletes a
message, and its predictions and tokens go with it by cascade.

**One live prediction per message per model triple.** A partial unique index
covers ``PENDING`` and ``COMPLETED`` rows, so two concurrent analyses of the same
message under the same models cannot both run; ``FAILED`` rows are excluded, so a
failure can be retried and every failed attempt stays on record.

**The columns mirror the contract.** ``risk_level`` stores exactly ``"High"``,
``"Medium"`` or ``"Low"`` and ``primary_emotion`` exactly one of the eight
ADR-015 labels, so nothing translates between the wire and the table. Both
confidence columns and every token weight are ``NUMERIC(5, 4)``, the precision
the pipeline quantises to.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.ai.labels import EMOTIONS, RISK_LEVELS, TOKEN_TYPES
from app.core.enums import PredictionStatus
from app.models.base import Base, UUIDPkMixin

if TYPE_CHECKING:
    from app.models.model_version import ModelVersion

#: ``NUMERIC(5, 4)``: four decimal places in ``[-9.9999, 9.9999]``, checked
#: narrower below. ``asdecimal=False`` because every consumer wants a float.
_SCORE = Numeric(5, 4, asdecimal=False)

#: Longest word an explanation may name — the contract's own limit.
MAX_TOKEN_WORD_LENGTH: Final[int] = 128

_EMOTION_LIST = ", ".join(f"'{emotion}'" for emotion in EMOTIONS)


class Prediction(UUIDPkMixin, Base):
    __tablename__ = "predictions"
    __table_args__ = (
        CheckConstraint(
            "(status = 'COMPLETED') = (risk_level IS NOT NULL AND risk_confidence IS NOT NULL "
            "AND primary_emotion IS NOT NULL AND emotion_confidence IS NOT NULL)",
            name="result_iff_completed",
        ),
        CheckConstraint("(status = 'FAILED') = (error_code IS NOT NULL)", name="error_iff_failed"),
        CheckConstraint(
            "(status = 'PENDING') = (completed_at IS NULL)", name="completed_iff_final"
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= created_at", name="completed_after_created"
        ),
        CheckConstraint(
            "risk_confidence IS NULL OR (risk_confidence >= 0 AND risk_confidence <= 1)",
            name="risk_confidence_range",
        ),
        CheckConstraint(
            "emotion_confidence IS NULL OR (emotion_confidence >= 0 AND emotion_confidence <= 1)",
            name="emotion_confidence_range",
        ),
        CheckConstraint(
            f"primary_emotion IS NULL OR primary_emotion IN ({_EMOTION_LIST})",
            name="primary_emotion_vocabulary",
        ),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_non_negative"),
        # One live prediction per message per model triple. FAILED rows are
        # outside the predicate, so a failure can be retried and stays on record.
        Index(
            "uq_predictions_live_per_models",
            "message_id",
            "distress_model_version_id",
            "emotion_model_version_id",
            "explainability_model_version_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING', 'COMPLETED')"),
        ),
        # History, newest first, and the "latest prediction per message" read
        # the transcript makes.
        Index("ix_predictions_message_created", "message_id", text("created_at DESC")),
        # The "high-risk messages" filter (architecture §4.2).
        Index(
            "ix_predictions_risk_created",
            "risk_level",
            text("created_at DESC"),
            postgresql_where=text("status = 'COMPLETED'"),
        ),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    distress_model_version_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False
    )
    emotion_model_version_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False
    )
    explainability_model_version_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False
    )

    status: Mapped[PredictionStatus] = mapped_column(
        Enum(PredictionStatus, name="prediction_status", native_enum=True, validate_strings=True),
        nullable=False,
        default=PredictionStatus.PENDING,
        server_default=PredictionStatus.PENDING.value,
    )

    risk_level: Mapped[str | None] = mapped_column(
        Enum(*RISK_LEVELS, name="risk_level", native_enum=True, validate_strings=True),
        nullable=True,
    )
    risk_confidence: Mapped[float | None] = mapped_column(_SCORE, nullable=True)
    primary_emotion: Mapped[str | None] = mapped_column(String(16), nullable=True)
    emotion_confidence: Mapped[float | None] = mapped_column(_SCORE, nullable=True)

    #: Wall-clock inference time, recorded on every terminal row. Semester 2's
    #: latency comparison between the mock and MentalBERT reads this.
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    #: Machine-readable reason, e.g. ``INFERENCE_FAILED`` or ``ANALYSIS_ABANDONED``.
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: The failing stage and the provider's message. May echo input, so it is
    #: never copied into the audit log.
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    #: Everything a provider returned that the wire contract does not carry —
    #: the full score distributions and per-stage timings.
    raw_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ``lazy="raise"`` throughout: an async session cannot lazy-load, and a
    # relationship that silently tried would fail far from the query that
    # forgot to load it. Every read path loads what it serialises, explicitly.
    tokens: Mapped[list[PredictionToken]] = relationship(
        back_populates="prediction",
        order_by="PredictionToken.position",
        lazy="raise",
        passive_deletes=True,
    )
    distress_model: Mapped[ModelVersion] = relationship(
        foreign_keys=[distress_model_version_id], lazy="raise"
    )
    emotion_model: Mapped[ModelVersion] = relationship(
        foreign_keys=[emotion_model_version_id], lazy="raise"
    )
    explainability_model: Mapped[ModelVersion] = relationship(
        foreign_keys=[explainability_model_version_id], lazy="raise"
    )


class PredictionToken(UUIDPkMixin, Base):
    """One word of one explanation — a row of ``explanation_tokens``.

    Named ``PredictionToken`` in Python because ``ExplanationToken`` is already
    the contract type in ``app.ai.contracts``; two classes with one name in the
    same service is how the wrong one gets imported.

    ``position`` is the token's index in the explanation, which is reading order
    (``AnalysisResult``'s documented rule). It is not an index into the message:
    a word index would tie the interface to one tokenizer, and the Python and
    TypeScript tokenizers would eventually disagree.
    """

    __tablename__ = "explanation_tokens"
    __table_args__ = (
        UniqueConstraint("prediction_id", "position", name="uq_explanation_tokens_position"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        CheckConstraint("length(word) > 0", name="word_not_empty"),
        CheckConstraint("weight >= -1 AND weight <= 1", name="weight_range"),
    )

    prediction_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    word: Mapped[str] = mapped_column(String(MAX_TOKEN_WORD_LENGTH), nullable=False)
    weight: Mapped[float] = mapped_column(_SCORE, nullable=False)
    type: Mapped[str] = mapped_column(
        Enum(*TOKEN_TYPES, name="explanation_token_type", native_enum=True, validate_strings=True),
        nullable=False,
    )

    prediction: Mapped[Prediction] = relationship(back_populates="tokens", lazy="raise")
