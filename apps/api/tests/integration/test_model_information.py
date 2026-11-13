"""``GET /models/information`` over HTTP and PostgreSQL (M9, ADR-080).

Every role reads it; nobody signed out does. Under the mock it says the
provider describes nothing. A provider defined only in this file, selected by
``AI_PROVIDER`` exactly as in ``test_ai_swap_seam.py``, has its description
served unchanged — the route adds nothing of its own. And it costs one
statement, the caller, because the description is built once at startup.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from httpx import AsyncClient

from app.ai.description import EmotionDescription, ModelDescription, ModelSummary, RiskBand
from app.ai.labels import EMOTIONS
from app.ai.pipeline import ProviderBundle
from app.ai.registry import registry
from app.core.config import Settings
from app.core.permissions import Role
from tests.integration import requires_database
from tests.integration.test_ai_swap_seam import (
    KeywordDistress,
    KeywordEmotion,
    KeywordExplainer,
    client_for,
)
from tests.integration.test_conversation_flow import actor
from tests.integration.test_round_trips import statements

pytestmark = [pytest.mark.integration, requires_database]

PROVIDER = "described-test"

DESCRIPTION = ModelDescription(
    risk_model=ModelSummary(name="Risk model t1", does="Reads one message."),
    emotion_model=ModelSummary(name="Emotion model t1", does="Names its emotion."),
    risk_bands=(
        RiskBand(level="High", cutoff=0.9, catches=0.8),
        RiskBand(level="Medium", cutoff=0.3, catches=0.95),
    ),
    catches_measured_on="held-back test posts",
    cutoffs_reason="Missing a person costs more than a false alarm.",
    emotions=tuple(
        EmotionDescription(emotion=label, cutoff=0.5, meaning=f"{label}, plainly")
        for label in EMOTIONS
    ),
    second_emotion=False,
    limitations=("Reads one message at a time.",),
    notes="current",
)


def create_described_providers(settings: Settings) -> ProviderBundle:
    return ProviderBundle(
        distress=KeywordDistress(),
        emotion=KeywordEmotion(),
        explainability=KeywordExplainer(),
        description=DESCRIPTION,
    )


@pytest.fixture
def described_provider() -> Iterator[str]:
    registry.register(PROVIDER, create_described_providers)
    try:
        yield PROVIDER
    finally:
        registry.unregister(PROVIDER)


class TestWhoMayRead:
    @pytest.mark.parametrize("role", [Role.ADMIN, Role.RESEARCHER, Role.REVIEWER])
    async def test_every_role_reads_it(self, api: AsyncClient, role: Role) -> None:
        headers = await actor(
            api, f"model-info-{role.value.lower()}@salience.example.com", role=role
        )

        response = await api.get("/models/information", headers=headers)

        assert response.status_code == 200, response.text
        assert response.json() == {"provider": "mock", "description": None}

    async def test_nobody_signed_out_does(self, api: AsyncClient) -> None:
        response = await api.get("/models/information")

        assert response.status_code == 401


class TestWhatItSays:
    async def test_a_providers_description_is_served_as_it_gave_it(
        self, api: AsyncClient, described_provider: str
    ) -> None:
        headers = await actor(api, "model-info-swap@salience.example.com", role=Role.REVIEWER)

        async with client_for(described_provider) as swapped:
            response = await swapped.get("/models/information", headers=headers)
            models = await swapped.get("/models", headers=headers)

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["provider"] == described_provider
        assert body["description"] == DESCRIPTION.model_dump(mode="json")
        # Names and versions stay GET /models's; the description carries none.
        assert models.json()["distress"]["name"] == "keyword-distress"
        assert "version" not in str(body["description"])

    async def test_it_costs_one_statement_the_caller(self, api: AsyncClient) -> None:
        headers = await actor(api, "model-info-budget@salience.example.com")
        await api.get("/models/information", headers=headers)

        with statements() as seen:
            response = await api.get("/models/information", headers=headers)

        assert response.status_code == 200
        assert len(seen) == 1, seen
