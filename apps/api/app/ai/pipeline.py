"""Runs the three providers and enforces the contract on what they return.

The service layer never calls a provider directly. It calls ``AnalysisPipeline``,
which does three things no individual provider can be trusted to do:

1. **Runs the stages in the order §7.5 fixes** — distress, then emotion, then an
   explanation of *those two* labels — and times each one.
2. **Turns every provider failure into one exception type.** A tokenizer error,
   a CUDA out-of-memory, a wrong return type: all become ``InferenceError`` with
   the stage that failed. The service records it as a FAILED prediction and
   answers 502; it never needs to know what a model can throw.
3. **Rejects output that violates the contract** rather than persisting it. A
   confidence outside ``[0, 1]``, an emotion outside the frozen eight, a
   ``protective`` token with a positive weight, an explanation naming a word the
   message does not contain — each is a provider bug, and each fails here, in
   the stage that produced it, instead of reaching a chart.

The third point is what makes the Semester-2 swap safe to *attempt*: a
MentalBERT explainer that merges subwords wrongly fails loudly on its first
message instead of quietly highlighting the wrong words for a month.

Every number leaving the pipeline is quantised to four decimal places, which is
what the database stores. The response to ``:analyze`` and every later read of
the same prediction are therefore identical, not merely close.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal, TypeVar, cast

from pydantic import BaseModel, ValidationError

from app.ai.contracts import (
    MAX_EXPLANATION_TOKENS,
    AnalysisResult,
    DistressClassifier,
    DistressPrediction,
    EmotionClassifier,
    EmotionPrediction,
    ExplainabilityService,
    ExplanationToken,
)
from app.ai.description import ModelDescription
from app.ai.placement import whole_word

#: Four decimal places — the scale of every NUMERIC column a prediction lands in.
PRECISION: Final[int] = 4

#: Longest provider error message kept. Exception text is attacker-adjacent
#: (it can echo input) and unbounded; the stage and the type are what matter.
MAX_ERROR_LENGTH: Final[int] = 500

InferenceStage = Literal["distress", "emotion", "explainability"]

_T = TypeVar("_T")


class InferenceError(Exception):
    """A provider failed, or returned something the contract forbids.

    Deliberately not a ``DomainError``: ``app.ai`` knows nothing about HTTP or
    the error hierarchy. ``AnalysisService`` translates it into a FAILED
    prediction and an ``AIProviderError``.
    """

    def __init__(self, stage: InferenceStage, reason: str) -> None:
        self.stage: InferenceStage = stage
        self.reason = reason[:MAX_ERROR_LENGTH]
        super().__init__(f"{stage} stage failed: {self.reason}")


@dataclass(frozen=True, slots=True)
class ComponentIdentity:
    """What a prediction is bound to: one row in ``model_versions``."""

    provider: str
    name: str
    version: str


@dataclass(frozen=True, slots=True)
class PipelineIdentity:
    """The three components a pipeline runs, by name and version."""

    provider: str
    distress: ComponentIdentity
    emotion: ComponentIdentity
    explainability: ComponentIdentity


@dataclass(frozen=True, slots=True)
class PipelineOutput:
    """One successful analysis.

    ``result`` is the wire contract. ``diagnostics`` is everything a researcher
    may want later that the contract does not carry — the full score
    distributions and per-stage timings — and is persisted as ``raw_output``.
    """

    result: AnalysisResult
    latency_ms: int
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderBundle:
    """The three components one provider supplies, and what it says about them.

    ``description`` is for the Model Information page (ADR-080): optional,
    because a provider with no model card, such as the mock, has nothing true
    to say about cut-offs or limitations.
    """

    distress: DistressClassifier
    emotion: EmotionClassifier
    explainability: ExplainabilityService
    description: ModelDescription | None = None


class AnalysisPipeline:
    """Distress → emotion → explanation, with the contract enforced in between."""

    def __init__(self, provider: str, bundle: ProviderBundle) -> None:
        self._bundle = bundle
        self.description = bundle.description
        self.identity = PipelineIdentity(
            provider=provider,
            distress=_identity_of(provider, bundle.distress),
            emotion=_identity_of(provider, bundle.emotion),
            explainability=_identity_of(provider, bundle.explainability),
        )

    def run(self, text: str) -> PipelineOutput:
        """Analyse one message. Raises ``InferenceError`` and nothing else.

        Synchronous by design: the caller runs it on a worker thread, so a
        provider that holds the GIL for two seconds of matrix multiplication
        does not stall every other request on the event loop.
        """
        started = time.perf_counter()
        timings: dict[str, float] = {}

        distress = self._stage(
            "distress", timings, DistressPrediction, lambda: self._bundle.distress.predict(text)
        )
        emotion = self._stage(
            "emotion", timings, EmotionPrediction, lambda: self._bundle.emotion.predict(text)
        )
        tokens = self._stage(
            "explainability",
            timings,
            list,
            lambda: self._bundle.explainability.generate(
                text, risk_level=distress.risk_level, emotion=emotion.primary_emotion
            ),
        )

        try:
            explanation = _validate_explanation(text, tokens)
            result = AnalysisResult(
                risk_level=distress.risk_level,
                risk_confidence=_quantise(distress.risk_confidence),
                primary_emotion=emotion.primary_emotion,
                emotion_confidence=_quantise(emotion.emotion_confidence),
                explainability=explanation,
            )
        except (ValidationError, ValueError) as exc:
            raise InferenceError("explainability", _describe(exc)) from exc

        latency_ms = math.ceil((time.perf_counter() - started) * 1000)
        diagnostics: dict[str, Any] = {
            "stage_ms": {stage: round(ms, 3) for stage, ms in timings.items()},
            "risk_scores": _quantised_scores(distress.scores),
            "emotion_scores": _quantised_scores(emotion.scores),
            "secondary_emotion": emotion.secondary_emotion,
        }
        return PipelineOutput(result=result, latency_ms=latency_ms, diagnostics=diagnostics)

    # ------------------------------------------------------------ internals --
    @staticmethod
    def _stage(
        stage: InferenceStage,
        timings: dict[str, float],
        expected: type[_T],
        call: Callable[[], object],
    ) -> _T:
        """Run one provider call, time it, and check what came back."""
        stage_started = time.perf_counter()
        try:
            value = call()
        except Exception as exc:
            raise InferenceError(stage, _describe(exc)) from exc
        finally:
            timings[stage] = (time.perf_counter() - stage_started) * 1000

        if not isinstance(value, expected):
            raise InferenceError(
                stage,
                f"returned {type(value).__name__}, the contract requires {expected.__name__}",
            )
        if isinstance(value, BaseModel):
            # Re-validate rather than trust the instance: ``model_construct``
            # builds a model without running a single validator, so a provider
            # can hand back a confidence of 1.5 inside a perfectly typed object.
            try:
                return cast("_T", type(value).model_validate(value.model_dump()))
            except ValidationError as exc:
                raise InferenceError(stage, _describe(exc)) from exc
        return value


def _identity_of(provider: str, component: object) -> ComponentIdentity:
    name = getattr(component, "name", None)
    version = getattr(component, "version", None)
    if not isinstance(name, str) or not name or not isinstance(version, str) or not version:
        raise TypeError(
            f"{type(component).__name__} must declare non-empty string 'name' and 'version' "
            "attributes; a prediction cannot be bound to an anonymous model (ADR-009)"
        )
    return ComponentIdentity(provider=provider, name=name, version=version)


def _validate_explanation(text: str, tokens: list[Any]) -> list[ExplanationToken]:
    """Check every explanation token and return them quantised.

    Three rules, each one something the interface relies on:

    * every entry is an ``ExplanationToken`` — not a dict, not a tuple;
    * the sign matches the type (``protective`` pulls risk down, the others
      push), because the highlighter reads the hue from ``type`` and the
      strength from ``|weight|`` and the two must not contradict each other;
    * the words occur in the message, as whole words, in the order given —
      the reading-order rule documented on ``AnalysisResult``.
    """
    if len(tokens) > MAX_EXPLANATION_TOKENS:
        raise ValueError(
            f"{len(tokens)} explanation tokens exceeds the limit of {MAX_EXPLANATION_TOKENS}"
        )

    cursor = 0
    checked: list[ExplanationToken] = []
    for index, candidate in enumerate(tokens):
        if not isinstance(candidate, ExplanationToken):
            raise ValueError(
                f"token {index} is a {type(candidate).__name__}, not an ExplanationToken"
            )
        # Same reason as the stage check: an instance is not proof of validity.
        token = ExplanationToken.model_validate(candidate.model_dump())
        if token.type == "protective" and token.weight > 0:
            raise ValueError(f"protective token {token.word!r} has a positive weight")
        if token.type != "protective" and token.weight < 0:
            raise ValueError(f"{token.type} token {token.word!r} has a negative weight")

        match = whole_word(token.word).search(text, cursor)
        if match is None:
            raise ValueError(
                f"token {index} ({token.word!r}) does not occur in the message as a whole "
                "word after the previous token; explanations must be in reading order"
            )
        cursor = match.end()
        checked.append(token.model_copy(update={"weight": _quantise(token.weight)}))
    return checked


def _quantise(value: float) -> float:
    return round(value, PRECISION)


def _quantised_scores(scores: Mapping[Any, float] | None) -> dict[str, float] | None:
    if scores is None:
        return None
    return {str(label): _quantise(score) for label, score in scores.items()}


def _describe(exc: BaseException) -> str:
    message = str(exc).strip()
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__
