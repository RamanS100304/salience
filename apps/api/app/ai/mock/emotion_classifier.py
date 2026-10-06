"""Mock ``EmotionClassifier``: the lexicon's emotion distribution over the frozen eight."""

from __future__ import annotations

from app.ai.contracts import EmotionPrediction
from app.ai.mock.distress_classifier import SCORING_REVISION
from app.ai.mock.lexicon import LEXICON_DIGEST
from app.ai.mock.scoring import read


class MockEmotionClassifier:
    name = "salience-mock-emotion"
    version = f"{SCORING_REVISION}+lexicon.{LEXICON_DIGEST}"

    def predict(self, text: str) -> EmotionPrediction:
        reading = read(text)
        emotion = reading.emotion
        return EmotionPrediction(
            primary_emotion=emotion,
            emotion_confidence=reading.emotion_scores[emotion],
            scores=reading.emotion_scores,
        )
