"""The deterministic reading of a message that all three mock components share.

One function, ``read``, turns a message into lexicon hits and two probability
distributions. The distress classifier reports the risk distribution, the
emotion classifier the emotion distribution, and the explainer turns the hits
into attributions — so the three components can never disagree about the same
text, which three independently written mocks eventually would.

**Determinism, precisely.** The same text always produces the same reading, in
every process, on every machine. That rules out Python's built-in ``hash()``:
it is salted per process (``PYTHONHASHSEED``), so a mock seeded with it would
return one answer in the API and another in the test that checks it. The seed
is a BLAKE2b digest of the NFC-normalised text instead. The small jitter that
seed drives exists only so that two different sentences with the same lexicon
hits do not get byte-identical confidences — which would look fake on a chart.

**The shape of the numbers.** Risk evidence is squashed into a score in
``[0, 1)`` and turned into a distribution over Low/Medium/High by distance from
each level's centre. The spread of that distribution narrows as evidence grows:
a message with no signal at all is called Low at roughly 0.7, not 0.99, because
a model that is certain about an empty message is miscalibrated, and a mock that
teaches the interface to expect that would mislead it.
"""

from __future__ import annotations

import hashlib
import math
import random
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from app.ai.labels import EMOTIONS, RISK_LEVELS, Emotion, RiskLevel
from app.ai.mock.lexicon import (
    CRITICAL_TERMS,
    EMOTION_TERMS,
    INTENSIFIERS,
    NEGATION_FACTOR,
    NEGATION_WINDOW,
    NEGATORS,
    PROTECTIVE_TERMS,
    RISK_TERMS,
    WORD_PATTERN,
    normalise,
)

#: Centre of each risk level on the squashed score. The boundaries fall half
#: way between neighbours: Low below ~0.36, High above ~0.74.
_RISK_CENTRES: Final[dict[RiskLevel, float]] = {"Low": 0.15, "Medium": 0.57, "High": 0.9}

#: How quickly accumulated risk evidence saturates the score. At 1.1 a single
#: strong word ("trapped") reads Medium and two of them read High.
_RISK_GAIN: Final[float] = 1.1

#: The score a non-negated ``CRITICAL_TERMS`` word guarantees — inside High.
_CRITICAL_FLOOR: Final[float] = 0.85

#: Spread of the risk distribution with overwhelming evidence, and how much
#: wider it is with none.
_SIGMA_FLOOR: Final[float] = 0.12
_SIGMA_UNCERTAINTY: Final[float] = 0.25

#: Pseudo-score Neutral starts with, so a message with no emotional language is
#: Neutral, and one weak emotion word does not overrule it on its own.
_NEUTRAL_BASELINE: Final[float] = 0.6

#: Logit for an emotion the message offers no evidence for. Below zero, so that
#: seven absent emotions do not collectively drown out the one that is present.
_ABSENT_LOGIT: Final[float] = -1.0

#: Softmax inverse temperature for the emotion distribution.
_EMOTION_SHARPNESS: Final[float] = 3.0

_RISK_JITTER: Final[float] = 0.02
_EMOTION_JITTER: Final[float] = 0.03


@dataclass(frozen=True, slots=True)
class Hit:
    """One lexicon word as it occurs in the message, after modifiers."""

    #: Exactly as written, so an explanation can name it and the interface can find it.
    surface: str
    #: Signed attribution towards risk: positive pushes up, negative pulls down.
    risk: float
    #: Explicit self-harm language, not negated (``CRITICAL_TERMS``).
    critical: bool
    #: The emotion this occurrence supports, if any. ``None`` when negated.
    emotion: Emotion | None
    emotion_strength: float


@dataclass(frozen=True, slots=True)
class Reading:
    hits: tuple[Hit, ...]
    risk_scores: dict[RiskLevel, float]
    emotion_scores: dict[Emotion, float]

    @property
    def risk_level(self) -> RiskLevel:
        return _argmax(self.risk_scores, RISK_LEVELS)

    @property
    def emotion(self) -> Emotion:
        return _argmax(self.emotion_scores, EMOTIONS)


def stable_seed(text: str) -> int:
    """A process-independent 64-bit seed for ``text``."""
    canonical = unicodedata.normalize("NFC", text.strip())
    return int.from_bytes(hashlib.blake2b(canonical.encode(), digest_size=8).digest(), "big")


@lru_cache(maxsize=4096)
def read(text: str) -> Reading:
    """Read one message. Pure, and cached because three components ask in a row."""
    hits = tuple(_hits(text))
    # A jitter source private to this text. Never the module-level ``random``:
    # that is shared state, and shared state is what makes a mock flaky.
    rng = random.Random(stable_seed(text))  # noqa: S311 - presentation jitter, not security
    return Reading(
        hits=hits,
        risk_scores=_risk_distribution(hits, rng),
        emotion_scores=_emotion_distribution(hits, rng),
    )


def _hits(text: str) -> list[Hit]:
    words = [(match.group(0), normalise(match.group(0))) for match in WORD_PATTERN.finditer(text)]
    hits: list[Hit] = []
    for index, (surface, key) in enumerate(words):
        base_risk = RISK_TERMS.get(key, PROTECTIVE_TERMS.get(key, 0.0))
        emotion_entry = EMOTION_TERMS.get(key)
        if not base_risk and emotion_entry is None:
            continue

        preceding = [lookup for _, lookup in words[max(0, index - NEGATION_WINDOW) : index]]
        negated = any(word in NEGATORS for word in preceding)
        boost = INTENSIFIERS.get(preceding[-1], 1.0) if preceding else 1.0

        risk = _clamp(base_risk * boost, -1.0, 1.0)
        if negated:
            # A denial of self-harm is not evidence of safety, so a negated
            # critical term contributes nothing rather than flipping into a
            # protective factor; any other negated term flips, weakened.
            risk = 0.0 if key in CRITICAL_TERMS else risk * NEGATION_FACTOR

        emotion: Emotion | None = None
        strength = 0.0
        if emotion_entry is not None and not negated:
            emotion, base_strength = emotion_entry
            strength = min(1.0, base_strength * boost)

        if not risk and emotion is None:
            continue
        hits.append(
            Hit(
                surface=surface,
                risk=risk,
                critical=key in CRITICAL_TERMS and not negated,
                emotion=emotion,
                emotion_strength=strength,
            )
        )
    return hits


def _risk_distribution(hits: tuple[Hit, ...], rng: random.Random) -> dict[RiskLevel, float]:
    net = sum(hit.risk for hit in hits)
    evidence = sum(abs(hit.risk) for hit in hits)

    score = 1.0 - math.exp(-_RISK_GAIN * max(net, 0.0))
    if any(hit.critical for hit in hits):
        score = max(score, _CRITICAL_FLOOR)
    score = _clamp(score + rng.uniform(-_RISK_JITTER, _RISK_JITTER), 0.0, 1.0)

    sigma = _SIGMA_FLOOR + _SIGMA_UNCERTAINTY * math.exp(-evidence)
    logits = {
        level: -((score - centre) ** 2) / (2 * sigma**2) for level, centre in _RISK_CENTRES.items()
    }
    return _softmax(logits)


def _emotion_distribution(hits: tuple[Hit, ...], rng: random.Random) -> dict[Emotion, float]:
    totals: dict[Emotion, float] = dict.fromkeys(EMOTIONS, 0.0)
    totals["Neutral"] = _NEUTRAL_BASELINE
    for hit in hits:
        if hit.emotion is not None:
            totals[hit.emotion] += hit.emotion_strength

    logits = {
        emotion: (_EMOTION_SHARPNESS * total if total > 0 else _ABSENT_LOGIT)
        + rng.uniform(-_EMOTION_JITTER, _EMOTION_JITTER)
        for emotion, total in totals.items()
    }
    return _softmax(logits)


def _softmax[K: str](logits: dict[K, float]) -> dict[K, float]:
    peak = max(logits.values())
    weights = {label: math.exp(value - peak) for label, value in logits.items()}
    total = sum(weights.values())
    return {label: weight / total for label, weight in weights.items()}


def _argmax[K: str](scores: dict[K, float], order: tuple[K, ...]) -> K:
    """The most probable label; ties go to the earlier label in ``order``.

    A tie is practically impossible after the jitter, but "practically" is not
    "never", and a mock whose answer depends on dictionary iteration order is
    not deterministic.
    """
    return max(order, key=lambda label: (scores[label], -order.index(label)))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
