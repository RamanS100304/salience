"""The notes beside the model card: what the Model Information page says in words.

The card (``model_card.py``) holds what decides a label: cut-offs and label
order. ``model_info_v5.json`` holds what a clinician should be told about it:
a short name for each model, what it does, how many at-risk messages each risk
line caught when it was chosen, what each emotion means, and what the models
are known to get wrong. Keeping the words out of the card means a wording fix
changes no model version, so nothing has to be analysed again (ADR-080).

**The notes name the files they describe.** ``describes`` holds the SHA-256 (or
at least its first ten characters) of both ``model.safetensors`` files and of
the card. When any of them differs, the models were retrained or the card was
changed since the notes were written, so the notes are withheld (``stale``)
and the page shows only what the card itself says. Figures written for one
model are never shown under another.

A missing notes file is allowed (``absent``). A notes file that is present but
invalid stops the process at startup, like an invalid card: it was put there on
purpose, and a mistake in it should be found when the server starts, not seen
as a half-empty page during a demonstration.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from app.ai.bert.model_card import ModelCard
from app.ai.description import (
    EmotionDescription,
    ModelDescription,
    ModelSummary,
    NotesStatus,
    RiskBand,
)
from app.ai.labels import EMOTIONS, Emotion

_SHA_PREFIX = r"^[0-9a-f]{10,64}$"

Meaning = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Limitation = Annotated[str, StringConstraints(min_length=1, max_length=300)]


class _Strict(BaseModel):
    # ``forbid``: a misspelt key is an error at startup, not a silently empty section.
    model_config = ConfigDict(frozen=True, extra="forbid")


class Describes(_Strict):
    """Which files the notes were written for, by SHA-256 or a prefix of it."""

    risk_weights_sha256: str = Field(pattern=_SHA_PREFIX)
    emotion_weights_sha256: str = Field(pattern=_SHA_PREFIX)
    model_card_sha256: str = Field(pattern=_SHA_PREFIX)


class ModelNote(_Strict):
    name: str = Field(min_length=1, max_length=80)
    does: str = Field(min_length=1, max_length=400)


class ModelNotes(_Strict):
    """The parsed notes file."""

    describes: Describes
    risk_model: ModelNote
    emotion_model: ModelNote
    risk_cutoffs_catch: dict[Literal["High", "Medium"], float]
    catches_measured_on: str = Field(min_length=1, max_length=200)
    cutoffs_reason: str = Field(min_length=1, max_length=600)
    emotion_meanings: dict[Emotion, Meaning]
    limitations: tuple[Limitation, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _complete(self) -> ModelNotes:
        if set(self.risk_cutoffs_catch) != {"High", "Medium"}:
            raise ValueError("risk_cutoffs_catch needs exactly High and Medium")
        for level, share in self.risk_cutoffs_catch.items():
            if not 0.0 < share <= 1.0:
                raise ValueError(f"the share caught at {level} must be above 0 and at most 1")
        if self.risk_cutoffs_catch["Medium"] < self.risk_cutoffs_catch["High"]:
            raise ValueError("the lower Medium line cannot catch fewer messages than High")
        missing = set(EMOTIONS) - set(self.emotion_meanings)
        if missing:
            raise ValueError(f"emotion_meanings has no meaning for {sorted(missing)}")
        return self

    def describes_files(self, *, risk_sha: str, emotion_sha: str, card_sha: str) -> bool:
        """Whether these notes were written for exactly these weights and card."""
        return (
            risk_sha.lower().startswith(self.describes.risk_weights_sha256)
            and emotion_sha.lower().startswith(self.describes.emotion_weights_sha256)
            and card_sha.lower().startswith(self.describes.model_card_sha256)
        )


class ModelNotesError(ValueError):
    """The notes file is present but unreadable or invalid."""


def load_model_notes(path: Path) -> ModelNotes | None:
    """Parse the notes, or ``None`` when there is no file."""
    if not path.exists():
        return None
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ModelNotesError(f"cannot read the model notes at {path}: {exc}") from exc
    try:
        return ModelNotes.model_validate_json(raw)
    except ValidationError as exc:
        raise ModelNotesError(f"the model notes at {path} are invalid: {exc}") from exc


def describe_models(
    card: ModelCard,
    notes: ModelNotes | None,
    *,
    risk_sha: str,
    emotion_sha: str,
    card_sha: str,
) -> ModelDescription:
    """What the page may say: the card always, the notes only when they are current."""
    status: NotesStatus
    if notes is None:
        status = "absent"
    elif notes.describes_files(risk_sha=risk_sha, emotion_sha=emotion_sha, card_sha=card_sha):
        status = "current"
    else:
        status = "stale"
    current = notes if status == "current" else None

    def meaning(label: Emotion) -> str | None:
        if current is not None:
            return current.emotion_meanings[label]
        return card.despair_definition if label == "Despair" else None

    return ModelDescription(
        risk_model=ModelSummary(
            name=current.risk_model.name if current else None,
            does=current.risk_model.does if current else None,
        ),
        emotion_model=ModelSummary(
            name=current.emotion_model.name if current else None,
            does=current.emotion_model.does if current else None,
        ),
        risk_bands=(
            RiskBand(
                level="High",
                cutoff=card.risk_cutoffs.high,
                catches=current.risk_cutoffs_catch["High"] if current else None,
            ),
            RiskBand(
                level="Medium",
                cutoff=card.risk_cutoffs.medium,
                catches=current.risk_cutoffs_catch["Medium"] if current else None,
            ),
        ),
        catches_measured_on=current.catches_measured_on if current else None,
        cutoffs_reason=current.cutoffs_reason if current else None,
        emotions=tuple(
            EmotionDescription(
                emotion=label, cutoff=card.emotion_cutoffs[label], meaning=meaning(label)
            )
            for label in EMOTIONS
        ),
        # The emotion component offers the next label above its own line (ADR-079).
        second_emotion=True,
        # Current notes carry the full list, in plain words; otherwise the card's own.
        limitations=current.limitations if current else card.known_limitations,
        notes=status,
    )
