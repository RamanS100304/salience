"""What a provider says about its own models, for the Model Information page (M9).

A provider may describe the models it runs: the cut-offs that turn a score into
a label, what each emotion means, and what the models are known to get wrong.
The page shows this description and nothing it does not contain, so it stays
true when the models are retrained (ADR-080). A provider with nothing to say,
such as the mock, offers no description, and the page says so.

Like ``contracts.py``, this module is provider-neutral: it names no provider and
imports nothing but Pydantic, typing and ``labels.py``. The ``bert`` provider
builds one from its model card and the notes file beside it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai.labels import EMOTIONS, Emotion

#: Whether the plain-language notes beside a model card were written for the
#: models running now. ``current``: they were, and are shown. ``stale``: they
#: name other weights or another card, so they are withheld rather than shown
#: as if they described these models. ``absent``: there are none.
NotesStatus = Literal["current", "stale", "absent"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelSummary(_Frozen):
    """One model, as a reader is told about it."""

    name: str | None = Field(
        default=None,
        max_length=80,
        description="A short name, e.g. 'Risk model v3'. Null when the notes are not current",
    )
    does: str | None = Field(
        default=None,
        max_length=400,
        description="What the model does, in one or two plain sentences",
    )


class RiskBand(_Frozen):
    """One of the two lines a risk score is compared against. Low is below both."""

    level: Literal["High", "Medium"]
    cutoff: float = Field(gt=0.0, lt=1.0, description="A score at or above this is rated `level`")
    catches: float | None = Field(
        default=None,
        gt=0.0,
        le=1.0,
        description=(
            "The share of at-risk messages that scored at or above this line when it was "
            "chosen. Null when the notes are not current"
        ),
    )


class EmotionDescription(_Frozen):
    """One of the eight emotions (ADR-015): its line, and what it means."""

    emotion: Emotion
    cutoff: float = Field(gt=0.0, lt=1.0, description="Shown when its score is at or above this")
    meaning: str | None = Field(default=None, max_length=200)


class ModelDescription(_Frozen):
    """Everything the Model Information page may say about the running models."""

    risk_model: ModelSummary
    emotion_model: ModelSummary
    risk_bands: tuple[RiskBand, RiskBand] = Field(description="High first, then Medium")
    catches_measured_on: str | None = Field(
        default=None,
        max_length=200,
        description="Where `catches` was measured, e.g. 'posts held back from training'",
    )
    cutoffs_reason: str | None = Field(
        default=None,
        max_length=600,
        description="Why the risk lines sit where they do, in plain words",
    )
    emotions: tuple[EmotionDescription, ...] = Field(description="All eight, in ADR-015's order")
    second_emotion: bool = Field(
        description="Whether a second emotion is shown beside the first as 'Also present'"
    )
    limitations: tuple[str, ...] = Field(description="What the models are known to get wrong")
    notes: NotesStatus

    @model_validator(mode="after")
    def _complete(self) -> ModelDescription:
        if tuple(band.level for band in self.risk_bands) != ("High", "Medium"):
            raise ValueError("risk_bands must be High, then Medium")
        if self.risk_bands[1].cutoff >= self.risk_bands[0].cutoff:
            raise ValueError("the Medium line must be below the High line")
        if tuple(item.emotion for item in self.emotions) != EMOTIONS:
            raise ValueError("emotions must list all eight, in ADR-015's order")
        return self
