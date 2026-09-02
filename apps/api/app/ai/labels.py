"""The canonical prediction vocabularies (ADR-015).

**This file is a contract, not a convenience.** Every risk level and every
emotion the system can ever produce is declared here exactly once. The mock
providers emit from this vocabulary today; the fine-tuned MentalBERT emotion head
must be trained against exactly these eight classes in M12, so that swapping the
provider requires no vocabulary migration, no data backfill, and no rework of the
chart palette.

Because these are ``Literal`` types, they surface in the OpenAPI schema as string
enums, which ``openapi-typescript`` turns into TypeScript unions. An invalid
emotion is therefore a *compile error* in the frontend rather than a runtime
surprise — one declaration, enforced across two languages.
"""

from __future__ import annotations

from typing import Final, Literal, get_args

# --------------------------------------------------------------------- risk ---
RiskLevel = Literal["High", "Medium", "Low"]

RISK_LEVELS: Final[tuple[RiskLevel, ...]] = get_args(RiskLevel)

#: Ordinal mapping used by the analytics engine. This is the ONLY place risk
#: becomes numeric; nothing else may assume an encoding.
RISK_SCORE: Final[dict[RiskLevel, int]] = {"Low": 1, "Medium": 2, "High": 3}

#: Inverse of RISK_SCORE, for turning a rounded mean back into a label.
SCORE_TO_RISK: Final[dict[int, RiskLevel]] = {1: "Low", 2: "Medium", 3: "High"}

# ------------------------------------------------------------------ emotion ---
Emotion = Literal[
    "Despair",
    "Anxiety",
    "Anger",
    "Sadness",
    "Fear",
    "Hope",
    "Neutral",
    "Joy",
]

EMOTIONS: Final[tuple[Emotion, ...]] = get_args(Emotion)

#: Valence grouping. Drives the design system's hue assignment and the
#: "protective factor" framing in the explainability panel.
NEGATIVE_EMOTIONS: Final[frozenset[Emotion]] = frozenset(
    {"Despair", "Anxiety", "Anger", "Sadness", "Fear"}
)
POSITIVE_EMOTIONS: Final[frozenset[Emotion]] = frozenset({"Hope", "Joy"})
NEUTRAL_EMOTIONS: Final[frozenset[Emotion]] = frozenset({"Neutral"})

# ------------------------------------------------------- explainability tokens ---
TokenType = Literal["risk_driver", "protective", "emotion_driver"]

TOKEN_TYPES: Final[tuple[TokenType, ...]] = get_args(TokenType)


def risk_score(level: RiskLevel) -> int:
    """Return the ordinal score for a risk level."""
    return RISK_SCORE[level]


def emotion_valence(emotion: Emotion) -> Literal["negative", "neutral", "positive"]:
    """Return the valence group an emotion belongs to."""
    if emotion in NEGATIVE_EMOTIONS:
        return "negative"
    if emotion in POSITIVE_EMOTIONS:
        return "positive"
    return "neutral"


def is_valid_emotion(candidate: str) -> bool:
    """Guard used by the provider contract test (§11, Testing)."""
    return candidate in EMOTIONS
