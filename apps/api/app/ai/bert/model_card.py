"""The model card: the decision rules that turn model scores into labels.

``model_card_v5.json`` travels with the weights. It holds the risk cut-offs
(chosen on the validation set before testing: High at 90% recall, Medium at
97%) and one cut-off per emotion (the F1-best threshold on GoEmotions
validation). Reading them from the card, not from code, means a re-tuned
release ships as files and the component versions change with it, because
each version embeds a digest of the card.

The card's label order is checked against ADR-015's vocabulary. The emotion
head's eight outputs carry no names (``LABEL_0`` … ``LABEL_7``), so this list
is the only thing that says output 0 is Despair. A card in a different order
would silently report every emotion as another one; it is refused instead.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.ai.labels import EMOTIONS, Emotion


class RiskCutoffs(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)

    high: float = Field(alias="High", gt=0.0, lt=1.0)
    medium: float = Field(alias="Medium", gt=0.0, lt=1.0)

    @model_validator(mode="after")
    def _ordered(self) -> RiskCutoffs:
        if self.medium >= self.high:
            raise ValueError("the Medium cut-off must be below the High cut-off")
        return self


class ModelCard(BaseModel):
    """The parts of the card the provider depends on. Other keys are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    risk_cutoffs: RiskCutoffs
    emotion_cutoffs: dict[Emotion, float]
    labels: tuple[Emotion, ...]
    #: Shown on the Model Information page when there are no current notes
    #: (``model_info.py``). Decide nothing, so a card without them still loads.
    known_limitations: tuple[str, ...] = ()
    despair_definition: str | None = None

    @model_validator(mode="after")
    def _matches_the_vocabulary(self) -> ModelCard:
        if self.labels != EMOTIONS:
            raise ValueError(
                f"the card's label order {list(self.labels)} is not ADR-015's "
                f"{list(EMOTIONS)}; output i of the emotion head would be misnamed"
            )
        missing = set(EMOTIONS) - set(self.emotion_cutoffs)
        if missing:
            raise ValueError(f"the card has no emotion cut-off for {sorted(missing)}")
        for label, cutoff in self.emotion_cutoffs.items():
            if not 0.0 < cutoff < 1.0:
                raise ValueError(f"the {label} cut-off {cutoff} is not between 0 and 1")
        return self

    def emotion_cutoff_vector(self) -> tuple[float, ...]:
        """Cut-offs in the head's output order."""
        return tuple(self.emotion_cutoffs[label] for label in EMOTIONS)


class ModelCardError(ValueError):
    """The model card is missing, unreadable or inconsistent."""


def load_model_card(path: Path) -> tuple[ModelCard, str]:
    """Parse and check the card. Returns it with a SHA-256 digest of its bytes."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ModelCardError(f"cannot read the model card at {path}: {exc}") from exc
    try:
        card = ModelCard.model_validate_json(raw)
    except ValidationError as exc:
        raise ModelCardError(f"the model card at {path} is invalid: {exc}") from exc
    return card, hashlib.sha256(raw).hexdigest()
