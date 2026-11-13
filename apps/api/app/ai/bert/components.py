"""The three components, and every rule that turns scores into an analysis.

**Risk.** The model gives one probability *p* that the writer is at risk. The
model card's cut-offs band it: *p* ≥ High → High, *p* ≥ Medium → Medium, else
Low. Both cut-offs were fixed on validation data before any test was run
(High at 90% recall, Medium at 97% — safety first, so Medium is wide).

``risk_confidence`` is the model's probability for the side of the decision the
level is on: *p* for High and Medium, which both flag the writer, and 1 - *p*
for Low. *p* is therefore always recoverable from a stored prediction, and a
Medium near its lower cut-off reads as uncertain, which it is.

**Emotion.** Eight independent probabilities, one per ADR-015 label. The shown
emotion is the most probable label among those above their own cut-off, and
Neutral if none is. This is the rule the cut-offs were evaluated with.
``emotion_confidence`` is that label's probability; for the Neutral fallback,
where no label passed, it is 1 minus the strongest other emotion's probability
(how sure the model is that none is present), not Neutral's own score, which is
often near zero when the head simply found nothing to name.

**Explanation.** Occlusion: each word is replaced in turn and both models are
re-run. A word's effect is the change *d* in log-odds its replacement causes,
squashed to ``[-1, 1]`` with tanh(d/2) (which is 2*sigmoid(d) - 1), so a weight
means the same thing in every message instead of being scaled to its strongest
word.

The word is replaced, not deleted, and *d* is the mean over two replacements:
BERT's ``[MASK]`` and ``[UNK]`` tokens. Deleting a word breaks the sentence
("I feel , but my sister..."), and the model then reacts to the broken grammar,
not to the missing word; a single replacement token has its own pull. Measured
on "Sometimes I feel trapped, but my sister checks in on me", "trapped" scored
-0.75 deleted, -0.33 masked and +0.29 as unknown: its sign was an artefact of
the method. Averaging two baselines is the same remedy integrated gradients
uses, and it removed that artefact while sharpening High turns ("burden",
"everyone", "unbearable" rather than "burden" alone).

* The panel explains the decision that was made. For High and Medium, a word
  that raises risk by at least ``RISK_MIN_WEIGHT`` is a ``risk_driver``; for
  Low, a word that lowers it by as much is ``protective``. A word pulling
  against the decision is not shown: "want" lowering a High turn's score a
  little is not why the turn is High.
* Otherwise, a word that supports the shown emotion by at least
  ``EMOTION_MIN_WEIGHT`` is an ``emotion_driver``. Neutral has no drivers.
* Function words are never highlighted, except negations, which often carry
  the meaning ("not", "never").
* At most ``MAX_HIGHLIGHTS`` words, the strongest, returned in reading order.

Occlusion was chosen over integrated gradients and LIME: it needs no gradients,
explains exactly the two models that produced the labels, and is
deterministic. It is measured, not approximated — the cost is two extra
forward passes per word, about half a second for a chat turn on a CPU.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.ai.bert.model_card import ModelCard
from app.ai.bert.scorer import Scorer, sigmoid
from app.ai.contracts import (
    DistressPrediction,
    EmotionPrediction,
    ExplanationToken,
)
from app.ai.labels import EMOTIONS, Emotion, RiskLevel
from app.ai.placement import place

#: Revision of the rules in this file. Bump it when a rule changes; the weights
#: and the card are versioned by their digests.
RULES_REVISION: Final[str] = "1.2.0"

#: Smallest |weight| that makes a word a risk driver or a protective factor.
#: 0.15 is a change of about 0.3 in log-odds: roughly a third more, or less, risk.
RISK_MIN_WEIGHT: Final[float] = 0.15

#: Smallest weight that makes a word an emotion driver.
EMOTION_MIN_WEIGHT: Final[float] = 0.15

#: Most words highlighted in one message.
MAX_HIGHLIGHTS: Final[int] = 6

#: Most words occluded. The risk model reads 256 word pieces, so words beyond
#: about the 150th are outside what it saw; 120 keeps the cost bounded.
MAX_OCCLUDED_WORDS: Final[int] = 120

#: A word: letters and digits, with inner apostrophes or hyphens (can't, self-harm).
WORD: Final[re.Pattern[str]] = re.compile(r"[^\W_]+(?:['\u2019\-][^\W_]+)*")

#: Words never highlighted. Negations are deliberately absent.
FUNCTION_WORDS: Final[frozenset[str]] = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "so", "if", "then", "than", "as",
        "of", "to", "in", "on", "at", "by", "for", "with", "from", "about", "into",
        "i", "me", "my", "mine", "myself", "you", "your", "yours", "he", "him", "his",
        "she", "her", "hers", "it", "its", "we", "us", "our", "they", "them", "their",
        "this", "that", "these", "those", "is", "am", "are", "was", "were", "be",
        "been", "being", "do", "does", "did", "have", "has", "had", "i'm", "i\u2019m",
        "it's", "it\u2019s", "i've", "i\u2019ve", "just", "there", "here", "what", "which",
        "who", "when", "where", "how", "all", "some", "any", "very", "really", "too",
        "feel", "feels", "felt", "feeling", "thing", "things", "get", "gets", "got",
        "might", "since",
    }
)  # fmt: skip


def _identity_suffix(scorer_label: str, weights_sha: str, card_sha: str) -> str:
    """``risk_v3_aug+fa0665e8db+card.1a2b3c4d+r1.1.0`` — at most 64 characters (ADR-037).

    Weights, card and rules each change what a component says, so each is in it.
    """
    return f"{scorer_label[:24]}+{weights_sha[:10]}+card.{card_sha[:8]}+r{RULES_REVISION}"


# ------------------------------------------------------------------- risk ---
def risk_level_for(probability: float, card: ModelCard) -> RiskLevel:
    if probability >= card.risk_cutoffs.high:
        return "High"
    if probability >= card.risk_cutoffs.medium:
        return "Medium"
    return "Low"


def risk_confidence_for(probability: float, level: RiskLevel) -> float:
    return probability if level != "Low" else 1.0 - probability


class BertDistressClassifier:
    name = "salience-bert-risk"

    def __init__(self, scorer: Scorer, card: ModelCard, card_sha: str) -> None:
        self._scorer = scorer
        self._card = card
        weights = scorer.risk_weights
        self.version = _identity_suffix(weights.label, weights.sha256, card_sha)

    def predict(self, text: str) -> DistressPrediction:
        probability = sigmoid(self._scorer.risk_logits([text])[0])
        level = risk_level_for(probability, self._card)
        # ``scores`` is a distribution over the three levels, and a binary model
        # with two cut-offs has none. ``risk_confidence`` keeps *p* recoverable.
        return DistressPrediction(
            risk_level=level, risk_confidence=risk_confidence_for(probability, level)
        )


# ---------------------------------------------------------------- emotion ---
def emotion_confidence_for(
    probabilities: Sequence[float], emotion: Emotion, card: ModelCard
) -> float:
    """The shown label's probability, or, for the Neutral fallback, 1 - the strongest other."""
    neutral = EMOTIONS.index("Neutral")
    if emotion == "Neutral" and probabilities[neutral] < card.emotion_cutoff_vector()[neutral]:
        return 1.0 - max(p for index, p in enumerate(probabilities) if index != neutral)
    return probabilities[EMOTIONS.index(emotion)]


def secondary_emotion_for(
    probabilities: Sequence[float], primary: Emotion, card: ModelCard
) -> Emotion | None:
    """The next most probable label above its own cut-off, if any (ADR-079).

    Never Neutral, and none when the primary is Neutral: "Sadness and Neutral"
    says nothing a reader can use.
    """
    if primary == "Neutral":
        return None
    best: Emotion | None = None
    best_probability = -1.0
    for label, probability, cutoff in zip(
        EMOTIONS, probabilities, card.emotion_cutoff_vector(), strict=True
    ):
        if label in {primary, "Neutral"} or probability < cutoff:
            continue
        if probability > best_probability:
            best, best_probability = label, probability
    return best


def emotion_for(probabilities: Sequence[float], card: ModelCard) -> Emotion:
    """The most probable label above its own cut-off; Neutral if there is none."""
    best: Emotion | None = None
    best_probability = -1.0
    for label, probability, cutoff in zip(
        EMOTIONS, probabilities, card.emotion_cutoff_vector(), strict=True
    ):
        if probability >= cutoff and probability > best_probability:
            best, best_probability = label, probability
    return best if best is not None else "Neutral"


class BertEmotionClassifier:
    name = "salience-bert-emotion"

    def __init__(self, scorer: Scorer, card: ModelCard, card_sha: str) -> None:
        self._scorer = scorer
        self._card = card
        weights = scorer.emotion_weights
        self.version = _identity_suffix(weights.label, weights.sha256, card_sha)

    def predict(self, text: str) -> EmotionPrediction:
        probabilities = [sigmoid(logit) for logit in self._scorer.emotion_logits([text])[0]]
        emotion = emotion_for(probabilities, self._card)
        return EmotionPrediction(
            primary_emotion=emotion,
            emotion_confidence=emotion_confidence_for(probabilities, emotion, self._card),
            scores=dict(zip(EMOTIONS, probabilities, strict=True)),
            secondary_emotion=secondary_emotion_for(probabilities, emotion, self._card),
        )


# ------------------------------------------------------------ explanation ---
@dataclass(frozen=True, slots=True)
class _Word:
    text: str
    start: int
    end: int


def words_of(text: str) -> list[_Word]:
    return [_Word(m.group(), m.start(), m.end()) for m in WORD.finditer(text)]


def replaced(text: str, word: _Word, placeholder: str) -> str:
    """``text`` with one occurrence of ``word`` replaced by ``placeholder``."""
    return f"{text[: word.start]}{placeholder}{text[word.end :]}"


def effect(delta: float) -> float:
    """A change in log-odds as a weight in ``[-1, 1]``: tanh(d/2) = 2*sigmoid(d) - 1."""
    return math.tanh(delta / 2.0)


def _placeable(text: str, chosen: list[tuple[_Word, ExplanationToken]]) -> list[ExplanationToken]:
    """Keep only tokens the reading-order rule places on the occurrence meant.

    The rule (``placement.py``) searches for each word from the previous match.
    A word that also occurs earlier inside a longer token ("harm" after
    "self-harm") could be placed on the wrong occurrence; such a token is
    dropped rather than highlighted in the wrong place.
    """
    kept = list(chosen)
    while kept:
        spans = place(text, [token.word for _, token in kept])
        wrong = next(
            (
                index
                for index, (span, (word, _)) in enumerate(zip(spans, kept, strict=True))
                if span is None or span.start != word.start
            ),
            None,
        )
        if wrong is None:
            break
        del kept[wrong]
    return [token for _, token in kept]


class OcclusionExplainer:
    name = "salience-bert-occlusion"

    def __init__(self, scorer: Scorer) -> None:
        self._scorer = scorer
        risk, emotion = scorer.risk_weights, scorer.emotion_weights
        self.version = f"{RULES_REVISION}+risk.{risk.sha256[:10]}+emotion.{emotion.sha256[:10]}"

    def generate(
        self, text: str, *, risk_level: RiskLevel, emotion: Emotion
    ) -> list[ExplanationToken]:
        flagged = risk_level != "Low"
        words = [w for w in words_of(text) if w.text.lower() not in FUNCTION_WORDS]
        words = words[:MAX_OCCLUDED_WORDS]
        if not words:
            return []

        placeholders = self._scorer.placeholders
        if not placeholders:
            raise ValueError("the scorer offers no placeholder token to occlude with")
        variants = [text]
        for placeholder in placeholders:
            variants.extend(replaced(text, word, placeholder) for word in words)
        risk = self._scorer.risk_logits(variants)
        emotion_index = EMOTIONS.index(emotion)
        explain_emotion = emotion != "Neutral"
        emotions = (
            [row[emotion_index] for row in self._scorer.emotion_logits(variants)]
            if explain_emotion
            else []
        )

        def mean_change(scores: list[float], position: int) -> float:
            """Full-text score minus the mean over the placeholders at ``position``."""
            count = len(words)
            replaced_scores = [
                scores[1 + round_ * count + position] for round_ in range(len(placeholders))
            ]
            return scores[0] - sum(replaced_scores) / len(replaced_scores)

        chosen: list[tuple[_Word, ExplanationToken]] = []
        for position, word in enumerate(words):
            risk_weight = effect(mean_change(risk, position))
            if flagged and risk_weight >= RISK_MIN_WEIGHT:
                token = ExplanationToken(word=word.text, weight=risk_weight, type="risk_driver")
                chosen.append((word, token))
                continue
            if not flagged and risk_weight <= -RISK_MIN_WEIGHT:
                token = ExplanationToken(word=word.text, weight=risk_weight, type="protective")
                chosen.append((word, token))
                continue
            if explain_emotion:
                weight = effect(mean_change(emotions, position))
                if weight >= EMOTION_MIN_WEIGHT:
                    token = ExplanationToken(word=word.text, weight=weight, type="emotion_driver")
                    chosen.append((word, token))

        if len(chosen) > MAX_HIGHLIGHTS:
            strongest = sorted(
                range(len(chosen)), key=lambda index: abs(chosen[index][1].weight), reverse=True
            )[:MAX_HIGHLIGHTS]
            chosen = [chosen[index] for index in sorted(strongest)]
        return _placeable(text, chosen)
