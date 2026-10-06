"""Mock ``DistressClassifier``: a lexicon reading reported as a risk level."""

from __future__ import annotations

from typing import Final

from app.ai.contracts import DistressPrediction
from app.ai.mock.lexicon import LEXICON_DIGEST
from app.ai.mock.scoring import read
from app.ai.mock.simulation import MockRuntime

#: Bumped by hand when the scoring rules change; the lexicon digest moves on its own.
SCORING_REVISION: Final[str] = "1.0.0"


class MockDistressClassifier:
    name = "salience-mock-distress"
    version = f"{SCORING_REVISION}+lexicon.{LEXICON_DIGEST}"

    def __init__(self, runtime: MockRuntime) -> None:
        self._runtime = runtime

    def predict(self, text: str) -> DistressPrediction:
        # The whole analysis pays its simulated cost here, once (see simulation.py).
        self._runtime.simulate()
        reading = read(text)
        level = reading.risk_level
        return DistressPrediction(
            risk_level=level,
            risk_confidence=reading.risk_scores[level],
            scores=reading.risk_scores,
        )
