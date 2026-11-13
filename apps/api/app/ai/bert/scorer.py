"""What the three components need from the models: raw scores for a batch of texts.

The components (``components.py``) hold every decision rule — the cut-offs,
the confidence, which words to highlight. They talk to the models only through
this Protocol, so the rules are unit-tested with a scripted scorer and no
PyTorch, and ``runtime.py`` contains nothing but loading and forward passes.

Scores are **logits**, not probabilities. The occlusion explainer compares a
text with and without each word, and near a probability of 1 every difference
rounds to nothing; in log-odds a word that moves the odds tenfold moves the
score by 2.3 whether the starting probability was 0.5 or 0.999.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class WeightsIdentity:
    """Which weights a scorer loaded: the folder name and a digest of the file."""

    label: str
    sha256: str


class Scorer(Protocol):
    #: Identities of the loaded risk and emotion weights, for component versions.
    risk_weights: WeightsIdentity
    emotion_weights: WeightsIdentity
    #: Tokens the explainer puts in a word's place, as text the tokenizer reads
    #: as one special token each (BERT's ``[MASK]`` and ``[UNK]``).
    placeholders: tuple[str, ...]

    def risk_logits(self, texts: Sequence[str]) -> list[float]:
        """Log-odds that each text's writer is at risk (logit[1] - logit[0])."""
        ...

    def emotion_logits(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        """Per text, one independent logit per emotion, in ADR-015 order."""
        ...


def sigmoid(value: float) -> float:
    """Numerically stable logistic function."""
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp = math.exp(value)
    return exp / (1.0 + exp)
