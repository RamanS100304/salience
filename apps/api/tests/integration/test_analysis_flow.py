"""Analysis end to end over HTTP, against a real PostgreSQL.

What only a real database can prove, and so what this module is for:

* that the PENDING → COMPLETED/FAILED lifecycle commits where it says it does —
  a provider failure leaves a FAILED row behind *and* answers 502;
* that the partial unique index really arbitrates concurrent analyses of one
  message — run as a race, not described in a docstring;
* that model registration survives eight first-ever analyses landing at once;
* that every role gets exactly what §6.3 says, including the Reviewer;
* that ``messages:bulk`` now honours ``Idempotency-Key``, including under a race.

ADR-009's triggers have their own module, ``test_prediction_immutability.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.core.enums import PredictionStatus
from app.core.ids import uuid7
from app.core.permissions import Role
from app.main import create_app
from app.models.audit_log import AuditAction, AuditLog
from app.models.message import Message
from app.models.model_version import ModelVersion
from app.models.prediction import Prediction, PredictionToken
from tests.integration import requires_database
from tests.integration.test_conversation_flow import actor, make_person, make_session

pytestmark = [pytest.mark.integration, requires_database]

RISKY = "I feel trapped and exhausted, there is no way out."
CALM = "Had a lovely day with my family, feeling hopeful about the future."


# --------------------------------------------------------------------- setup --
@asynccontextmanager
async def client_with(**overrides: object) -> AsyncIterator[AsyncClient]:
    """An API client whose application runs with some settings changed."""
    settings = get_settings().model_copy(update=overrides)
    transport = ASGITransport(app=create_app(settings))
    async with AsyncClient(transport=transport, base_url="http://testserver/api/v1") as client:
        yield client


async def conversation(
    api: AsyncClient, headers: dict[str, str], turns: list[tuple[str, str]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A subject, a conversation, and the given ``(speaker, text)`` turns."""
    person = await make_person(api, headers, f"Person {uuid7().hex[-8:]}")
    session = await make_session(api, headers, person["id"])
    imported = await api.post(
        f"/sessions/{session['id']}/messages:bulk",
        json={"messages": [{"speaker": speaker, "content": text} for speaker, text in turns]},
        headers=headers,
    )
    assert imported.status_code == 201, imported.text
    transcript = await api.get(f"/sessions/{session['id']}/messages", headers=headers)
    return session, list(transcript.json()["items"])


async def count(model: type[Any], *where: Any) -> int:
    async with get_sessionmaker()() as db:
        query = select(func.count()).select_from(model)
        if where:
            query = query.where(*where)
        return int((await db.execute(query)).scalar_one())


# ------------------------------------------------------------------- analyse --
class TestAnalysingAMessage:
    async def test_a_subject_turn_is_analysed_into_the_exact_contract(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "analyse@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])

        response = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["status"] == "COMPLETED"
        assert body["error"] is None
        result = body["result"]
        assert list(result) == [
            "risk_level",
            "risk_confidence",
            "primary_emotion",
            "emotion_confidence",
            "explainability",
        ]
        assert result["risk_level"] == "High"
        assert result["primary_emotion"] == "Despair"
        assert [t["word"] for t in result["explainability"]] == ["trapped", "exhausted"]
        assert all(list(t) == ["word", "weight", "type"] for t in result["explainability"])
        assert body["models"]["distress"]["provider"] == "mock"
        assert body["models"]["distress"]["kind"] == "DISTRESS"
        assert body["latency_ms"] is not None
        assert body["completed_at"] is not None

    async def test_analysing_again_returns_the_same_prediction_and_runs_nothing(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "again@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])

        first = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)
        second = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert first.status_code == 201
        assert second.status_code == 200
        assert second.json() == first.json()
        assert await count(Prediction) == 1
        assert await count(PredictionToken) == 2

    async def test_what_is_read_back_is_byte_identical_to_what_was_returned(
        self, api: AsyncClient
    ) -> None:
        """The pipeline quantises to the column's scale, so nothing drifts in storage."""
        headers = await actor(api, "readback@salience.example.com")
        session, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])

        analysed = (await api.post(f"/messages/{turn['id']}:analyze", headers=headers)).json()
        history = (await api.get(f"/messages/{turn['id']}/predictions", headers=headers)).json()
        transcript = (await api.get(f"/sessions/{session['id']}/messages", headers=headers)).json()

        assert history["items"] == [analysed]
        assert transcript["items"][0]["analysis"] == analysed

    async def test_only_subject_turns_are_analysed(self, api: AsyncClient) -> None:
        headers = await actor(api, "speaker@salience.example.com")
        _, turns = await conversation(
            api, headers, [("COUNSELOR", "How have you been sleeping?"), ("SYSTEM", "Paused")]
        )

        for turn in turns:
            response = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)
            assert response.status_code == 422
            assert response.json()["code"] == "MESSAGE_NOT_ANALYSABLE"
        assert await count(Prediction) == 0

    async def test_the_transcript_carries_each_turns_latest_analysis(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "transcript@salience.example.com")
        session, turns = await conversation(
            api,
            headers,
            [("SUBJECT", RISKY), ("COUNSELOR", "That sounds exhausting."), ("SUBJECT", CALM)],
        )
        await api.post(f"/messages/{turns[0]['id']}:analyze", headers=headers)

        items = (await api.get(f"/sessions/{session['id']}/messages", headers=headers)).json()[
            "items"
        ]

        assert items[0]["analysis"]["result"]["risk_level"] == "High"
        assert items[1]["analysis"] is None
        assert items[2]["analysis"] is None

    async def test_a_closed_conversation_can_still_be_analysed(self, api: AsyncClient) -> None:
        """Analysis does not change the transcript, so ADR-029 does not apply —
        and re-running an old conversation under a new model is Semester 2's job."""
        headers = await actor(api, "closed@salience.example.com")
        session, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])
        closed = await api.patch(
            f"/sessions/{session['id']}", json={"status": "CLOSED"}, headers=headers
        )
        assert closed.status_code == 200, closed.text

        response = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert response.status_code == 201

    async def test_the_audit_entry_records_the_outcome_but_never_the_result(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "audited@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])
        prediction = (await api.post(f"/messages/{turn['id']}:analyze", headers=headers)).json()

        async with get_sessionmaker()() as db:
            entry = (
                await db.execute(
                    select(AuditLog).where(AuditLog.action == AuditAction.MESSAGE_ANALYZED)
                )
            ).scalar_one()

        assert str(entry.entity_id) == turn["id"]
        assert entry.changes["prediction_id"] == prediction["id"]
        assert entry.changes["status"] == "COMPLETED"
        flattened = str(entry.changes)
        assert "trapped" not in flattened
        assert "High" not in flattened
        assert "Despair" not in flattened

    async def test_the_running_models_are_registered_once_and_active(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "models@salience.example.com")
        before = (await api.get("/models", headers=headers)).json()
        assert before["provider"] == "mock"
        assert before["distress"]["model_version_id"] is None

        _, turns = await conversation(api, headers, [("SUBJECT", RISKY), ("SUBJECT", CALM)])
        for turn in turns:
            await api.post(f"/messages/{turn['id']}:analyze", headers=headers)

        after = (await api.get("/models", headers=headers)).json()
        assert after["distress"]["model_version_id"] is not None
        assert await count(ModelVersion) == 3
        assert await count(ModelVersion, ModelVersion.is_active.is_(True)) == 3


# ------------------------------------------------------------------- failure --
class TestProviderFailure:
    async def test_a_failure_is_recorded_before_the_502_and_a_retry_succeeds(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "failure@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])

        async with client_with(AI_MOCK_FAILURE_RATE=1.0) as failing:
            response = await failing.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert response.status_code == 502
        assert response.headers["content-type"].startswith("application/problem+json")
        problem = response.json()
        assert problem["code"] == "AI_PROVIDER_ERROR"
        assert "distress stage failed" in problem["detail"]

        failed = (await api.get(f"/messages/{turn['id']}/predictions", headers=headers)).json()
        assert failed["meta"]["total_items"] == 1
        (record,) = failed["items"]
        assert record["status"] == "FAILED"
        assert record["result"] is None
        assert record["error"]["code"] == "INFERENCE_FAILED"
        assert "AI_MOCK_FAILURE_RATE" in record["error"]["message"]

        retried = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)
        assert retried.status_code == 201
        history = (await api.get(f"/messages/{turn['id']}/predictions", headers=headers)).json()
        assert [item["status"] for item in history["items"]] == ["COMPLETED", "FAILED"]

    async def test_an_unknown_provider_is_a_problem_document_not_a_crash(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "unknown@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])

        async with client_with(AI_PROVIDER="nobody-registered-this") as broken:
            response = await broken.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert response.status_code == 503
        assert response.json()["code"] == "AI_PROVIDER_UNAVAILABLE"


# --------------------------------------------------------------- abandonment --
class TestAbandonedAttempts:
    async def _registered_models(self, api: AsyncClient, headers: dict[str, str]) -> Any:
        _, (warmup,) = await conversation(api, headers, [("SUBJECT", CALM)])
        await api.post(f"/messages/{warmup['id']}:analyze", headers=headers)
        async with get_sessionmaker()() as db:
            return (await db.execute(select(Prediction))).scalars().one()

    async def _pending(self, template: Any, message_id: str, *, age: timedelta) -> None:
        async with get_sessionmaker()() as db:
            db.add(
                Prediction(
                    id=uuid7(),
                    message_id=message_id,
                    distress_model_version_id=template.distress_model_version_id,
                    emotion_model_version_id=template.emotion_model_version_id,
                    explainability_model_version_id=template.explainability_model_version_id,
                    status=PredictionStatus.PENDING,
                    created_at=datetime.now(UTC) - age,
                )
            )
            await db.commit()

    async def test_a_stale_pending_attempt_is_failed_and_replaced(self, api: AsyncClient) -> None:
        headers = await actor(api, "stale@salience.example.com")
        template = await self._registered_models(api, headers)
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])
        await self._pending(template, turn["id"], age=timedelta(minutes=30))

        response = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert response.status_code == 201, response.text
        history = (await api.get(f"/messages/{turn['id']}/predictions", headers=headers)).json()
        assert [item["status"] for item in history["items"]] == ["COMPLETED", "FAILED"]
        assert history["items"][1]["error"]["code"] == "ANALYSIS_ABANDONED"

    async def test_a_fresh_pending_attempt_is_left_alone(self, api: AsyncClient) -> None:
        headers = await actor(api, "fresh@salience.example.com")
        template = await self._registered_models(api, headers)
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])
        await self._pending(template, turn["id"], age=timedelta(seconds=5))

        response = await api.post(f"/messages/{turn['id']}:analyze", headers=headers)

        assert response.status_code == 409
        assert response.json()["code"] == "ANALYSIS_IN_PROGRESS"


# --------------------------------------------------------------- concurrency --
class TestConcurrency:
    async def test_eight_concurrent_analyses_of_one_message_produce_one_prediction(
        self, api: AsyncClient
    ) -> None:
        """Run as an actual race. The simulated latency holds every request
        inside inference long enough that they genuinely overlap; only the
        partial unique index can decide between them."""
        headers = await actor(api, "race@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", RISKY)])

        async with client_with(AI_MOCK_LATENCY_MS=300) as slow:
            responses = await asyncio.gather(
                *(slow.post(f"/messages/{turn['id']}:analyze", headers=headers) for _ in range(8))
            )

        statuses = sorted(r.status_code for r in responses)
        assert statuses.count(201) == 1, [r.text for r in responses]
        assert set(statuses) <= {200, 201, 409}
        assert all(
            r.json()["code"] == "ANALYSIS_IN_PROGRESS" for r in responses if r.status_code == 409
        )
        assert await count(Prediction) == 1
        assert await count(Prediction, Prediction.status == PredictionStatus.COMPLETED) == 1

    async def test_first_ever_analyses_landing_together_register_the_models_once(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "registration@salience.example.com")
        _, turns = await conversation(api, headers, [("SUBJECT", f"{RISKY} {i}") for i in range(8)])

        responses = await asyncio.gather(
            *(api.post(f"/messages/{turn['id']}:analyze", headers=headers) for turn in turns)
        )

        assert [r.status_code for r in responses] == [201] * 8, [r.text for r in responses]
        assert await count(ModelVersion) == 3
        assert await count(ModelVersion, ModelVersion.is_active.is_(True)) == 3


# ---------------------------------------------------------------- re-analysis --
class TestConversationReanalysis:
    async def test_batches_walk_the_conversation_and_skip_other_speakers(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "batches@salience.example.com")
        turns = [("SUBJECT", f"{RISKY} ({i})") for i in range(5)]
        turns[1:1] = [("COUNSELOR", "Go on.")]
        turns.append(("SYSTEM", "Recording stopped"))
        session, _ = await conversation(api, headers, turns)
        url = f"/sessions/{session['id']}:analyze"

        first = (await api.post(url, params={"limit": 2}, headers=headers)).json()
        assert first["attempted"] == 2
        assert first["completed"] == 2
        assert [o["sequence_no"] for o in first["outcomes"]] == [1, 3]
        assert first["progress"] == {
            "subject_messages": 5,
            "up_to_date": 2,
            "in_progress": 0,
            "awaiting": 3,
            "other_speakers": 2,
        }

        second = (await api.post(url, params={"limit": 10}, headers=headers)).json()
        assert second["attempted"] == 3
        assert second["progress"]["awaiting"] == 0

        third = (await api.post(url, headers=headers)).json()
        assert third["attempted"] == 0
        assert third["progress"]["up_to_date"] == 5
        assert await count(Prediction) == 5

    async def test_a_failing_provider_is_reported_per_turn_not_as_an_error(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "batchfail@salience.example.com")
        session, _ = await conversation(api, headers, [("SUBJECT", RISKY), ("SUBJECT", CALM)])

        async with client_with(AI_MOCK_FAILURE_RATE=1.0) as failing:
            response = await failing.post(f"/sessions/{session['id']}:analyze", headers=headers)

        assert response.status_code == 200
        body = response.json()
        assert body["attempted"] == 2
        assert body["failed"] == 2
        assert {o["error_code"] for o in body["outcomes"]} == {"INFERENCE_FAILED"}
        assert body["progress"]["awaiting"] == 2

        healed = (await api.post(f"/sessions/{session['id']}:analyze", headers=headers)).json()
        assert healed["completed"] == 2
        assert healed["progress"]["awaiting"] == 0

    async def test_the_batch_size_is_bounded(self, api: AsyncClient) -> None:
        headers = await actor(api, "bounded@salience.example.com")
        session, _ = await conversation(api, headers, [("SUBJECT", RISKY)])

        response = await api.post(
            f"/sessions/{session['id']}:analyze", params={"limit": 101}, headers=headers
        )

        assert response.status_code == 422


# --------------------------------------------------------------------- roles --
class TestEveryRole:
    async def test_a_reviewer_reads_analyses_but_cannot_run_them(self, api: AsyncClient) -> None:
        owner = await actor(api, "owner@salience.example.com")
        reviewer = await actor(api, "reviewer@salience.example.com", role=Role.REVIEWER)
        session, (turn,) = await conversation(api, owner, [("SUBJECT", RISKY)])
        await api.post(f"/messages/{turn['id']}:analyze", headers=owner)

        refused = await api.post(f"/messages/{turn['id']}:analyze", headers=reviewer)
        refused_batch = await api.post(f"/sessions/{session['id']}:analyze", headers=reviewer)
        assert refused.status_code == 403
        assert refused.json()["code"] == "PERMISSION_DENIED"
        assert refused_batch.status_code == 403

        history = await api.get(f"/messages/{turn['id']}/predictions", headers=reviewer)
        transcript = await api.get(f"/sessions/{session['id']}/messages", headers=reviewer)
        models = await api.get("/models", headers=reviewer)
        assert history.status_code == 200
        assert transcript.json()["items"][0]["analysis"]["status"] == "COMPLETED"
        assert models.status_code == 200

    async def test_a_researcher_cannot_see_or_analyse_another_researchers_subject(
        self, api: AsyncClient
    ) -> None:
        owner = await actor(api, "mine@salience.example.com")
        stranger = await actor(api, "theirs@salience.example.com")
        session, (turn,) = await conversation(api, owner, [("SUBJECT", RISKY)])

        for response in (
            await api.post(f"/messages/{turn['id']}:analyze", headers=stranger),
            await api.post(f"/sessions/{session['id']}:analyze", headers=stranger),
            await api.get(f"/messages/{turn['id']}/predictions", headers=stranger),
        ):
            assert response.status_code == 404, response.text
        assert await count(Prediction) == 0

    async def test_an_admin_analyses_inside_another_researchers_data(
        self, api: AsyncClient
    ) -> None:
        owner = await actor(api, "researcher@salience.example.com")
        admin = await actor(api, "admin@salience.example.com", role=Role.ADMIN)
        _, (turn,) = await conversation(api, owner, [("SUBJECT", RISKY)])

        response = await api.post(f"/messages/{turn['id']}:analyze", headers=admin)

        assert response.status_code == 201


# ------------------------------------------------------ the M3b finding, closed --
class TestImportIdempotency:
    def _body(self, *texts: str) -> dict[str, Any]:
        return {"messages": [{"content": text} for text in texts]}

    async def _session(self, api: AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
        person = await make_person(api, headers, f"Person {uuid7().hex[-8:]}")
        return await make_session(api, headers, person["id"])

    async def test_a_replayed_import_answers_200_with_the_original_range(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "replay@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"
        keyed = {**headers, "Idempotency-Key": "chunk-1"}

        first = await api.post(url, json=self._body("A", "B", "C"), headers=keyed)
        replay = await api.post(url, json=self._body("A", "B", "C"), headers=keyed)

        assert first.status_code == 201
        assert replay.status_code == 200
        assert replay.json() == first.json()
        assert await count(Message, Message.session_id == session["id"]) == 3

    async def test_a_key_reused_for_a_different_import_is_refused(self, api: AsyncClient) -> None:
        headers = await actor(api, "reuse-key@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"
        keyed = {**headers, "Idempotency-Key": "chunk-1"}
        await api.post(url, json=self._body("A", "B"), headers=keyed)

        different = await api.post(url, json=self._body("A", "Not B"), headers=keyed)

        assert different.status_code == 409
        assert different.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
        assert await count(Message, Message.session_id == session["id"]) == 2

    async def test_a_replay_shorter_than_the_original_is_refused(self, api: AsyncClient) -> None:
        """Relies on every row of one import sharing PostgreSQL's transaction
        ``now()`` — asserted here, against the real database, rather than assumed."""
        headers = await actor(api, "prefix@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"
        keyed = {**headers, "Idempotency-Key": "chunk-1"}
        await api.post(url, json=self._body("A", "B", "C"), headers=keyed)

        prefix = await api.post(url, json=self._body("A", "B"), headers=keyed)

        assert prefix.status_code == 409
        assert prefix.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    async def test_turns_appended_after_an_import_do_not_spoil_its_replay(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "after@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"
        keyed = {**headers, "Idempotency-Key": "chunk-1"}
        first = await api.post(url, json=self._body("A", "B"), headers=keyed)
        await api.post(
            f"/sessions/{session['id']}/messages", json={"content": "B"}, headers=headers
        )

        replay = await api.post(url, json=self._body("A", "B"), headers=keyed)

        assert replay.status_code == 200
        assert replay.json()["last_sequence_no"] == first.json()["last_sequence_no"]
        assert replay.json()["message_count"] == 3

    async def test_concurrent_retries_of_one_chunk_import_it_once(self, api: AsyncClient) -> None:
        """The case the key exists for: a response lost, a retry sent while the
        first request may still be running. The check is inside the session lock."""
        headers = await actor(api, "chunk-race@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"
        keyed = {**headers, "Idempotency-Key": "chunk-7"}
        body = self._body(*(f"Turn {i}" for i in range(50)))

        responses = await asyncio.gather(
            *(api.post(url, json=body, headers=keyed) for _ in range(6))
        )

        assert sorted(r.status_code for r in responses) == [200] * 5 + [201]
        assert len({r.json()["first_sequence_no"] for r in responses}) == 1
        assert await count(Message, Message.session_id == session["id"]) == 50

    async def test_deleting_a_turn_does_not_make_the_key_reusable(self, api: AsyncClient) -> None:
        headers = await actor(api, "spent@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"
        keyed = {**headers, "Idempotency-Key": "chunk-1"}
        await api.post(url, json=self._body("A", "B"), headers=keyed)
        first_turn = (await api.get(f"/sessions/{session['id']}/messages", headers=headers)).json()[
            "items"
        ][0]
        await api.delete(f"/messages/{first_turn['id']}", headers=headers)

        replay = await api.post(url, json=self._body("A", "B"), headers=keyed)

        assert replay.status_code == 200
        assert replay.json()["message_count"] == 1
        assert await count(Message, Message.session_id == session["id"]) == 2

    async def test_an_import_without_a_key_behaves_exactly_as_before(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "nokey@salience.example.com")
        session = await self._session(api, headers)
        url = f"/sessions/{session['id']}/messages:bulk"

        first = await api.post(url, json=self._body("A"), headers=headers)
        second = await api.post(url, json=self._body("A"), headers=headers)

        assert (first.status_code, second.status_code) == (201, 201)
        assert await count(Message, Message.session_id == session["id"]) == 2
