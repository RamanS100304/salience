"""Mock ``ExplainabilityService``: lexicon hits reported as word attributions.

Stands in for Captum integrated gradients (or LIME) in Semester 2, and produces
the same kind of output that implementation must: whole words, in reading
order, with a signed weight and a type.

Each occurrence is attributed once:

* a word that moves risk is a ``risk_driver`` (positive weight) or a
  ``protective`` factor (negative weight) — negation can turn one into the other,
  so "not hopeless" is reported as protective;
* otherwise, a word supporting the emotion that was actually predicted is an
  ``emotion_driver``. Words supporting an emotion that lost are omitted: the
  panel explains the prediction that was made, not the ones that were not.

A message long enough to produce more than ``MAX_EXPLANATION_TOKENS`` hits keeps
the strongest ones, still in reading order — the same truncation a 512-token
encoder imposes on MentalBERT.
"""

from __future__ import annotations

from app.ai.contracts import MAX_EXPLANATION_TOKENS, ExplanationToken
from app.ai.labels import Emotion, RiskLevel
from app.ai.mock.distress_classifier import SCORING_REVISION
from app.ai.mock.lexicon import LEXICON_DIGEST
from app.ai.mock.scoring import read


class MockExplainabilityService:
    name = "salience-mock-explainer"
    version = f"{SCORING_REVISION}+lexicon.{LEXICON_DIGEST}"

    def generate(
        self, text: str, *, risk_level: RiskLevel, emotion: Emotion
    ) -> list[ExplanationToken]:
        # ``risk_level`` is the target an attribution method explains; the
        # lexicon's attributions do not depend on it, so it is accepted and
        # deliberately unused here.
        del risk_level
        tokens: list[ExplanationToken] = []
        for hit in read(text).hits:
            if hit.risk > 0:
                token = ExplanationToken(word=hit.surface, weight=hit.risk, type="risk_driver")
            elif hit.risk < 0:
                token = ExplanationToken(word=hit.surface, weight=hit.risk, type="protective")
            elif hit.emotion == emotion and hit.emotion_strength > 0:
                token = ExplanationToken(
                    word=hit.surface, weight=hit.emotion_strength, type="emotion_driver"
                )
            else:
                continue
            tokens.append(token)
        if len(tokens) <= MAX_EXPLANATION_TOKENS:
            return tokens
        strongest = sorted(
            range(len(tokens)), key=lambda index: abs(tokens[index].weight), reverse=True
        )[:MAX_EXPLANATION_TOKENS]
        return [tokens[index] for index in sorted(strongest)]
