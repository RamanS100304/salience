"""The conversation summary: a fixed template over the figures (§9, ADR-056)."""

from __future__ import annotations

import random
from dataclasses import replace
from typing import Any

import pytest

from app.ai.labels import EMOTIONS, RISK_LEVELS, Emotion, RiskLevel
from app.services.analytics_summary import SummaryInputs, compose_session_summary, rank_emotions

BASE = SummaryInputs(
    subject_turns=5,
    analysed=4,
    risk_counts={"High": 2, "Medium": 1, "Low": 1},
    high_risk=1,
    threshold=0.7,
    emotion_counts={"Despair": 2, "Anxiety": 1, "Hope": 1},
    dominant_emotion="Despair",
    confidence_mean=0.81,
    confidence_sd=0.12,
    scores=[1, 3, 3, 2],
    highest=(3, "High", 0.8),
    steps_up_to_high=1,
)


def inputs(**changes: Any) -> SummaryInputs:
    return replace(BASE, **changes)


class TestRankEmotions:
    def test_the_most_frequent_wins(self) -> None:
        assert rank_emotions({"Hope": 3, "Despair": 1}) == "Hope"

    def test_a_tie_goes_to_the_label_adr_015_lists_first(self) -> None:
        assert rank_emotions({"Hope": 2, "Despair": 2, "Joy": 2}) == "Despair"

    def test_nothing_counted_is_no_emotion(self) -> None:
        assert rank_emotions({}) is None
        assert rank_emotions({"Joy": 0}) is None


class TestTheWording:
    def test_the_full_paragraph(self) -> None:
        assert compose_session_summary(BASE) == (
            "4 of 5 subject turns analysed, 1 still awaiting analysis. "
            "The model's risk ratings were mixed: 2 High, 1 Medium, 1 Low. "
            "1 of the 2 High ratings meets your 70% confidence threshold. "
            "The highest-rated turn is turn 3 (High, 80% confidence). "
            "Risk stepped up to High from a lower rating once between consecutive turns. "
            "Across the conversation, mean risk rose (2.00 in the first half, 2.50 in the "
            "second, on a scale of 1 to 3). "
            "The most frequent emotion was Despair (2 of 4), followed by Anxiety. "
            "The risk model's mean confidence was 81% (± 12%)."
        )

    def test_no_subject_turns(self) -> None:
        assert compose_session_summary(inputs(subject_turns=0, analysed=0)) == (
            "This conversation has no turns from the subject, so there is nothing to analyse."
        )

    def test_nothing_analysed_yet(self) -> None:
        assert compose_session_summary(inputs(subject_turns=1, analysed=0)) == (
            "None of the 1 subject turn has been analysed yet."
        )

    def test_everything_analysed_has_no_awaiting_clause(self) -> None:
        text = compose_session_summary(inputs(subject_turns=4))
        assert text.startswith("4 of 4 subject turns analysed. ")

    def test_mostly_means_more_than_half(self) -> None:
        text = compose_session_summary(
            inputs(risk_counts={"High": 0, "Medium": 0, "Low": 4}, highest=(1, "Low", 0.9))
        )
        assert "were mostly Low: 0 High, 0 Medium, 4 Low." in text

    def test_no_high_rating_says_nothing_about_the_threshold(self) -> None:
        text = compose_session_summary(
            inputs(risk_counts={"High": 0, "Medium": 2, "Low": 2}, high_risk=0, steps_up_to_high=0)
        )
        assert "threshold" not in text
        assert "stepped up" not in text

    def test_a_low_maximum_is_not_named_as_the_highest(self) -> None:
        text = compose_session_summary(inputs(highest=(2, "Low", 0.9)))
        assert "highest-rated" not in text

    @pytest.mark.parametrize(("count", "word"), [(1, "once"), (2, "twice"), (3, "3 times")])
    def test_how_often_risk_stepped_up(self, count: int, word: str) -> None:
        assert f"rating {word} between" in compose_session_summary(inputs(steps_up_to_high=count))

    @pytest.mark.parametrize(
        ("scores", "word"),
        [([1, 1, 3, 3], "rose"), ([3, 3, 1, 1], "fell"), ([2, 2, 2, 2], "held steady")],
    )
    def test_the_trajectory(self, scores: list[int], word: str) -> None:
        assert f"mean risk {word}" in compose_session_summary(inputs(scores=scores))

    def test_too_few_turns_for_a_trajectory(self) -> None:
        assert "Across the conversation" not in compose_session_summary(inputs(scores=[3, 1, 1]))

    def test_one_value_has_no_spread(self) -> None:
        text = compose_session_summary(inputs(confidence_sd=None))
        assert text.endswith("The risk model's mean confidence was 81%.")

    def test_a_single_emotion_has_no_runner_up(self) -> None:
        text = compose_session_summary(inputs(emotion_counts={"Despair": 4}))
        assert "The most frequent emotion was Despair (4 of 4)." in text


def test_it_never_reads_like_a_diagnosis() -> None:
    """§11: the word appears nowhere, and nothing says what a person has or is."""
    rng = random.Random(6)  # noqa: S311 - a seeded sample of inputs, not security
    for _ in range(300):
        counts: dict[RiskLevel, int] = {level: rng.randint(0, 5) for level in RISK_LEVELS}
        analysed = sum(counts.values())
        emotions: dict[Emotion, int] = {e: rng.randint(0, 3) for e in EMOTIONS}
        text = compose_session_summary(
            inputs(
                subject_turns=analysed + rng.randint(0, 3),
                analysed=analysed,
                risk_counts=counts,
                high_risk=rng.randint(0, counts["High"]),
                emotion_counts=emotions,
                dominant_emotion=rank_emotions(emotions),
                scores=[rng.randint(1, 3) for _ in range(analysed)],
                steps_up_to_high=rng.randint(0, 3),
            )
        ).lower()
        assert "diagnos" not in text
        for phrase in ("the person is", "the subject is", "suffers", "has depression", "disorder"):
            assert phrase not in text
