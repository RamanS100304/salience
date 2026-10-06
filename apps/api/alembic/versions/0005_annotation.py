"""Annotation: reviewer notes, their revisions, tags and applied tags.

Revision ID: 0005
Revises: 0004
Created: 2026-10-06

Four tables, one native enum and one trigger. Worth reading before changing:

* **``reviewer_notes`` is soft-deleted** (ADR-044) and carries its current
  body and revision; every body it replaced is a row of
  ``reviewer_note_revisions``.
* **``reviewer_note_revisions`` is append-only in the database.**
  ``reviewer_note_revisions_enforce_append_only`` refuses every UPDATE with
  SQLSTATE ``23001`` (``restrict_violation``), as ``0004``'s triggers do for
  predictions. DELETE is left alone so the admin purge still cascades.
* **``message_tags`` references ``tags(id, owner_id)`` as a pair**
  (``fk_message_tags_tag_owner``), so a tag can be applied only under its own
  owner's name (ADR-045). ``uq_tags_id_owner`` exists to be that target.
* ``tags.name`` is ``CITEXT``: unique per owner, case-insensitively.
* ``tag_color`` is a native enum of palette slots, never colour values.

``alembic check`` cannot see triggers, so
``tests/integration/test_annotation_flow.py`` asserts this one against the
schema this migration builds.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TAG_COLOR_ENUM = postgresql.ENUM(
    "SLATE",
    "BLUE",
    "TEAL",
    "GREEN",
    "AMBER",
    "ORANGE",
    "PINK",
    "PURPLE",
    name="tag_color",
    create_type=False,
)

REVISIONS_TRIGGER = """
CREATE FUNCTION reviewer_note_revisions_enforce_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'note revision % of note % is history and can never be modified',
        OLD.revision, OLD.note_id
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER reviewer_note_revisions_append_only
    BEFORE UPDATE ON reviewer_note_revisions
    FOR EACH ROW EXECUTE FUNCTION reviewer_note_revisions_enforce_append_only();
"""


def upgrade() -> None:
    TAG_COLOR_ENUM.create(op.get_bind(), checkfirst=True)

    # ---------------------------------------------------------- reviewer_notes --
    op.create_table(
        "reviewer_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("edited_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("length(body) > 0", name=op.f("ck_reviewer_notes_body_not_empty")),
        sa.CheckConstraint("length(body) <= 4000", name=op.f("ck_reviewer_notes_body_length")),
        sa.CheckConstraint("revision >= 1", name=op.f("ck_reviewer_notes_revision_positive")),
        sa.CheckConstraint(
            "(revision = 1) = (edited_at IS NULL) AND (edited_at IS NULL) = (edited_by IS NULL)",
            name=op.f("ck_reviewer_notes_edit_stamp_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_reviewer_notes_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["users.id"],
            name=op.f("fk_reviewer_notes_author_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["edited_by"],
            ["users.id"],
            name=op.f("fk_reviewer_notes_edited_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reviewer_notes")),
    )
    op.create_index(
        op.f("ix_reviewer_notes_deleted_at"), "reviewer_notes", ["deleted_at"], unique=False
    )
    op.create_index(
        "ix_reviewer_notes_message_created",
        "reviewer_notes",
        ["message_id", "created_at"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # ------------------------------------------------- reviewer_note_revisions --
    op.create_table(
        "reviewer_note_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("note_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("written_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "superseded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "revision >= 1", name=op.f("ck_reviewer_note_revisions_revision_positive")
        ),
        sa.CheckConstraint(
            "superseded_at >= written_at",
            name=op.f("ck_reviewer_note_revisions_superseded_after_written"),
        ),
        sa.ForeignKeyConstraint(
            ["note_id"],
            ["reviewer_notes.id"],
            name=op.f("fk_reviewer_note_revisions_note_id_reviewer_notes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["written_by"],
            ["users.id"],
            name=op.f("fk_reviewer_note_revisions_written_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reviewer_note_revisions")),
        sa.UniqueConstraint("note_id", "revision", name="uq_reviewer_note_revisions_revision"),
    )

    # -------------------------------------------------------------------- tags --
    op.create_table(
        "tags",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", postgresql.CITEXT(), nullable=False),
        sa.Column("color", TAG_COLOR_ENUM, server_default="SLATE", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 40", name=op.f("ck_tags_name_length")),
        sa.CheckConstraint("name::text = btrim(name::text)", name=op.f("ck_tags_name_trimmed")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_tags_owner_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tags")),
        sa.UniqueConstraint("owner_id", "name", name="uq_tags_owner_name"),
        sa.UniqueConstraint("id", "owner_id", name="uq_tags_id_owner"),
    )

    # ------------------------------------------------------------ message_tags --
    op.create_table(
        "message_tags",
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tag_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tagged_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_message_tags_message_id_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id", "tagged_by"],
            ["tags.id", "tags.owner_id"],
            name="fk_message_tags_tag_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("message_id", "tag_id", name=op.f("pk_message_tags")),
    )
    op.create_index(
        "ix_message_tags_tag_message", "message_tags", ["tag_id", "message_id"], unique=False
    )

    op.execute(REVISIONS_TRIGGER)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS reviewer_note_revisions_append_only ON reviewer_note_revisions"
    )
    op.execute("DROP FUNCTION IF EXISTS reviewer_note_revisions_enforce_append_only()")

    op.drop_index("ix_message_tags_tag_message", table_name="message_tags")
    op.drop_table("message_tags")
    op.drop_table("tags")
    op.drop_table("reviewer_note_revisions")
    op.drop_index("ix_reviewer_notes_message_created", table_name="reviewer_notes")
    op.drop_index(op.f("ix_reviewer_notes_deleted_at"), table_name="reviewer_notes")
    op.drop_table("reviewer_notes")

    TAG_COLOR_ENUM.drop(op.get_bind(), checkfirst=True)
