"""The AI contract test — what makes the MentalBERT swap safe (§11, Testing).

Two promises are checked here, and the second is the one the brief names:

1. ``AnalysisResult`` serialises to **exactly** the JSON in the project brief —
   the same keys, in the same order, with nothing added.
2. **The mock's output validates against ``AnalysisResult``, and its emotions
   are a subset of the frozen eight** (ADR-015).

Any provider registered later can be pointed at the same assertions; the swap
seam test does exactly that for a provider defined inside the test.
"""

from __future__ import annotations

import json
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from app.ai.contracts import (
    AnalysisResult,
    DistressClassifier,
    EmotionClassifier,
    EmotionPrediction,
    ExplainabilityService,
    ExplanationToken,
)
from app.ai.labels import EMOTIONS, RISK_LEVELS, TOKEN_TYPES, Emotion
from app.ai.mock.distress_classifier import MockDistressClassifier
from app.ai.mock.emotion_classifier import MockEmotionClassifier
from app.ai.mock.explainability_service import MockExplainabilityService
from app.ai.mock.simulation import MockRuntime
from app.ai.pipeline import AnalysisPipeline, ProviderBundle
from app.schemas.analysis import secondary_emotion_from

#: Verbatim from the project brief.
BRIEF_EXAMPLE = """
{
  "risk_level": "High",
  "risk_confidence": 0.95,
  "primary_emotion": "Despair",
  "emotion_confidence": 0.88,
  "explainability": [
    {"word": "trapped", "weight": 0.85, "type": "risk_driver"},
    {"word": "exhausted", "weight": 0.60, "type": "risk_driver"}
  ]
}
"""

#: A corpus built to reach every risk level and every one of the eight emotions,
#: plus the awkward cases: negation, intensifiers, typographic apostrophes,
#: hyphenated compounds, repetition, no signal at all, and non-English text.
CORPUS: tuple[str, ...] = (
    "I feel trapped and exhausted, there is no way out.",
    "I want to kill myself. I am so worthless and a burden to everyone.",
    "Everything feels hopeless and pointless and empty.",
    "I have been exhausted and lonely lately",
    "I feel trapped",
    "I am not hopeless, I have support from friends",
    "I don't want to die",
    "I don\u2019t feel okay at all",
    "I keep thinking about self-harm",
    "I am so angry, it is unfair and I hate this",
    "I feel anxious and worried all the time, constantly overthinking",
    "I cried all night, I miss her so much, I am heartbroken",
    "I am terrified and scared to go home, I feel unsafe",
    "Had a lovely day with my family, feeling hopeful about the future.",
    "I was so happy and excited, we laughed all evening and I am proud",
    "ok see you tomorrow",
    "I have not slept properly in three weeks.",
    "trapped trapped trapped",
    "Me siento atrapado y agotado",
    "",
    "   ",
    "1234 5678",
)

EXPECTED_KEYS = [
    "risk_level",
    "risk_confidence",
    "primary_emotion",
    "emotion_confidence",
    "explainability",
]


def mock_pipeline() -> AnalysisPipeline:
    runtime = MockRuntime(latency_ms=0, failure_rate=0.0)
    return AnalysisPipeline(
        "mock",
        ProviderBundle(
            distress=MockDistressClassifier(runtime),
            emotion=MockEmotionClassifier(),
            explainability=MockExplainabilityService(),
        ),
    )


# ---------------------------------------------------------- 1. the exact shape --
class TestTheWireContract:
    def test_the_brief_example_validates_and_serialises_back_unchanged(self) -> None:
        source = json.loads(BRIEF_EXAMPLE)
        result = AnalysisResult.model_validate(source)

        assert result.model_dump(mode="json") == source
        assert json.dumps(result.model_dump(mode="json")) == json.dumps(source)

    def test_the_top_level_keys_are_exactly_the_briefs_in_its_order(self) -> None:
        schema = AnalysisResult.model_json_schema()
        assert list(schema["properties"]) == EXPECTED_KEYS
        assert schema["required"] == EXPECTED_KEYS

    def test_a_token_is_exactly_word_weight_type(self) -> None:
        schema = ExplanationToken.model_json_schema()
        assert list(schema["properties"]) == ["word", "weight", "type"]
        assert schema["required"] == ["word", "weight", "type"]

    def test_the_vocabularies_are_closed_enums_in_the_schema(self) -> None:
        defs = AnalysisResult.model_json_schema()
        properties = defs["properties"]
        assert set(properties["risk_level"]["enum"]) == set(RISK_LEVELS)
        assert set(properties["primary_emotion"]["enum"]) == set(EMOTIONS)
        token = defs["$defs"]["ExplanationToken"]["properties"]
        assert set(token["type"]["enum"]) == set(TOKEN_TYPES)

    @pytest.mark.parametrize(
        "change",
        [
            {"risk_level": "Severe"},
            {"risk_level": "high"},
            {"primary_emotion": "Boredom"},
            {"risk_confidence": 1.01},
            {"emotion_confidence": -0.01},
            {"explainability": [{"word": "x", "weight": 1.5, "type": "risk_driver"}]},
            {"explainability": [{"word": "x", "weight": 0.5, "type": "sarcasm"}]},
            {"explainability": [{"word": "", "weight": 0.5, "type": "risk_driver"}]},
            {"unexpected": "field"},
        ],
    )
    def test_anything_outside_the_contract_is_rejected(self, change: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            AnalysisResult.model_validate({**json.loads(BRIEF_EXAMPLE), **change})

    def test_a_result_cannot_be_mutated_once_made(self) -> None:
        result = AnalysisResult.model_validate(json.loads(BRIEF_EXAMPLE))
        with pytest.raises(ValidationError):
            result.risk_level = "Low"  # type: ignore[misc]


# ----------------------------------------------- 2. the mock against the contract --
class TestTheMockHonoursTheContract:
    @pytest.mark.parametrize("text", CORPUS)
    def test_its_output_validates_against_analysis_result(self, text: str) -> None:
        output = mock_pipeline().run(text)

        revalidated = AnalysisResult.model_validate(output.result.model_dump(mode="json"))

        assert revalidated == output.result
        assert list(output.result.model_dump()) == EXPECTED_KEYS

    @pytest.mark.parametrize("text", CORPUS)
    def test_its_emotion_is_one_of_the_frozen_eight(self, text: str) -> None:
        output = mock_pipeline().run(text)

        assert output.result.primary_emotion in EMOTIONS
        assert set(output.diagnostics["emotion_scores"]) <= set(EMOTIONS)

    def test_the_emotions_it_can_produce_are_a_subset_of_the_frozen_eight(self) -> None:
        """The assertion ADR-015 depends on, made over the whole corpus at once."""
        produced = {mock_pipeline().run(text).result.primary_emotion for text in CORPUS}

        assert produced <= set(EMOTIONS)

    def test_every_one_of_the_eight_and_every_risk_level_is_reachable(self) -> None:
        """A mock that never says "Joy" would leave a palette entry, a chart slice
        and a filter option that no screen in Semester 1 ever exercised."""
        results = [mock_pipeline().run(text).result for text in CORPUS]

        assert {r.primary_emotion for r in results} == set(EMOTIONS)
        assert {r.risk_level for r in results} == set(RISK_LEVELS)
        assert {t.type for r in results for t in r.explainability} == set(TOKEN_TYPES)

    def test_the_lexicons_only_name_the_frozen_eight(self) -> None:
        from app.ai.mock.lexicon import EMOTION_TERMS  # noqa: PLC0415 - scoped to this assertion

        assert {emotion for emotion, _ in EMOTION_TERMS.values()} <= set(get_args(Emotion))

    def test_the_mock_components_satisfy_the_protocols(self) -> None:
        runtime = MockRuntime(latency_ms=0, failure_rate=0.0)
        assert isinstance(MockDistressClassifier(runtime), DistressClassifier)
        assert isinstance(MockEmotionClassifier(), EmotionClassifier)
        assert isinstance(MockExplainabilityService(), ExplainabilityService)

    def test_every_component_declares_the_version_its_predictions_bind_to(self) -> None:
        identity = mock_pipeline().identity
        for part in (identity.distress, identity.emotion, identity.explainability):
            assert part.provider == "mock"
            assert part.name.startswith("salience-mock-")
            assert "+lexicon." in part.version


class TestTheSecondEmotion:
    """ADR-079: a second emotion travels beside the contract, never inside it."""

    def test_it_is_not_part_of_the_wire_contract(self) -> None:
        assert "secondary_emotion" not in AnalysisResult.model_fields

    def test_it_cannot_repeat_the_primary(self) -> None:
        with pytest.raises(ValidationError, match="repeats"):
            EmotionPrediction(
                primary_emotion="Sadness", emotion_confidence=0.9, secondary_emotion="Sadness"
            )

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ({"secondary_emotion": "Despair"}, "Despair"),
            ({"secondary_emotion": None}, None),
            ({"secondary_emotion": "Boredom"}, None),
            ({}, None),
            (None, None),
        ],
    )
    def test_the_api_reads_only_a_known_label_back(
        self, raw: dict[str, Any] | None, expected: Emotion | None
    ) -> None:
        assert secondary_emotion_from(raw) == expected
