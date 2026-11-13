"""The AI contract — the one boundary the whole architecture exists to protect.

Everything upstream of this module (services, repositories, endpoints, the
frontend) depends on the shapes declared here and on nothing behind them. The
deterministic mock satisfies these Protocols today; three fine-tuned MentalBERT
components and a Captum/LIME explainer satisfy them in Semester 2. Nothing else
changes when that happens (ADR-005).

This file imports Pydantic, the standard library's typing machinery, and
``labels.py``. Nothing else, ever. A contract that imports an implementation is
not a contract.

``AnalysisResult`` serialises to exactly the JSON in the project brief::

    {
      "risk_level": "High",
      "risk_confidence": 0.95,
      "primary_emotion": "Despair",
      "emotion_confidence": 0.88,
      "explainability": [
        {"word": "trapped", "weight": 0.85, "type": "risk_driver"}
      ]
    }

Same keys, same order, no extras. ``tests/unit/test_ai_contract.py`` asserts it.
"""

from __future__ import annotations

from typing import Annotated, Final, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai.labels import Emotion, RiskLevel, TokenType

#: An explanation never lists more words than a BERT encoder can see. 512 is
#: MentalBERT's context window, so an attribution over a longer message has
#: already been truncated by the model; a provider claiming more is wrong.
MAX_EXPLANATION_TOKENS: Final[int] = 512

#: Longest word an explanation may carry. Captum works on subwords and the
#: provider merges them back (architecture §7.6); a "word" longer than this is a
#: merge that went wrong, not language.
MAX_TOKEN_LENGTH: Final[int] = 128

#: A confidence or a share of a distribution.
Probability = Annotated[float, Field(ge=0.0, le=1.0)]


class _Frozen(BaseModel):
    """Contract values are facts about one inference. They are never mutated."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ExplanationToken(_Frozen):
    """One word and how much it pushed the prediction.

    **Sign convention.** ``weight`` is an attribution towards *risk*, in
    ``[-1, 1]``: a ``risk_driver`` is positive, a ``protective`` factor is
    negative (it pulled the risk down), and an ``emotion_driver`` is positive
    support for the predicted emotion. This is the sign Captum's integrated
    gradients already produce for a target class, so the Semester-2 explainer
    needs no re-interpretation. The interface maps ``|weight|`` to highlight
    strength and ``type`` to hue.
    """

    word: str = Field(min_length=1, max_length=MAX_TOKEN_LENGTH, examples=["trapped"])
    weight: float = Field(ge=-1.0, le=1.0, examples=[0.85])
    type: TokenType = Field(examples=["risk_driver"])


class DistressPrediction(_Frozen):
    """What a ``DistressClassifier`` returns."""

    risk_level: RiskLevel
    risk_confidence: Probability
    #: The full distribution over the three levels, when the provider has one.
    #: Not part of the wire contract; persisted with the prediction so that
    #: Semester 2's evaluation (calibration, confusion matrices) has it.
    scores: dict[RiskLevel, Probability] | None = None


class EmotionPrediction(_Frozen):
    """What an ``EmotionClassifier`` returns."""

    primary_emotion: Emotion
    emotion_confidence: Probability
    #: The distribution over the eight ADR-015 labels, when the provider has one.
    scores: dict[Emotion, Probability] | None = None
    #: A second emotion the provider is also confident of, when there is one
    #: (ADR-079). Not part of the wire contract: a message often carries two
    #: (sadness *and* despair), and ``AnalysisResult`` has room for one. It is
    #: persisted with the diagnostics and served beside the result.
    secondary_emotion: Emotion | None = None

    @model_validator(mode="after")
    def _secondary_differs(self) -> EmotionPrediction:
        if self.secondary_emotion is not None and self.secondary_emotion == self.primary_emotion:
            raise ValueError("secondary_emotion repeats primary_emotion")
        return self


class AnalysisResult(_Frozen):
    """The exact wire schema the frontend is built against.

    ``explainability`` is in **reading order**: the first entry is the earliest
    word in the message, and a word that occurs twice and matters twice appears
    twice. That makes highlighting a single left-to-right scan — the *k*-th
    entry for a word is the *k*-th whole-word occurrence of it in the text — and
    it is enforced by the pipeline, so no provider can return an explanation the
    interface cannot place.
    """

    risk_level: RiskLevel = Field(examples=["High"])
    risk_confidence: float = Field(ge=0.0, le=1.0, examples=[0.95])
    primary_emotion: Emotion = Field(examples=["Despair"])
    emotion_confidence: float = Field(ge=0.0, le=1.0, examples=[0.88])
    explainability: list[ExplanationToken] = Field(max_length=MAX_EXPLANATION_TOKENS)


# ------------------------------------------------------------- the Protocols --
#
# Each component declares a ``name`` and a ``version``. Those two strings, plus
# the provider it was registered under, are what a prediction is bound to in the
# ``model_versions`` table (ADR-009). Change the weights, change the version —
# otherwise October's report and November's report disagree about what "the
# model" said, and neither can be reproduced.
#
# The methods are synchronous on purpose. Inference is CPU-bound; the service
# runs the pipeline on a worker thread so the event loop is never blocked, and
# a provider author never has to think about asyncio.


@runtime_checkable
class DistressClassifier(Protocol):
    name: str
    version: str

    def predict(self, text: str) -> DistressPrediction: ...


@runtime_checkable
class EmotionClassifier(Protocol):
    name: str
    version: str

    def predict(self, text: str) -> EmotionPrediction: ...


@runtime_checkable
class ExplainabilityService(Protocol):
    """Explains a prediction that has already been made.

    Receives both predicted labels because attribution is always *with respect
    to a target*: integrated gradients needs the risk class to explain risk
    drivers and the emotion class to explain emotion drivers. Asking the
    explainer to re-derive them would mean a second forward pass and, worse, a
    chance of explaining a label the classifier did not produce.
    """

    name: str
    version: str

    def generate(
        self, text: str, *, risk_level: RiskLevel, emotion: Emotion
    ) -> list[ExplanationToken]: ...
