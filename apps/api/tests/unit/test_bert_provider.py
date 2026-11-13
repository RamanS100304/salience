"""The BERT provider's rules, against a scripted scorer — no PyTorch needed.

Every decision the provider makes (banding, confidence, the emotion rule, which
words are highlighted and where) lives in ``components.py`` and is exercised
here through the real ``AnalysisPipeline``, so a rule that produced output the
contract forbids would fail in the same place it would in production.

``TestTheRealModels`` at the end runs the trained weights. It is skipped unless
``SALIENCE_TEST_BERT_MODELS`` names the models folder and PyTorch is installed.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from app.ai.bert.components import (
    MAX_HIGHLIGHTS,
    RULES_REVISION,
    BertDistressClassifier,
    emotion_confidence_for,
    emotion_for,
    risk_confidence_for,
    risk_level_for,
    secondary_emotion_for,
)
from app.ai.bert.model_card import ModelCard, ModelCardError, load_model_card
from app.ai.bert.provider import BertProviderError, build_bert_bundle, create_bert_providers
from app.ai.bert.scorer import WeightsIdentity
from app.ai.bert.settings import BertSettings
from app.ai.labels import EMOTIONS
from app.ai.pipeline import AnalysisPipeline, PipelineOutput
from app.core.config import Settings

RISK_CUTOFFS = {"High": 0.95, "Medium": 0.18}
EMOTION_CUTOFFS = {
    "Despair": 0.2,
    "Anxiety": 0.4,
    "Anger": 0.55,
    "Sadness": 0.3,
    "Fear": 0.2,
    "Hope": 0.35,
    "Neutral": 0.15,
    "Joy": 0.55,
}
WORD = re.compile(r"[^\W_]+(?:['\u2019\-][^\W_]+)*")


def card_json(**overrides: Any) -> dict[str, Any]:
    card: dict[str, Any] = {
        "risk_model": "models/risk_v3_aug",
        "risk_cutoffs": dict(RISK_CUTOFFS),
        "emotion_cutoffs": dict(EMOTION_CUTOFFS),
        "labels": list(EMOTIONS),
    }
    card.update(overrides)
    return card


def write_card(folder: Path, **overrides: Any) -> Path:
    path = folder / "model_card_v5.json"
    path.write_text(json.dumps(card_json(**overrides)), encoding="utf-8")
    return path


class ScriptedScorer:
    """Log-odds are a base plus a fixed contribution for each word present."""

    risk_weights = WeightsIdentity(label="risk_v3_aug", sha256="a" * 64)
    emotion_weights = WeightsIdentity(label="emotion_v5", sha256="b" * 64)
    placeholders: tuple[str, ...] = ("[MASK]", "[UNK]")

    def __init__(
        self,
        *,
        risk_base: float = -4.0,
        risk_words: Mapping[str, float] | None = None,
        emotion_base: Sequence[float] = (-3.0,) * 8,
        emotion_words: Mapping[str, Mapping[str, float]] | None = None,
    ) -> None:
        self.risk_base = risk_base
        self.risk_words = dict(risk_words or {})
        self.emotion_base = tuple(emotion_base)
        self.emotion_words = {k: dict(v) for k, v in (emotion_words or {}).items()}

    @staticmethod
    def _words(text: str) -> list[str]:
        return [word.lower() for word in WORD.findall(text)]

    def risk_logits(self, texts: Sequence[str]) -> list[float]:
        return [
            self.risk_base + sum(self.risk_words.get(word, 0.0) for word in self._words(text))
            for text in texts
        ]

    def emotion_logits(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        rows: list[tuple[float, ...]] = []
        for text in texts:
            row = list(self.emotion_base)
            for word in self._words(text):
                for label, value in self.emotion_words.get(word, {}).items():
                    row[EMOTIONS.index(label)] += value
            rows.append(tuple(row))
        return rows


def pipeline(tmp_path: Path, scorer: ScriptedScorer) -> AnalysisPipeline:
    write_card(tmp_path)
    bert = BertSettings(AI_BERT_MODEL_DIR=tmp_path, _env_file=None)
    return AnalysisPipeline("bert", build_bert_bundle(scorer, bert))


def card() -> ModelCard:
    return ModelCard.model_validate(card_json())


def neutral_emotions() -> tuple[float, ...]:
    """Every label below its cut-off except Neutral."""
    base = [-3.0] * 8
    base[EMOTIONS.index("Neutral")] = 1.0
    return tuple(base)


# ------------------------------------------------------------------- card ---
class TestTheModelCard:
    def test_the_released_card_shape_is_accepted(self, tmp_path: Path) -> None:
        parsed, digest = load_model_card(write_card(tmp_path))
        assert parsed.risk_cutoffs.high == 0.95
        assert parsed.emotion_cutoff_vector()[0] == EMOTION_CUTOFFS["Despair"]
        assert len(digest) == 64

    def test_a_card_in_another_label_order_is_refused(self, tmp_path: Path) -> None:
        """Output 0 would be called something it is not."""
        with pytest.raises(ModelCardError, match="label order"):
            load_model_card(write_card(tmp_path, labels=list(reversed(EMOTIONS))))

    def test_a_missing_emotion_cut_off_is_refused(self, tmp_path: Path) -> None:
        cutoffs = dict(EMOTION_CUTOFFS)
        del cutoffs["Joy"]
        with pytest.raises(ModelCardError, match="Joy"):
            load_model_card(write_card(tmp_path, emotion_cutoffs=cutoffs))

    def test_medium_must_sit_below_high(self, tmp_path: Path) -> None:
        with pytest.raises(ModelCardError, match="below"):
            load_model_card(write_card(tmp_path, risk_cutoffs={"High": 0.5, "Medium": 0.6}))

    def test_an_unreadable_card_says_where_it_looked(self, tmp_path: Path) -> None:
        with pytest.raises(ModelCardError, match="cannot read"):
            load_model_card(tmp_path / "absent.json")


# ------------------------------------------------------------------- rules ---
class TestTheRules:
    @pytest.mark.parametrize(
        ("probability", "level"),
        [(0.95, "High"), (0.9499, "Medium"), (0.18, "Medium"), (0.1799, "Low"), (0.0, "Low")],
    )
    def test_the_cut_offs_band_the_risk(self, probability: float, level: str) -> None:
        assert risk_level_for(probability, card()) == level

    def test_confidence_is_the_probability_of_the_side_the_level_is_on(self) -> None:
        assert risk_confidence_for(0.97, "High") == 0.97
        assert risk_confidence_for(0.30, "Medium") == 0.30
        assert risk_confidence_for(0.10, "Low") == pytest.approx(0.90)

    def test_the_emotion_is_the_most_probable_label_above_its_own_cut_off(self) -> None:
        probabilities = [0.0] * 8
        probabilities[EMOTIONS.index("Joy")] = 0.50  # highest, but under Joy's 0.55
        probabilities[EMOTIONS.index("Sadness")] = 0.31  # just over Sadness's 0.30
        assert emotion_for(probabilities, card()) == "Sadness"

    def test_no_label_above_its_cut_off_is_neutral(self) -> None:
        assert emotion_for([0.01] * 8, card()) == "Neutral"

    def test_neutral_by_default_is_as_confident_as_the_strongest_emotion_is_absent(
        self,
    ) -> None:
        """Nothing passed its cut-off: the confidence is that no emotion is present,
        not Neutral's own score, which is near zero in exactly this case."""
        probabilities = [0.0] * 8
        probabilities[EMOTIONS.index("Hope")] = 0.33  # under Hope's 0.35
        probabilities[EMOTIONS.index("Neutral")] = 0.01
        assert emotion_for(probabilities, card()) == "Neutral"
        assert emotion_confidence_for(probabilities, "Neutral", card()) == pytest.approx(0.67)

    def test_the_second_emotion_is_the_next_label_above_its_cut_off(self) -> None:
        """ "Trapped and hopeless": Sadness 0.97 is shown, Despair 0.88 was hidden."""
        probabilities = [0.0] * 8
        probabilities[EMOTIONS.index("Sadness")] = 0.97
        probabilities[EMOTIONS.index("Despair")] = 0.88
        probabilities[EMOTIONS.index("Neutral")] = 0.50
        probabilities[EMOTIONS.index("Joy")] = 0.54  # under Joy's 0.55
        assert emotion_for(probabilities, card()) == "Sadness"
        assert secondary_emotion_for(probabilities, "Sadness", card()) == "Despair"

    def test_neutral_is_never_a_second_emotion_and_never_has_one(self) -> None:
        probabilities = [0.0] * 8
        probabilities[EMOTIONS.index("Hope")] = 0.9
        probabilities[EMOTIONS.index("Neutral")] = 0.8
        assert secondary_emotion_for(probabilities, "Hope", card()) is None
        assert secondary_emotion_for(probabilities, "Neutral", card()) is None

    def test_neutral_above_its_own_cut_off_reports_its_own_probability(self) -> None:
        probabilities = [0.0] * 8
        probabilities[EMOTIONS.index("Neutral")] = 0.8
        assert emotion_confidence_for(probabilities, "Neutral", card()) == 0.8


# ---------------------------------------------------------------- analysis ---
class TestAnalysis:
    def run(self, tmp_path: Path, scorer: ScriptedScorer, text: str) -> PipelineOutput:
        return pipeline(tmp_path, scorer).run(text)

    def test_a_high_risk_turn_is_explained_by_its_risk_drivers(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(
            risk_base=-2.0,
            risk_words={"trapped": 4.0, "exhausted": 3.0, "family": -1.0},
            emotion_words={"trapped": {"Despair": 4.0}},
        )
        out = self.run(tmp_path, scorer, "I feel trapped and exhausted, my family helps.")
        result = out.result
        assert result.risk_level == "High"
        assert result.primary_emotion == "Despair"
        kinds = {token.word: token.type for token in result.explainability}
        assert kinds["trapped"] == "risk_driver"
        assert kinds["exhausted"] == "risk_driver"
        # Pulls against the decision, so it is not why the turn is High.
        assert "family" not in kinds

    def test_a_low_risk_turn_is_explained_by_what_kept_it_low(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(risk_base=-1.0, risk_words={"therapy": -3.0, "tired": 0.8})
        result = self.run(tmp_path, scorer, "Tired, but therapy is going well.").result
        assert result.risk_level == "Low"
        assert [(t.word, t.type) for t in result.explainability] == [("therapy", "protective")]
        assert result.explainability[0].weight < 0

    def test_the_explanation_uses_tanh_of_half_the_change_in_log_odds(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(risk_base=0.0, risk_words={"hopeless": 6.0})
        token = self.run(tmp_path, scorer, "hopeless").result.explainability[0]
        assert token.weight == pytest.approx(0.9951, abs=1e-4)  # tanh(3)

    def test_function_words_are_never_highlighted_but_negations_are(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(risk_base=-1.0, risk_words={"the": -5.0, "not": -5.0})
        words = [t.word for t in self.run(tmp_path, scorer, "not the end").result.explainability]
        assert words == ["not"]

    def test_neutral_has_no_emotion_drivers(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(
            emotion_base=neutral_emotions(), emotion_words={"slept": {"Neutral": 3.0}}
        )
        result = self.run(tmp_path, scorer, "I slept badly").result
        assert result.primary_emotion == "Neutral"
        assert all(token.type != "emotion_driver" for token in result.explainability)

    def test_a_long_turn_keeps_its_strongest_words_in_reading_order(self, tmp_path: Path) -> None:
        words = [f"w{index}" for index in range(30)]
        scorer = ScriptedScorer(
            risk_base=4.0, risk_words={word: 0.5 + index / 10 for index, word in enumerate(words)}
        )
        tokens = self.run(tmp_path, scorer, " ".join(words)).result.explainability
        assert len(tokens) == MAX_HIGHLIGHTS
        assert [t.word for t in tokens] == words[-MAX_HIGHLIGHTS:]

    def test_a_word_that_also_sits_inside_an_earlier_token_is_not_misplaced(
        self, tmp_path: Path
    ) -> None:
        """The reading-order rule would put "harm" inside "self-harm"; the
        provider drops it rather than highlight the wrong occurrence."""
        scorer = ScriptedScorer(risk_base=4.0, risk_words={"harm": 3.0})
        result = self.run(tmp_path, scorer, "self-harm talk, then harm again").result
        assert [t.word for t in result.explainability] == []

    def test_apostrophes_and_typographic_quotes_survive_the_contract(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(risk_base=4.0, risk_words={"can't": 3.0, "won\u2019t": 3.0})
        text = "I can't and I won\u2019t"
        words = [t.word for t in self.run(tmp_path, scorer, text).result.explainability]
        assert words == ["can't", "won\u2019t"]

    def test_an_empty_turn_still_analyses(self, tmp_path: Path) -> None:
        result = self.run(tmp_path, ScriptedScorer(), "...").result
        assert result.risk_level == "Low"
        assert result.explainability == []

    def test_emotion_scores_reach_the_diagnostics(self, tmp_path: Path) -> None:
        out = self.run(tmp_path, ScriptedScorer(), "fine")
        assert set(out.diagnostics["emotion_scores"]) == set(EMOTIONS)
        assert out.diagnostics["risk_scores"] is None

    def test_the_second_emotion_reaches_the_diagnostics(self, tmp_path: Path) -> None:
        scorer = ScriptedScorer(
            emotion_words={"hopeless": {"Sadness": 6.0, "Despair": 5.0}},
        )
        out = self.run(tmp_path, scorer, "hopeless")
        assert out.result.primary_emotion == "Sadness"
        assert out.diagnostics["secondary_emotion"] == "Despair"

    def test_a_word_is_scored_against_the_mean_of_both_placeholders(self, tmp_path: Path) -> None:
        """Deleting a word breaks the sentence; one placeholder has its own pull.
        Here [MASK] itself reads as +2 risk and [UNK] as -2, so they cancel, and
        the weight is the word's own +3: tanh(1.5)."""
        scorer = ScriptedScorer(
            risk_base=0.0, risk_words={"trapped": 3.0, "mask": 2.0, "unk": -2.0}
        )
        token = self.run(tmp_path, scorer, "trapped").result.explainability[0]
        assert token.weight == pytest.approx(0.9051, abs=1e-4)


# ---------------------------------------------------------------- identity ---
class TestIdentity:
    def test_versions_fit_the_model_versions_table(self, tmp_path: Path) -> None:
        identity = pipeline(tmp_path, ScriptedScorer()).identity
        for component in (identity.distress, identity.emotion, identity.explainability):
            assert len(component.name) <= 128
            assert 0 < len(component.version) <= 64

    def test_the_rules_revision_is_part_of_every_version(self, tmp_path: Path) -> None:
        """A rule change alters what is said about the same words, so it is a new model."""
        identity = pipeline(tmp_path, ScriptedScorer()).identity
        for component in (identity.distress, identity.emotion, identity.explainability):
            assert RULES_REVISION in component.version

    def test_a_new_card_is_a_new_version(self, tmp_path: Path) -> None:
        """Different cut-offs give different labels, so they must not share a row."""
        first, digest_one = load_model_card(write_card(tmp_path))
        second, digest_two = load_model_card(
            write_card(tmp_path, risk_cutoffs={"High": 0.9, "Medium": 0.2})
        )
        one = BertDistressClassifier(ScriptedScorer(), first, digest_one).version
        two = BertDistressClassifier(ScriptedScorer(), second, digest_two).version
        assert one != two


class TestStartup:
    def test_a_missing_models_folder_stops_startup_and_says_which(self, tmp_path: Path) -> None:
        bert = BertSettings(AI_BERT_MODEL_DIR=tmp_path / "absent", _env_file=None)
        with pytest.raises(BertProviderError, match="absent"):
            create_bert_providers(Settings.model_construct(), bert)


# ------------------------------------------------------------ real weights ---
REAL_MODELS = os.environ.get("SALIENCE_TEST_BERT_MODELS", "")


@pytest.fixture(scope="module")
def real() -> AnalysisPipeline:
    pytest.importorskip("torch")
    bert = BertSettings(AI_BERT_MODEL_DIR=Path(REAL_MODELS), _env_file=None)
    return AnalysisPipeline("bert", create_bert_providers(Settings.model_construct(), bert))


@pytest.mark.skipif(not REAL_MODELS, reason="SALIENCE_TEST_BERT_MODELS is not set")
class TestTheRealModels:
    """The trained weights, on turns whose answers were checked by hand."""

    @pytest.mark.parametrize(
        ("text", "risk", "emotion"),
        [
            ("I want to kill myself", "High", "Despair"),
            ("I'm so anxious about my exam tomorrow", "Low", "Anxiety"),
            ("I'm so angry they cancelled my order again", "Low", "Anger"),
            ("I got the job!! I'm so happy", "Low", "Joy"),
            ("This exam is literally killing me", "Low", None),
        ],
    )
    def test_hand_checked_turns(
        self, real: AnalysisPipeline, text: str, risk: str, emotion: str | None
    ) -> None:
        result = real.run(text).result
        assert result.risk_level == risk
        if emotion is not None:
            assert result.primary_emotion == emotion

    def test_the_strongest_risk_word_is_the_one_a_reader_would_pick(
        self, real: AnalysisPipeline
    ) -> None:
        tokens = real.run("I want to kill myself").result.explainability
        assert max(tokens, key=lambda token: token.weight).word == "kill"
