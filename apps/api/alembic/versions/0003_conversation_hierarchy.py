"""The conversation hierarchy: persons, sessions and messages.

Revision ID: 0003
Revises: 0002
Created: 2026-09-02

Creates the three tables M3 is built on, and the four native enums they use.

Three things here are load-bearing and worth reading before changing:

* Both unique indexes are **partial**, for opposite reasons.
  ``uq_persons_owner_code_active`` excludes soft-deleted rows so that deleting
  "Person A" gives the code back — deletion is reversible (ADR-007), so the name
  it held must be reusable. ``uq_messages_session_sequence`` is *not* partial:
  a deleted message keeps its number, so an old report and a new one never
  disagree about what "message 12" was.
* ``messages.idempotency_key`` is unique per session but only where it is
  present, which is what makes a retried import safe without forcing a key onto
  every ordinary append.
* The ``conversation_sessions.message_count`` counter is denormalised. Nothing in
  this migration maintains it; ``MessageService`` does, under a row lock on the
  session. It is created with a non-negative check so a drift bug fails loudly
  rather than rendering a negative count in a KPI card.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AGE_BAND_ENUM = postgresql.ENUM(
    "UNDER_18",
    "AGE_18_24",
    "AGE_25_34",
    "AGE_35_44",
    "AGE_45_54",
    "AGE_55_64",
    "AGE_65_PLUS",
    name="person_age_band",
    create_type=False,
)
SESSION_CHANNEL_ENUM = postgresql.ENUM(
    "CHAT", "TRANSCRIPT", "IMPORT", name="session_channel", create_type=False
)
SESSION_STATUS_ENUM = postgresql.ENUM(
    "DRAFT", "ACTIVE", "CLOSED", name="session_status", create_type=False
)
MESSAGE_SPEAKER_ENUM = postgresql.ENUM(
    "SUBJECT", "COUNSELOR", "SYSTEM", name="message_speaker", create_type=False
)


def upgrade() -> None:
    bind = op.get_bind()
    for enum in (AGE_BAND_ENUM, SESSION_CHANNEL_ENUM, SESSION_STATUS_ENUM, MESSAGE_SPEAKER_ENUM):
        enum.create(bind, checkfirst=True)

    # ---------------------------------------------------------------- persons --
    op.create_table(
        "persons",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("age_band", AGE_BAND_ENUM, nullable=True),
        sa.Column(
            "attributes",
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_persons_owner_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_persons")),
    )
    op.create_index(op.f("ix_persons_deleted_at"), "persons", ["deleted_at"], unique=False)
    op.create_index(
        "ix_persons_owner_active",
        "persons",
        ["owner_id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_persons_owner_code_active",
        "persons",
        ["owner_id", "code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # --------------------------------------------------- conversation_sessions --
    op.create_table(
        "conversation_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("person_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("channel", SESSION_CHANNEL_ENUM, server_default="CHAT", nullable=False),
        sa.Column("status", SESSION_STATUS_ENUM, server_default="DRAFT", nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name=op.f("ck_conversation_sessions_ended_after_started"),
        ),
        sa.CheckConstraint(
            "message_count >= 0",
            name=op.f("ck_conversation_sessions_message_count_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"],
            ["persons.id"],
            name=op.f("fk_conversation_sessions_person_id_persons"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_conversation_sessions_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_sessions")),
    )
    op.create_index(
        op.f("ix_conversation_sessions_deleted_at"),
        "conversation_sessions",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_conversation_sessions_status"), "conversation_sessions", ["status"], unique=False
    )
    # The session list: always scoped to a person, always newest first.
    op.create_index(
        "ix_conversation_sessions_person_started",
        "conversation_sessions",
        ["person_id", sa.text("started_at DESC")],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_conversation_sessions_created_by",
        "conversation_sessions",
        ["created_by"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # --------------------------------------------------------------- messages --
    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("speaker", MESSAGE_SPEAKER_ENUM, server_default="SUBJECT", nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("sequence_no >= 1", name=op.f("ck_messages_sequence_no_positive")),
        sa.CheckConstraint("length(content) > 0", name=op.f("ck_messages_content_not_empty")),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["conversation_sessions.id"],
            name=op.f("fk_messages_session_id_conversation_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint("session_id", "sequence_no", name="uq_messages_session_sequence"),
    )
    op.create_index(op.f("ix_messages_deleted_at"), "messages", ["deleted_at"], unique=False)
    op.create_index(
        "ix_messages_session_sent",
        "messages",
        ["session_id", "sent_at"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_messages_session_idempotency_key",
        "messages",
        ["session_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("conversation_sessions")
    op.drop_table("persons")
    bind = op.get_bind()
    for enum in (MESSAGE_SPEAKER_ENUM, SESSION_STATUS_ENUM, SESSION_CHANNEL_ENUM, AGE_BAND_ENUM):
        enum.drop(bind, checkfirst=True)
