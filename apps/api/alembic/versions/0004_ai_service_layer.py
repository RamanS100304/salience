"""The AI service layer: model versions, predictions and explanation tokens.

Revision ID: 0004
Revises: 0003
Created: 2026-10-06

Three tables and four native enums, plus the two triggers that make ADR-009 a
property of the database rather than of whichever code writes to it today.

Worth reading before changing anything here:

* **Predictions are immutable once terminal.** ``predictions_enforce_immutability``
  refuses any UPDATE of a row that is no longer ``PENDING``, any UPDATE that
  leaves it ``PENDING``, and any UPDATE that re-binds it to another message or
  model. ``explanation_tokens_enforce_immutability`` refuses every UPDATE of a
  token and any INSERT under a prediction that is no longer ``PENDING``. Both
  raise SQLSTATE ``23001`` (``restrict_violation``), so a violation surfaces as an
  integrity error rather than an anonymous server fault. Deletion is untouched:
  the admin purge (ADR-007) removes a message and cascades.
* **``uq_predictions_live_per_models`` is partial** on ``PENDING`` and
  ``COMPLETED``. At most one live prediction exists per message per model
  triple, which is what serialises two concurrent analyses of one message;
  ``FAILED`` rows fall outside it so a failure can be retried and stays on record.
* **``uq_model_versions_active_kind`` is partial** on ``is_active``: at most one
  active component of each kind.
* ``model_versions.provider`` is text, not an enum, because the provider set is
  open (``app/ai/registry.py``). ``risk_level`` and ``explanation_token_type`` are
  native enums because their vocabularies are frozen (ADR-015) and stored
  exactly as the wire contract spells them.

``alembic check`` cannot see triggers, so ``tests/integration/test_prediction_immutability.py``
asserts them against the schema this migration builds.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MODEL_KIND_ENUM = postgresql.ENUM(
    "DISTRESS", "EMOTION", "EXPLAINABILITY", name="model_kind", create_type=False
)
PREDICTION_STATUS_ENUM = postgresql.ENUM(
    "PENDING", "COMPLETED", "FAILED", name="prediction_status", create_type=False
)
RISK_LEVEL_ENUM = postgresql.ENUM("High", "Medium", "Low", name="risk_level", create_type=False)
TOKEN_TYPE_ENUM = postgresql.ENUM(
    "risk_driver", "protective", "emotion_driver", name="explanation_token_type", create_type=False
)

ENUMS = (MODEL_KIND_ENUM, PREDICTION_STATUS_ENUM, RISK_LEVEL_ENUM, TOKEN_TYPE_ENUM)

PREDICTIONS_TRIGGER = """
CREATE FUNCTION predictions_enforce_immutability() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status <> 'PENDING' THEN
        RAISE EXCEPTION 'prediction % is % and can no longer be modified (ADR-009)',
            OLD.id, OLD.status
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.status = 'PENDING' THEN
        RAISE EXCEPTION 'prediction % may leave PENDING only for COMPLETED or FAILED', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.id <> OLD.id
       OR NEW.message_id <> OLD.message_id
       OR NEW.distress_model_version_id <> OLD.distress_model_version_id
       OR NEW.emotion_model_version_id <> OLD.emotion_model_version_id
       OR NEW.explainability_model_version_id <> OLD.explainability_model_version_id
       OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'prediction % cannot be re-bound to another message or model', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER predictions_immutable
    BEFORE UPDATE ON predictions
    FOR EACH ROW EXECUTE FUNCTION predictions_enforce_immutability();
"""

TOKENS_TRIGGER = """
CREATE FUNCTION explanation_tokens_enforce_immutability() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'explanation tokens can never be modified (ADR-009)'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM predictions WHERE id = NEW.prediction_id AND status = 'PENDING'
    ) THEN
        RAISE EXCEPTION 'prediction % is not PENDING; its explanation is final',
            NEW.prediction_id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER explanation_tokens_immutable
    BEFORE INSERT OR UPDATE ON explanation_tokens
    FOR EACH ROW EXECUTE FUNCTION explanation_tokens_enforce_immutability();
"""


def upgrade() -> None:
    bind = op.get_bind()
    for enum in ENUMS:
        enum.create(bind, checkfirst=True)

    # ---------------------------------------------------------- model_versions --
    op.create_table(
        "model_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", MODEL_KIND_ENUM, nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "metrics",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_versions")),
        sa.UniqueConstraint(
            "kind", "provider", "name", "version", name="uq_model_versions_identity"
        ),
    )
    op.create_index(
        "uq_model_versions_active_kind",
        "model_versions",
        ["kind"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    # ------------------------------------------------------------- predictions --
    op.create_table(
        "predictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("distress_model_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("emotion_model_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "explainability_model_version_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("status", PREDICTION_STATUS_ENUM, server_default="PENDING", nullable=False),
        sa.Column("risk_level", RISK_LEVEL_ENUM, nullable=True),
        sa.Column("risk_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("primary_emotion", sa.String(length=16), nullable=True),
        sa.Column("emotion_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("raw_output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'COMPLETED') = (risk_level IS NOT NULL AND risk_confidence IS NOT NULL "
            "AND primary_emotion IS NOT NULL AND emotion_confidence IS NOT NULL)",
            name=op.f("ck_predictions_result_iff_completed"),
        ),
        sa.CheckConstraint(
            "(status = 'FAILED') = (error_code IS NOT NULL)",
            name=op.f("ck_predictions_error_iff_failed"),
        ),
        sa.CheckConstraint(
            "(status = 'PENDING') = (completed_at IS NULL)",
            name=op.f("ck_predictions_completed_iff_final"),
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= created_at",
            name=op.f("ck_predictions_completed_after_created"),
        ),
        sa.CheckConstraint(
            "risk_confidence IS NULL OR (risk_confidence >= 0 AND risk_confidence <= 1)",
            name=op.f("ck_predictions_risk_confidence_range"),
        ),
        sa.CheckConstraint(
            "emotion_confidence IS NULL OR (emotion_confidence >= 0 AND emotion_confidence <= 1)",
            name=op.f("ck_predictions_emotion_confidence_range"),
        ),
        sa.CheckConstraint(
            "primary_emotion IS NULL OR primary_emotion IN ('Despair', 'Anxiety', 'Anger', "
            "'Sadness', 'Fear', 'Hope', 'Neutral', 'Joy')",
            name=op.f("ck_predictions_primary_emotion_vocabulary"),
        ),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name=op.f("ck_predictions_latency_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_predictions_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["distress_model_version_id"],
            ["model_versions.id"],
            name=op.f("fk_predictions_distress_model_version_id_model_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["emotion_model_version_id"],
            ["model_versions.id"],
            name=op.f("fk_predictions_emotion_model_version_id_model_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["explainability_model_version_id"],
            ["model_versions.id"],
            name=op.f("fk_predictions_explainability_model_version_id_model_versions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_predictions")),
    )
    op.create_index(
        "uq_predictions_live_per_models",
        "predictions",
        [
            "message_id",
            "distress_model_version_id",
            "emotion_model_version_id",
            "explainability_model_version_id",
        ],
        unique=True,
        postgresql_where=sa.text("status IN ('PENDING', 'COMPLETED')"),
    )
    op.create_index(
        "ix_predictions_message_created",
        "predictions",
        ["message_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_predictions_risk_created",
        "predictions",
        ["risk_level", sa.text("created_at DESC")],
        unique=False,
        postgresql_where=sa.text("status = 'COMPLETED'"),
    )

    # ------------------------------------------------------ explanation_tokens --
    op.create_table(
        "explanation_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("prediction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("word", sa.String(length=128), nullable=False),
        sa.Column("weight", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("type", TOKEN_TYPE_ENUM, nullable=False),
        sa.CheckConstraint(
            "position >= 0", name=op.f("ck_explanation_tokens_position_non_negative")
        ),
        sa.CheckConstraint("length(word) > 0", name=op.f("ck_explanation_tokens_word_not_empty")),
        sa.CheckConstraint(
            "weight >= -1 AND weight <= 1", name=op.f("ck_explanation_tokens_weight_range")
        ),
        sa.ForeignKeyConstraint(
            ["prediction_id"],
            ["predictions.id"],
            name=op.f("fk_explanation_tokens_prediction_id_predictions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_explanation_tokens")),
        sa.UniqueConstraint("prediction_id", "position", name="uq_explanation_tokens_position"),
    )

    # ------------------------------------------------------------- immutability --
    op.execute(PREDICTIONS_TRIGGER)
    op.execute(TOKENS_TRIGGER)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS explanation_tokens_immutable ON explanation_tokens")
    op.execute("DROP FUNCTION IF EXISTS explanation_tokens_enforce_immutability()")
    op.execute("DROP TRIGGER IF EXISTS predictions_immutable ON predictions")
    op.execute("DROP FUNCTION IF EXISTS predictions_enforce_immutability()")

    op.drop_table("explanation_tokens")
    op.drop_table("predictions")
    op.drop_table("model_versions")

    bind = op.get_bind()
    for enum in reversed(ENUMS):
        enum.drop(bind, checkfirst=True)
