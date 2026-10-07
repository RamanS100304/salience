"""The conversation summary (architecture §9): a template, not a model.

Composed deterministically from figures the service has already computed, so
the same conversation always reads the same, and every sentence can be traced
to a number on the page beside it. §9 allows a real summariser later "behind the
same service method"; this function is what it would replace, and nothing that
renders the summary would change.

**What it may say.** It describes what the models output, in their own terms:
counts, levels, emotions, confidence. It never says what a person *has* or *is*.
"Diagnosis", and anything that reads like one, appears nowhere (§11, Ethics).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.labels import EMOTIONS, RISK_LEVELS, Emotion, RiskLevel

#: Fewer analysed turns than this and "rose" or "fell" would describe noise.
_TRAJECTORY_MIN_TURNS = 4
#: A change in mean ordinal risk smaller than this is "steady".
_TRAJECTORY_STEADY_BELOW = 0.25
#: "Mostly High" means more than half of the analysed turns.
_MOSTLY_ABOVE_SHARE = 0.5


@dataclass(frozen=True, slots=True)
class SummaryInputs:
    subject_turns: int
    analysed: int
    risk_counts: dict[RiskLevel, int]
    high_risk: int
    threshold: float
    emotion_counts: dict[Emotion, int]
    dominant_emotion: Emotion | None
    confidence_mean: float | None
    confidence_sd: float | None
    #: Analysed turns' scores in reading order.
    scores: Sequence[int]
    #: ``(sequence_no, level, confidence)`` of the highest-risk turn.
    highest: tuple[int, RiskLevel, float] | None
    #: Steps into High from a lower level, between consecutive analysed turns.
    steps_up_to_high: int


def rank_emotions(counts: dict[Emotion, int]) -> Emotion | None:
    """The most frequent emotion with a non-zero count; ties go to ADR-015's order.

    The one definition of "dominant", used by the API's figures and by the
    summary alike. The SQL breaks ties per conversation by the same order.
    """
    present = [emotion for emotion in EMOTIONS if counts.get(emotion, 0) > 0]
    if not present:
        return None
    return max(present, key=lambda emotion: (counts[emotion], -EMOTIONS.index(emotion)))


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def _percent(value: float) -> str:
    return f"{round(value * 100)}%"


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def compose_session_summary(inputs: SummaryInputs) -> str:
    """A short paragraph describing one conversation's analysis."""
    if inputs.subject_turns == 0:
        return "This conversation has no turns from the subject, so there is nothing to analyse."
    if inputs.analysed == 0:
        return f"None of the {_plural(inputs.subject_turns, 'subject turn')} has been analysed yet."

    sentences: list[str] = []
    awaiting = inputs.subject_turns - inputs.analysed
    coverage = f"{inputs.analysed} of {_plural(inputs.subject_turns, 'subject turn')} analysed"
    sentences.append(
        f"{coverage}, {awaiting} still awaiting analysis." if awaiting else f"{coverage}."
    )

    spread = ", ".join(f"{inputs.risk_counts.get(level, 0)} {level}" for level in RISK_LEVELS)
    leading = max(
        RISK_LEVELS, key=lambda level: (inputs.risk_counts.get(level, 0), level == "High")
    )
    share = inputs.risk_counts.get(leading, 0) / inputs.analysed
    shape = f"mostly {leading}" if share > _MOSTLY_ABOVE_SHARE else "mixed"
    sentences.append(f"The model's risk ratings were {shape}: {spread}.")

    high = inputs.risk_counts.get("High", 0)
    if high:
        sentences.append(
            f"{inputs.high_risk} of the {_plural(high, 'High rating')} "
            f"{'meets' if inputs.high_risk == 1 else 'meet'} your "
            f"{_percent(inputs.threshold)} confidence threshold."
        )
    if inputs.highest is not None and inputs.highest[1] != "Low":
        sequence_no, level, confidence = inputs.highest
        sentences.append(
            f"The highest-rated turn is turn {sequence_no} "
            f"({level}, {_percent(confidence)} confidence)."
        )
    if inputs.steps_up_to_high:
        sentences.append(
            f"Risk stepped up to High from a lower rating "
            f"{_times(inputs.steps_up_to_high)} between consecutive turns."
        )

    if len(inputs.scores) >= _TRAJECTORY_MIN_TURNS:
        half = len(inputs.scores) // 2
        first = sum(inputs.scores[:half]) / half
        second = sum(inputs.scores[half:]) / (len(inputs.scores) - half)
        change = second - first
        if abs(change) < _TRAJECTORY_STEADY_BELOW:
            direction = "held steady"
        else:
            direction = "rose" if change > 0 else "fell"
        sentences.append(
            f"Across the conversation, mean risk {direction} "
            f"({first:.2f} in the first half, {second:.2f} in the second, on a scale of 1 to 3)."
        )

    if inputs.dominant_emotion is not None:
        count = inputs.emotion_counts.get(inputs.dominant_emotion, 0)
        runner_up = rank_emotions(
            {e: n for e, n in inputs.emotion_counts.items() if e != inputs.dominant_emotion}
        )
        tail = f", followed by {runner_up}" if runner_up is not None else ""
        sentences.append(
            f"The most frequent emotion was {inputs.dominant_emotion} "
            f"({count} of {inputs.analysed}){tail}."
        )

    if inputs.confidence_mean is not None:
        spread_text = (
            f" (± {_percent(inputs.confidence_sd)})" if inputs.confidence_sd is not None else ""
        )
        sentences.append(
            f"The risk model's mean confidence was {_percent(inputs.confidence_mean)}{spread_text}."
        )

    return " ".join(sentences)
