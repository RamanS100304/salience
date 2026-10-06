"""ADR-009 as a property of the database, asserted behind the API.

``alembic check`` compares tables, columns and indexes; it cannot see a
trigger. These tests are what stop someone from dropping one in a later
migration and leaving prediction immutability as a comment.

Every write here goes straight at the tables with SQL, deliberately bypassing
the repository — the point is that even code which does not know the rule
cannot break it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_sessionmaker
from app.core.ids import uuid7
from tests.integration import requires_database
from tests.integration.test_analysis_flow import RISKY, conversation
from tests.integration.test_conversation_flow import actor

pytestmark = [pytest.mark.integration, requires_database]


@pytest.fixture
async def analysed(api: AsyncClient) -> dict[str, Any]:
    """One completed prediction, made through the API."""
    headers = await actor(api, "immutable@salience.example.com")
    _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])
    response = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)
    assert response.status_code == 201
    return dict(response.json())


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


async def refused(db: AsyncSession, sql: str, **params: object) -> str:
    """Run ``sql``, expect the database to refuse it, and return why."""
    with pytest.raises(IntegrityError) as caught:
        await db.execute(text(sql), params)
    await db.rollback()
    return str(caught.value.orig)


class TestACompletedPredictionIsFinal:
    async def test_its_result_cannot_be_rewritten(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        reason = await refused(
            db, "UPDATE predictions SET risk_level = 'Low' WHERE id = :id", id=analysed["id"]
        )
        assert "can no longer be modified" in reason

    async def test_it_cannot_be_failed_after_the_fact(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        await refused(
            db,
            "UPDATE predictions SET status = 'FAILED', error_code = 'X', risk_level = NULL "
            "WHERE id = :id",
            id=analysed["id"],
        )

    async def test_its_explanation_cannot_be_edited(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        reason = await refused(
            db,
            "UPDATE explanation_tokens SET weight = 0.01 WHERE prediction_id = :id",
            id=analysed["id"],
        )
        assert "can never be modified" in reason

    async def test_its_explanation_cannot_be_extended(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        reason = await refused(
            db,
            "INSERT INTO explanation_tokens (id, prediction_id, position, word, weight, type) "
            "VALUES (:token, :id, 99, 'appended', 0.5, 'risk_driver')",
            token=uuid7(),
            id=analysed["id"],
        )
        assert "its explanation is final" in reason


class TestAPendingPredictionMovesOnceAndOnlyForward:
    async def _pending(self, db: AsyncSession, template: dict[str, Any]) -> str:
        """A second, PENDING prediction for the same message under the same models
        is impossible (the live index), so this one is bound to a fresh message."""
        message_id = (
            await db.execute(
                text(
                    "INSERT INTO messages (id, session_id, sequence_no, speaker, content) "
                    "SELECT :id, session_id, sequence_no + 1, 'SUBJECT', 'another turn' "
                    "FROM messages WHERE id = :source RETURNING id"
                ),
                {"id": uuid7(), "source": template["message_id"]},
            )
        ).scalar_one()
        prediction_id = uuid7()
        models = template["models"]
        await db.execute(
            text(
                "INSERT INTO predictions (id, message_id, distress_model_version_id, "
                "emotion_model_version_id, explainability_model_version_id) "
                "VALUES (:id, :message, :d, :e, :x)"
            ),
            {
                "id": prediction_id,
                "message": message_id,
                "d": models["distress"]["id"],
                "e": models["emotion"]["id"],
                "x": models["explainability"]["id"],
            },
        )
        await db.commit()
        return str(prediction_id)

    async def test_it_cannot_be_rebound_to_another_message(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        pending = await self._pending(db, analysed)
        reason = await refused(
            db,
            "UPDATE predictions SET message_id = :other, status = 'FAILED', "
            "error_code = 'X', completed_at = now() WHERE id = :id",
            other=analysed["message_id"],
            id=pending,
        )
        assert "re-bound" in reason

    async def test_it_cannot_stay_pending_through_an_update(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        pending = await self._pending(db, analysed)
        reason = await refused(
            db, "UPDATE predictions SET latency_ms = 5 WHERE id = :id", id=pending
        )
        assert "may leave PENDING only" in reason

    async def test_completing_without_a_result_violates_the_check(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        pending = await self._pending(db, analysed)
        reason = await refused(
            db,
            "UPDATE predictions SET status = 'COMPLETED', completed_at = now() WHERE id = :id",
            id=pending,
        )
        assert "ck_predictions_result_iff_completed" in reason

    async def test_an_emotion_outside_the_frozen_eight_is_refused(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        pending = await self._pending(db, analysed)
        reason = await refused(
            db,
            "UPDATE predictions SET status = 'COMPLETED', completed_at = now(), "
            "risk_level = 'Low', risk_confidence = 0.5, primary_emotion = 'Boredom', "
            "emotion_confidence = 0.5 WHERE id = :id",
            id=pending,
        )
        assert "ck_predictions_primary_emotion_vocabulary" in reason


class TestDeletionIsLeftToThePurge:
    async def test_hard_deleting_a_message_takes_its_predictions_with_it(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        """ADR-007's admin purge must still work: the triggers guard UPDATE and
        INSERT, never DELETE, and the foreign keys cascade."""
        await db.execute(
            text("DELETE FROM messages WHERE id = :id"), {"id": analysed["message_id"]}
        )
        await db.commit()

        remaining = (
            await db.execute(
                text(
                    "SELECT (SELECT count(*) FROM predictions), "
                    "(SELECT count(*) FROM explanation_tokens)"
                )
            )
        ).one()
        assert tuple(remaining) == (0, 0)

    async def test_a_model_version_in_use_cannot_be_deleted(
        self, analysed: dict[str, Any], db: AsyncSession
    ) -> None:
        reason = await refused(
            db,
            "DELETE FROM model_versions WHERE id = :id",
            id=analysed["models"]["distress"]["id"],
        )
        assert "fk_predictions_distress_model_version_id_model_versions" in reason
