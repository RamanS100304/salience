"""Contract tests for the frozen vocabularies (ADR-015).

These are the guard rails on the AI swap seam. If M12's MentalBERT emotion head
is trained against a different label set, one of these fails immediately rather
than producing empty chart slices and unexplained nulls three modules later.
"""

from __future__ import annotations

import pytest

from app.ai.labels import (
    EMOTIONS,
    NEGATIVE_EMOTIONS,
    NEUTRAL_EMOTIONS,
    POSITIVE_EMOTIONS,
    RISK_LEVELS,
    RISK_SCORE,
    SCORE_TO_RISK,
    TOKEN_TYPES,
    emotion_valence,
    is_valid_emotion,
    risk_score,
)

EXPECTED_EMOTIONS = (
    "Despair",
    "Anxiety",
    "Anger",
    "Sadness",
    "Fear",
    "Hope",
    "Neutral",
    "Joy",
)


def test_emotion_vocabulary_is_exactly_the_approved_eight() -> None:
    assert EMOTIONS == EXPECTED_EMOTIONS


def test_emotion_vocabulary_has_no_duplicates() -> None:
    assert len(set(EMOTIONS)) == len(EMOTIONS)


def test_risk_levels_are_exactly_three() -> None:
    assert RISK_LEVELS == ("High", "Medium", "Low")


def test_token_types_match_the_explainability_contract() -> None:
    assert TOKEN_TYPES == ("risk_driver", "protective", "emotion_driver")


def test_valence_groups_partition_the_vocabulary() -> None:
    """Every emotion belongs to exactly one valence group."""
    union = NEGATIVE_EMOTIONS | POSITIVE_EMOTIONS | NEUTRAL_EMOTIONS
    assert union == set(EMOTIONS)
    assert not NEGATIVE_EMOTIONS & POSITIVE_EMOTIONS
    assert not NEGATIVE_EMOTIONS & NEUTRAL_EMOTIONS
    assert not POSITIVE_EMOTIONS & NEUTRAL_EMOTIONS


@pytest.mark.parametrize("emotion", EMOTIONS)
def test_every_emotion_resolves_to_a_valence(emotion: str) -> None:
    assert emotion_valence(emotion) in {"negative", "neutral", "positive"}  # type: ignore[arg-type]


def test_risk_score_is_a_total_and_invertible_ordering() -> None:
    assert set(RISK_SCORE) == set(RISK_LEVELS)
    assert sorted(RISK_SCORE.values()) == [1, 2, 3]
    for level, score in RISK_SCORE.items():
        assert SCORE_TO_RISK[score] == level
        assert risk_score(level) == score


def test_is_valid_emotion_rejects_unknown_labels() -> None:
    assert is_valid_emotion("Despair")
    assert not is_valid_emotion("despair")
    assert not is_valid_emotion("Frustration")
