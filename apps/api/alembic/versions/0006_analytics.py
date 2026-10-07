"""Analytics: the ``v_message_analysis`` view and the date-range index.

Revision ID: 0006
Revises: 0005
Created: 2026-10-06

One view and one index. Worth reading before changing:

* **``v_message_analysis`` is one row per live turn** (architecture §4.3).
  A turn whose conversation or subject is soft-deleted is not in it, so a
  deleted subject leaves every chart the moment it is deleted (ADR-007).
* **Each row carries the turn's latest COMPLETED prediction, or nulls.**
  "Latest" is by ``created_at``, then ``id``, so a re-analysis under new models
  replaces the old result and a FAILED or PENDING attempt never displaces a
  result (ADR-053). Activity counts every turn; risk metrics count the rows
  whose ``prediction_id`` is not null.
* **``risk_score`` is ``RISK_SCORE`` from ``app/ai/labels.py``**, written out
  here because a migration must not import application code that may change
  after it has run. ``tests/integration/test_analytics_flow.py`` asserts the two
  agree, so a change to one without the other fails the suite.
* **``owner_id``, ``person_id`` and ``session_id`` are columns** so that the
  caller's read scope (``ConversationAccessPolicy.read_scope``) is a ``WHERE``
  clause on the view, never a filter applied in Python.
* **``ix_messages_sent_live``** serves the date range every analytics query
  starts from. Measured on 99,000 turns (``EXPLAIN ANALYZE``, median of five):
  a Researcher's 30-day dashboard 35.6 → 28.8 ms and one subject's year
  9.6 → 5.8 ms. An Admin's dashboard reads most turns either way and does not
  change. Kept because a Researcher's own dashboard is the common case.
* **The planned partial index ``predictions (message_id) WHERE status =
  'COMPLETED'`` (architecture §4.2) is not created.** Measured on the same data
  it changed nothing (within 2 ms on every read): a turn has one or two
  predictions, so ``ix_predictions_message_created`` already finds the latest
  in one probe. The module record (``architecture/09-…`` §2) has the table.

``alembic check`` cannot see a view. The index is declared on the ``Message``
model as well, so ``alembic check`` keeps reporting no drift.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VIEW = """
CREATE VIEW v_message_analysis AS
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
    pr.completed_at       AS analysed_at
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
    op.create_index(
        "ix_messages_sent_live",
        "messages",
        ["sent_at"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute(VIEW)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_message_analysis")
    op.drop_index("ix_messages_sent_live", table_name="messages")
