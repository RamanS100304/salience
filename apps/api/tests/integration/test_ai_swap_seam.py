"""The swap seam, proven: a provider nobody shipped, selected by ``AI_PROVIDER``.

This is the test the whole architecture is written for (ADR-005, §7.3). It
defines a second provider *inside this file* — three small classes satisfying
the three Protocols and nothing else — registers it under a name, sets
``AI_PROVIDER`` to that name, and drives the real application over HTTP against
the real database.

No router, service, repository, schema, model or migration is patched or
overridden. If this test needed any of that, the seam would be broken, and the
Semester-2 MentalBERT swap would be a refactor rather than a configuration
change.

It then switches back to the mock and re-analyses the same turn, which is the
other half of the promise: a new provider produces new predictions bound to new
``model_versions`` rows, and the old provider's predictions stay exactly as they
were (ADR-009).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.ai.contracts import DistressPrediction, EmotionPrediction, ExplanationToken
from app.ai.labels import Emotion, RiskLevel
from app.ai.pipeline import ProviderBundle
from app.ai.registry import registry
from app.core.config import Settings, get_settings
from app.core.database import get_sessionmaker
from app.main import create_app
from app.models.model_version import ModelVersion
from tests.integration import requires_database
from tests.integration.test_analysis_flow import conversation
from tests.integration.test_conversation_flow import actor

pytestmark = [pytest.mark.integration, requires_database]

PROVIDER = "keyword-test"


# ----------------------------------------- a provider that exists only here --
class KeywordDistress:
    """Says High if the word "help" appears, Low otherwise. Nothing else."""

    name = "keyword-distress"
    version = "0.0.1-test"

    def predict(self, text: str) -> DistressPrediction:
        level: RiskLevel = "High" if "help" in text.lower().split() else "Low"
        return DistressPrediction(risk_level=level, risk_confidence=0.77)


class KeywordEmotion:
    name = "keyword-emotion"
    version = "0.0.1-test"

    def predict(self, text: str) -> EmotionPrediction:
        emotion: Emotion = "Fear" if "help" in text.lower().split() else "Neutral"
        return EmotionPrediction(primary_emotion=emotion, emotion_confidence=0.66)


class KeywordExplainer:
    name = "keyword-explainer"
    version = "0.0.1-test"

    def generate(
        self, text: str, *, risk_level: RiskLevel, emotion: Emotion
    ) -> list[ExplanationToken]:
        return [
            ExplanationToken(word=word, weight=1.0, type="risk_driver")
            for word in text.split()
            if word.lower() == "help"
        ]


def create_keyword_providers(settings: Settings) -> ProviderBundle:
    return ProviderBundle(
        distress=KeywordDistress(), emotion=KeywordEmotion(), explainability=KeywordExplainer()
    )


# ------------------------------------------------------------------- fixtures --
@pytest.fixture
def keyword_provider() -> Iterator[str]:
    registry.register(PROVIDER, create_keyword_providers)
    try:
        yield PROVIDER
    finally:
        registry.unregister(PROVIDER)


@asynccontextmanager
async def client_for(provider: str) -> AsyncIterator[AsyncClient]:
    """The real application, configured exactly as an operator would: one variable."""
    settings = get_settings().model_copy(update={"AI_PROVIDER": provider})
    transport = ASGITransport(app=create_app(settings))
    async with AsyncClient(transport=transport, base_url="http://testserver/api/v1") as client:
        yield client


# ---------------------------------------------------------------------- tests --
class TestTheSwapSeam:
    async def test_a_provider_registered_by_name_serves_every_endpoint_unchanged(
        self, api: AsyncClient, keyword_provider: str
    ) -> None:
        headers = await actor(api, "swap@salience.example.com")
        session, (turn,) = await conversation(api, headers, [("SUBJECT", "Please help me")])

        async with client_for(keyword_provider) as swapped:
            models = (await swapped.get("/models", headers=headers)).json()
            analysed = await swapped.post(f"/messages/{turn['id']}:analyze", headers=headers)
            transcript = (
                await swapped.get(f"/sessions/{session['id']}/messages", headers=headers)
            ).json()

        assert models["provider"] == keyword_provider
        assert models["distress"]["name"] == "keyword-distress"

        assert analysed.status_code == 201, analysed.text
        body = analysed.json()
        assert body["result"] == {
            "risk_level": "High",
            "risk_confidence": 0.77,
            "primary_emotion": "Fear",
            "emotion_confidence": 0.66,
            "explainability": [{"word": "help", "weight": 1.0, "type": "risk_driver"}],
        }
        assert {part["provider"] for part in body["models"].values()} == {keyword_provider}
        assert transcript["items"][0]["analysis"] == body

    async def test_swapping_back_adds_a_prediction_and_rewrites_none(
        self, api: AsyncClient, keyword_provider: str
    ) -> None:
        headers = await actor(api, "swap-back@salience.example.com")
        _, (turn,) = await conversation(api, headers, [("SUBJECT", "Please help me")])

        async with client_for(keyword_provider) as swapped:
            from_keyword = (
                await swapped.post(f"/messages/{turn['id']}:analyze", headers=headers)
            ).json()
        async with client_for("mock") as mock:
            from_mock = await mock.post(f"/messages/{turn['id']}:analyze", headers=headers)
            history = (
                await mock.get(f"/messages/{turn['id']}/predictions", headers=headers)
            ).json()

        # A different model triple, so a new prediction rather than the old one.
        assert from_mock.status_code == 201
        assert from_mock.json()["id"] != from_keyword["id"]
        # And the old one is exactly as it was: same id, same result, same models.
        assert [item["id"] for item in history["items"]] == [
            from_mock.json()["id"],
            from_keyword["id"],
        ]
        assert history["items"][1] == {
            **from_keyword,
            "models": {
                kind: {**part, "is_active": False} for kind, part in from_keyword["models"].items()
            },
        }

        async with get_sessionmaker()() as db:
            rows = (await db.execute(select(ModelVersion))).scalars().all()
        active = {(row.provider, row.kind.value) for row in rows if row.is_active}
        assert active == {("mock", "DISTRESS"), ("mock", "EMOTION"), ("mock", "EXPLAINABILITY")}
        assert {row.provider for row in rows} == {"mock", keyword_provider}

    def test_the_setting_accepts_a_provider_config_has_never_heard_of(
        self, keyword_provider: str
    ) -> None:
        """``AI_PROVIDER`` is validated against the registry, not a list in
        ``core/config.py`` — that is what keeps a new provider inside ``app/ai/``."""
        settings = Settings(
            DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
            DIRECT_DATABASE_URL="postgresql+psycopg://u:p@localhost/db",
            AI_PROVIDER=keyword_provider,
        )
        assert registry.build(settings.AI_PROVIDER, settings).identity.provider == keyword_provider
