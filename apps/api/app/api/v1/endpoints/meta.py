"""Platform metadata.

``/meta/vocabulary`` publishes the frozen prediction vocabularies (ADR-015) into
the OpenAPI schema from the very first commit — before any model, prediction, or
chart exists. That is deliberate: it puts the emotion union into the generated
TypeScript contract immediately, so the design system's palette can be keyed to
it exhaustively and a missing colour becomes a compile error rather than a blank
slice in a donut chart six modules from now.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.ai.labels import EMOTIONS, RISK_SCORE, emotion_valence
from app.core.constants import DECISION_SUPPORT_DISCLAIMER
from app.schemas.common import VocabularyResponse

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get(
    "/vocabulary",
    response_model=VocabularyResponse,
    summary="Prediction vocabularies",
    description=(
        "The complete, frozen set of risk levels, emotions, and explainability "
        "token types the platform can produce, with the ordinal risk encoding "
        "used by analytics and the valence grouping used by the design system."
    ),
)
async def vocabulary() -> VocabularyResponse:
    return VocabularyResponse(
        risk_scores=dict(RISK_SCORE),
        emotion_valence={emotion: emotion_valence(emotion) for emotion in EMOTIONS},
        disclaimer=DECISION_SUPPORT_DISCLAIMER,
    )
