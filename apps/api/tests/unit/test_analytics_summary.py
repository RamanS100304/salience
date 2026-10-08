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
    unreviewed=1,
    emotion_counts={"Despair": 2, "Anxiety": 1, "Hope": 1},
    dominant_emotion="Despair",
    scores=[1, 3, 3, 2],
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
            "4 of the person's 5 messages have been analysed; 1 is still waiting. "
            "The model rated 1 message high risk, 1 medium and 1 low. "
            "1 more message was rated high, but the model was unsure, so it is not counted; "
            "read it carefully. "
            "Risk escalated to high once during the conversation. "
            "Over the conversation, risk rose. "
            "The most common emotion was Despair (2 of 4 messages), followed by Anxiety. "
            "1 high-risk message has no reviewer note yet."
        )

    def test_no_turns_from_the_person(self) -> None:
        assert compose_session_summary(inputs(subject_turns=0, analysed=0)) == (
            "This conversation has no messages from the person, so there is nothing to analyse."
        )

    def test_nothing_analysed_yet(self) -> None:
        assert compose_session_summary(inputs(subject_turns=1, analysed=0)) == (
            "The person's one message has not been analysed yet."
        )
        assert compose_session_summary(inputs(subject_turns=3, analysed=0)) == (
            "None of the person's 3 messages has been analysed yet."
        )

    def test_everything_analysed(self) -> None:
        assert compose_session_summary(inputs(subject_turns=4)).startswith(
            "All 4 of the person's messages were analysed. "
        )
        one = inputs(
            subject_turns=1,
            analysed=1,
            risk_counts={"High": 0, "Medium": 0, "Low": 1},
            high_risk=0,
            unreviewed=0,
            emotion_counts={"Hope": 1},
            dominant_emotion="Hope",
            scores=[1],
            steps_up_to_high=0,
        )
        assert compose_session_summary(one) == (
            "The person's one message was analysed. "
            "The model rated no message high risk; 1 low. "
            "The most common emotion was Hope (1 of 1 message)."
        )

    def test_a_high_rating_below_the_threshold_is_explained_not_counted(self) -> None:
        text = compose_session_summary(
            inputs(risk_counts={"High": 3, "Medium": 0, "Low": 1}, high_risk=1)
        )
        assert "rated 1 message high risk" in text
        assert "rated 1 message high risk and 1 low." in text
        assert (
            "2 more messages were rated high, but the model was unsure, so they are not "
            "counted; read them carefully."
        ) in text

    def test_every_high_rating_counted_says_nothing_about_certainty(self) -> None:
        text = compose_session_summary(inputs(high_risk=2, unreviewed=0))
        assert "unsure" not in text

    def test_a_level_with_no_messages_is_left_out_except_high(self) -> None:
        only_high = compose_session_summary(
            inputs(risk_counts={"High": 3, "Medium": 0, "Low": 0}, high_risk=3, unreviewed=3)
        )
        assert "The model rated 3 messages high risk. " in only_high
        assert "none" not in only_high
        no_high = compose_session_summary(
            inputs(
                risk_counts={"High": 0, "Medium": 2, "Low": 0},
                high_risk=0,
                unreviewed=0,
                steps_up_to_high=0,
            )
        )
        assert "The model rated no message high risk; 2 medium. " in no_high

    def test_no_high_risk_says_nothing_about_review(self) -> None:
        text = compose_session_summary(
            inputs(
                risk_counts={"High": 0, "Medium": 2, "Low": 2},
                high_risk=0,
                unreviewed=0,
                steps_up_to_high=0,
            )
        )
        assert "reviewer" not in text
        assert "escalated" not in text

    @pytest.mark.parametrize(
        ("high_risk", "unreviewed", "sentence"),
        [
            (1, 1, "1 high-risk message has no reviewer note yet."),
            (3, 2, "2 high-risk messages have no reviewer note yet."),
            (1, 0, "The high-risk message has a reviewer note."),
            (3, 0, "Every high-risk message has a reviewer note."),
        ],
    )
    def test_the_review_sentence(self, high_risk: int, unreviewed: int, sentence: str) -> None:
        text = compose_session_summary(
            inputs(
                risk_counts={"High": high_risk, "Medium": 0, "Low": 1},
                high_risk=high_risk,
                unreviewed=unreviewed,
            )
        )
        assert text.endswith(sentence)

    @pytest.mark.parametrize(("count", "word"), [(1, "once"), (2, "twice"), (3, "3 times")])
    def test_how_often_risk_escalated(self, count: int, word: str) -> None:
        assert f"escalated to high {word} during" in compose_session_summary(
            inputs(steps_up_to_high=count)
        )

    @pytest.mark.parametrize(
        ("scores", "sentence"),
        [
            ([1, 1, 3, 3], "risk rose."),
            ([3, 3, 1, 1], "risk fell."),
            ([2, 2, 2, 2], "risk stayed about the same."),
        ],
    )
    def test_the_trajectory(self, scores: list[int], sentence: str) -> None:
        assert f"Over the conversation, {sentence}" in compose_session_summary(
            inputs(scores=scores)
        )

    def test_too_few_messages_for_a_trajectory(self) -> None:
        assert "Over the conversation" not in compose_session_summary(inputs(scores=[3, 1, 1]))

    def test_a_single_emotion_has_no_runner_up(self) -> None:
        text = compose_session_summary(inputs(emotion_counts={"Despair": 4}))
        assert "The most common emotion was Despair (4 of 4 messages)." in text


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
                high_risk=(high := rng.randint(0, counts["High"])),
                unreviewed=rng.randint(0, high),
                emotion_counts=emotions,
                dominant_emotion=rank_emotions(emotions),
                scores=[rng.randint(1, 3) for _ in range(analysed)],
                steps_up_to_high=rng.randint(0, 3),
            )
        ).lower()
        assert "diagnos" not in text
        # Plain words for a clinician (M6 review): no percentages, scales or
        # statistics; a reader who needs those has the figures beside it.
        for jargon in ("%", "scale", "confidence", "mean", "subject", "turn"):
            assert jargon not in text, jargon
        for phrase in ("the person is", "the subject is", "suffers", "has depression", "disorder"):
            assert phrase not in text
