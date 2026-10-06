"""The pipeline as the contract's enforcer.

Every test here is a provider bug the pipeline must catch *before* it reaches a
prediction row — the kind a fine-tuned model will produce on its first bad day.
A provider that returns a confidence of 1.5, an emotion outside the eight, or
an explanation naming words the message does not contain must fail its
analysis loudly, in the stage that produced it.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.ai.contracts import DistressPrediction, EmotionPrediction, ExplanationToken
from app.ai.labels import Emotion, RiskLevel
from app.ai.pipeline import AnalysisPipeline, InferenceError, ProviderBundle


class Distress:
    name = "d"
    version = "1"

    def __init__(self, value: Any = None, error: Exception | None = None) -> None:
        self.value = value or DistressPrediction(risk_level="High", risk_confidence=0.912345678)
        self.error = error

    def predict(self, text: str) -> DistressPrediction:
        if self.error:
            raise self.error
        return self.value  # type: ignore[no-any-return]


class Emotional:
    name = "e"
    version = "1"

    def __init__(self, value: Any = None) -> None:
        self.value = value or EmotionPrediction(primary_emotion="Despair", emotion_confidence=0.5)

    def predict(self, text: str) -> EmotionPrediction:
        return self.value  # type: ignore[no-any-return]


class Explainer:
    name = "x"
    version = "1"

    def __init__(self, tokens: Any = None) -> None:
        self.tokens = tokens if tokens is not None else []
        self.seen: tuple[RiskLevel, Emotion] | None = None

    def generate(
        self, text: str, *, risk_level: RiskLevel, emotion: Emotion
    ) -> list[ExplanationToken]:
        self.seen = (risk_level, emotion)
        return self.tokens  # type: ignore[no-any-return]


def pipeline(distress: Any = None, emotion: Any = None, explainer: Any = None) -> AnalysisPipeline:
    return AnalysisPipeline(
        "test",
        ProviderBundle(
            distress=distress or Distress(),
            emotion=emotion or Emotional(),
            explainability=explainer or Explainer(),
        ),
    )


def token(word: str, weight: float = 0.5, kind: str = "risk_driver") -> ExplanationToken:
    return ExplanationToken(word=word, weight=weight, type=kind)  # type: ignore[arg-type]


class TestAHealthyRun:
    def test_numbers_are_quantised_to_the_columns_scale(self) -> None:
        output = pipeline(explainer=Explainer([token("trapped", 0.123456)])).run("I feel trapped")
        assert output.result.risk_confidence == 0.9123
        assert output.result.explainability[0].weight == 0.1235

    def test_the_explainer_is_asked_about_the_labels_actually_predicted(self) -> None:
        explainer = Explainer()
        pipeline(explainer=explainer).run("anything")
        assert explainer.seen == ("High", "Despair")

    def test_diagnostics_carry_timings_and_score_distributions(self) -> None:
        scored = Distress(
            DistressPrediction(
                risk_level="Low",
                risk_confidence=0.6,
                scores={"Low": 0.6, "Medium": 0.3, "High": 0.1},
            )
        )
        output = pipeline(distress=scored).run("anything")
        assert set(output.diagnostics["stage_ms"]) == {"distress", "emotion", "explainability"}
        assert output.diagnostics["risk_scores"] == {"Low": 0.6, "Medium": 0.3, "High": 0.1}
        assert output.diagnostics["emotion_scores"] is None

    def test_repeated_words_are_placed_occurrence_by_occurrence(self) -> None:
        output = pipeline(
            explainer=Explainer([token("tired"), token("hope", -0.2, "protective"), token("tired")])
        ).run("tired, with some hope, but so tired")
        assert [t.word for t in output.result.explainability] == ["tired", "hope", "tired"]

    def test_merged_subword_tokens_with_punctuation_inside_are_accepted(self) -> None:
        """What Captum's subword merging produces (§7.6)."""
        output = pipeline(explainer=Explainer([token("self-harm"), token("can't")])).run(
            "thoughts of self-harm and I can't stop"
        )
        assert len(output.result.explainability) == 2


class TestEveryProviderFailureBecomesOneError:
    def test_an_exception_names_the_stage_and_the_type(self) -> None:
        broken = Distress(error=RuntimeError("CUDA out of memory"))
        with pytest.raises(InferenceError) as caught:
            pipeline(distress=broken).run("anything")
        assert caught.value.stage == "distress"
        assert caught.value.reason == "RuntimeError: CUDA out of memory"

    def test_a_wrong_return_type_is_a_failure_of_that_stage(self) -> None:
        with pytest.raises(InferenceError) as caught:
            pipeline(emotion=Emotional({"primary_emotion": "Despair"})).run("anything")
        assert caught.value.stage == "emotion"
        assert "contract requires EmotionPrediction" in caught.value.reason

    def test_an_unvalidated_instance_is_revalidated(self) -> None:
        """``model_construct`` skips every validator; the pipeline does not."""
        forged = DistressPrediction.model_construct(risk_level="High", risk_confidence=1.5)
        with pytest.raises(InferenceError) as caught:
            pipeline(distress=Distress(forged)).run("anything")
        assert caught.value.stage == "distress"

    def test_an_emotion_outside_the_frozen_eight_never_gets_through(self) -> None:
        forged = EmotionPrediction.model_construct(
            primary_emotion="Boredom",  # type: ignore[arg-type]
            emotion_confidence=0.5,
        )
        with pytest.raises(InferenceError) as caught:
            pipeline(emotion=Emotional(forged)).run("anything")
        assert caught.value.stage == "emotion"

    def test_an_overlong_reason_is_truncated(self) -> None:
        with pytest.raises(InferenceError) as caught:
            pipeline(distress=Distress(error=ValueError("x" * 5000))).run("anything")
        assert len(caught.value.reason) == 500


class TestTheExplanationRules:
    @pytest.mark.parametrize(
        ("tokens", "fragment"),
        [
            ([token("absent")], "does not occur"),
            ([token("feel"), token("I")], "reading order"),
            ([token("trap")], "does not occur"),
            ([token("trapped", 0.4, "protective")], "positive weight"),
            ([token("trapped", -0.4, "risk_driver")], "negative weight"),
            ([token("trapped", -0.4, "emotion_driver")], "negative weight"),
            (["trapped"], "not an ExplanationToken"),
            ([token("I")] * 513, "exceeds the limit"),
        ],
    )
    def test_a_bad_explanation_fails_the_explainability_stage(
        self, tokens: list[Any], fragment: str
    ) -> None:
        with pytest.raises(InferenceError) as caught:
            pipeline(explainer=Explainer(tokens)).run("I feel trapped")
        assert caught.value.stage == "explainability"
        assert fragment in caught.value.reason

    def test_a_word_embedded_in_a_longer_word_is_not_a_match(self) -> None:
        """'trap' must not be highlighted inside 'trapped'."""
        with pytest.raises(InferenceError):
            pipeline(explainer=Explainer([token("trap")])).run("trapped")

    def test_matching_ignores_case(self) -> None:
        output = pipeline(explainer=Explainer([token("trapped")])).run("TRAPPED")
        assert output.result.explainability[0].word == "trapped"


class TestIdentity:
    def test_a_component_without_a_version_cannot_be_piped(self) -> None:
        class Anonymous:
            name = "anonymous"

            def predict(self, text: str) -> DistressPrediction:
                raise AssertionError

        with pytest.raises(TypeError, match="ADR-009"):
            pipeline(distress=Anonymous())

    def test_the_identity_names_every_component_under_its_provider(self) -> None:
        identity = pipeline().identity
        assert identity.provider == "test"
        assert (identity.distress.name, identity.emotion.name, identity.explainability.name) == (
            "d",
            "e",
            "x",
        )
