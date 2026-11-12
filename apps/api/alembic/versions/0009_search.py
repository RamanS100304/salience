"""Search: a stemmed word index and a partial-word index over message text.

Revision ID: 0009
Revises: 0008
Created: 2026-11-13

Worth reading before changing (ADR-076):

* **``messages.content_tsv`` is a stored generated column**, ``to_tsvector``
  over the text with the ``english`` configuration, so "trapped" finds "trap"
  and "trapping". Stored rather than an expression index because ranking reads
  it for every match: recomputing ``to_tsvector`` per matching row is what an
  expression index would cost a common word. The ORM maps it ``deferred``, so
  no ordinary read of a message ever carries it.
* **Two GIN indexes, both partial on live messages.** ``content_tsv`` serves
  whole-word search; ``content gin_trgm_ops`` serves the partial-word fallback
  (``ILIKE '%ppe%'``), which a word index cannot. Every search reads
  ``v_message_analysis``, whose ``m.deleted_at IS NULL`` is the predicate these
  indexes are partial on, so the planner may use them.
* **The view gains ``content_tsv`` as its last column.** ``CREATE OR REPLACE
  VIEW`` may only append columns, which is what this does; the downgrade drops
  the view and recreates 0006's.
* **Not created, measured** (module record §2): an index on
  ``reviewer_notes (author_id)`` and on ``message_tags (tagged_by)``, and
  trigram indexes on a person's code and a conversation's title.

Adding a stored generated column rewrites ``messages`` under an exclusive lock.
On the demo database that is a fraction of a second.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

_VIEW_BODY = """
SELECT
    m.id                  AS message_id,
    m.session_id          AS session_id,
    s.person_id           AS person_id,
    p.owner_id            AS owner_id,
    m.sequence_no         AS sequence_no,
    m.speaker             AS speaker,
    m.sent_at             AS sent_at,
    m.content             AS content,
    pr.id                 AS prediction_id,
    pr.risk_level         AS risk_level,
    CASE pr.risk_level
        WHEN 'Low' THEN 1
        WHEN 'Medium' THEN 2
        WHEN 'High' THEN 3
    END                   AS risk_score,
    pr.risk_confidence    AS risk_confidence,
    pr.primary_emotion    AS primary_emotion,
    pr.emotion_confidence AS emotion_confidence,
    pr.completed_at       AS analysed_at{extra}
FROM messages AS m
JOIN conversation_sessions AS s
    ON s.id = m.session_id AND s.deleted_at IS NULL
JOIN persons AS p
    ON p.id = s.person_id AND p.deleted_at IS NULL
LEFT JOIN LATERAL (
    SELECT q.id, q.risk_level, q.risk_confidence, q.primary_emotion,
           q.emotion_confidence, q.completed_at
    FROM predictions AS q
    WHERE q.message_id = m.id AND q.status = 'COMPLETED'
    ORDER BY q.created_at DESC, q.id DESC
    LIMIT 1
) AS pr ON TRUE
WHERE m.deleted_at IS NULL
"""


def upgrade() -> None:
    op.execute(
        "ALTER TABLE messages ADD COLUMN content_tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english'::regconfig, content)) STORED"
    )
    op.create_index(
        "ix_messages_content_tsv",
        "messages",
        ["content_tsv"],
        unique=False,
        postgresql_using="gin",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_messages_content_trgm",
        "messages",
        ["content"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"content": "gin_trgm_ops"},
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute(
        "CREATE OR REPLACE VIEW v_message_analysis AS"
        + _VIEW_BODY.format(extra=",\n    m.content_tsv         AS content_tsv")
    )


def downgrade() -> None:
    op.execute("DROP VIEW v_message_analysis")
    op.execute("CREATE VIEW v_message_analysis AS" + _VIEW_BODY.format(extra=""))
    op.drop_index("ix_messages_content_trgm", table_name="messages")
    op.drop_index("ix_messages_content_tsv", table_name="messages")
    op.execute("ALTER TABLE messages DROP COLUMN content_tsv")
