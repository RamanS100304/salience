"""Assembles the mock provider bundle from settings.

This factory is the only thing ``registry.py`` knows about the mock. Everything
it needs from the environment is read here, so the registry stays a table of
names and the mock's configuration stays inside the mock.
"""

from __future__ import annotations

from app.ai.mock.distress_classifier import MockDistressClassifier
from app.ai.mock.emotion_classifier import MockEmotionClassifier
from app.ai.mock.explainability_service import MockExplainabilityService
from app.ai.mock.simulation import MockRuntime
from app.ai.pipeline import ProviderBundle
from app.core.config import Settings


def create_mock_providers(settings: Settings) -> ProviderBundle:
    runtime = MockRuntime(
        latency_ms=settings.AI_MOCK_LATENCY_MS,
        failure_rate=settings.AI_MOCK_FAILURE_RATE,
    )
    return ProviderBundle(
        distress=MockDistressClassifier(runtime),
        emotion=MockEmotionClassifier(),
        explainability=MockExplainabilityService(),
    )
