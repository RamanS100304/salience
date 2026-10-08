"""The conversation summary (architecture §9): a template, not a model.

Composed deterministically from figures the service has already computed, so
the same conversation always reads the same, and every sentence can be traced
to a number on the page beside it. §9 allows a real summariser later "behind the
same service method"; this function is what it would replace, and nothing that
renders the summary would change.

**What it may say.** It describes what the models output, in plain words a
clinician reads at a glance: how many of the person's messages were rated at
each level, whether risk escalated or rose, the most common emotion, and whether
anyone has reviewed the high-risk messages. No scale numbers, standard
deviations or confidence percentages (M6 review): a reader who needs those has
the figures beside it. It never says what a person *has* or *is*. "Diagnosis",
and anything that reads like one, appears nowhere (§11, Ethics).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.labels import EMOTIONS, Emotion, RiskLevel

#: Fewer analysed turns than this and "rose" or "fell" would describe noise.
_TRAJECTORY_MIN_TURNS = 4
#: A change in mean ordinal risk smaller than this is "steady".
_TRAJECTORY_STEADY_BELOW = 0.25


@dataclass(frozen=True, slots=True)
class SummaryInputs:
    #: Turns the person spoke: the ones a model scores.
    subject_turns: int
    analysed: int
    risk_counts: dict[RiskLevel, int]
    #: High ratings at or above the reader's threshold: what counts as high risk.
    high_risk: int
    #: Of those, the ones nobody has written a reviewer note on.
    unreviewed: int
    emotion_counts: dict[Emotion, int]
    dominant_emotion: Emotion | None
    #: Analysed turns' scores in reading order.
    scores: Sequence[int]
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


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def _join(parts: Sequence[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _coverage(subject_turns: int, analysed: int) -> str:
    awaiting = subject_turns - analysed
    if awaiting:
        verb = "is" if awaiting == 1 else "are"
        return (
            f"{analysed} of the person's {_plural(subject_turns, 'message')} "
            f"{'has' if analysed == 1 else 'have'} been analysed; {awaiting} {verb} still waiting."
        )
    if subject_turns == 1:
        return "The person's one message was analysed."
    return f"All {subject_turns} of the person's messages were analysed."


def _ratings(inputs: SummaryInputs) -> list[str]:
    """How many were rated at each level, naming only the levels that occur.

    "None medium and none low" told a reader nothing the high count had not, so
    a level with no messages is left out. High is the exception: "no message
    high risk" is the one absence a clinician needs said.
    """
    medium = inputs.risk_counts.get("Medium", 0)
    low = inputs.risk_counts.get("Low", 0)
    rest = [f"{count} {level}" for count, level in ((medium, "medium"), (low, "low")) if count]
    if inputs.high_risk:
        lead = f"The model rated {_plural(inputs.high_risk, 'message')} high risk"
        sentences = [f"{_join([lead, *rest])}."]
    elif rest:
        sentences = [f"The model rated no message high risk; {_join(rest)}."]
    else:
        sentences = ["The model rated no message high risk."]
    # A High rating below the reader's threshold is not counted as high risk;
    # say so rather than let the numbers quietly disagree. Worded as the
    # workspace words it on the message itself: "Uncertain — read carefully".
    unsure = inputs.risk_counts.get("High", 0) - inputs.high_risk
    if unsure > 0:
        one = unsure == 1
        sentences.append(
            f"{_plural(unsure, 'more message')} {'was' if one else 'were'} rated high, but the "
            f"model was unsure, so {'it is' if one else 'they are'} not counted; "
            f"read {'it' if one else 'them'} carefully."
        )
    return sentences


def _trajectory(scores: Sequence[int]) -> str | None:
    if len(scores) < _TRAJECTORY_MIN_TURNS:
        return None
    half = len(scores) // 2
    change = sum(scores[half:]) / (len(scores) - half) - sum(scores[:half]) / half
    if abs(change) < _TRAJECTORY_STEADY_BELOW:
        return "Over the conversation, risk stayed about the same."
    return f"Over the conversation, risk {'rose' if change > 0 else 'fell'}."


def _emotion(inputs: SummaryInputs) -> str | None:
    if inputs.dominant_emotion is None:
        return None
    count = inputs.emotion_counts.get(inputs.dominant_emotion, 0)
    runner_up = rank_emotions(
        {e: n for e, n in inputs.emotion_counts.items() if e != inputs.dominant_emotion}
    )
    tail = f", followed by {runner_up}" if runner_up is not None else ""
    return (
        f"The most common emotion was {inputs.dominant_emotion} "
        f"({count} of {_plural(inputs.analysed, 'message')}){tail}."
    )


def _review(inputs: SummaryInputs) -> str | None:
    if not inputs.high_risk:
        return None
    if inputs.unreviewed:
        verb = "has" if inputs.unreviewed == 1 else "have"
        return f"{_plural(inputs.unreviewed, 'high-risk message')} {verb} no reviewer note yet."
    if inputs.high_risk == 1:
        return "The high-risk message has a reviewer note."
    return "Every high-risk message has a reviewer note."


def compose_session_summary(inputs: SummaryInputs) -> str:
    """A short paragraph describing one conversation's analysis, in plain words."""
    if inputs.subject_turns == 0:
        return "This conversation has no messages from the person, so there is nothing to analyse."
    if inputs.analysed == 0:
        if inputs.subject_turns == 1:
            return "The person's one message has not been analysed yet."
        return f"None of the person's {inputs.subject_turns} messages has been analysed yet."

    sentences = [_coverage(inputs.subject_turns, inputs.analysed), *_ratings(inputs)]
    if inputs.steps_up_to_high:
        sentences.append(
            f"Risk escalated to high {_times(inputs.steps_up_to_high)} during the conversation."
        )
    sentences.extend(
        s for s in (_trajectory(inputs.scores), _emotion(inputs), _review(inputs)) if s is not None
    )
    return " ".join(sentences)
