"""Analysis: running the models, and reading what they said.

Three routes, under the two prefixes analysis lives under:

* ``POST /messages/{id}:analyze`` — analyse one turn;
* ``POST /sessions/{id}:analyze`` — re-analyse a conversation, in bounded batches;
* ``GET /messages/{id}/predictions`` — every analysis of one turn, across models.

The latest analysis of each turn also rides along on the transcript
(``GET /sessions/{id}/messages``), so the analysis workspace in M5 needs no
second request per slice.

Every failure is a Problem Detail. The ones this module adds:
``MESSAGE_NOT_ANALYSABLE`` (422, a COUNSELOR or SYSTEM turn),
``ANALYSIS_IN_PROGRESS`` and ``ANALYSIS_ABANDONED`` (409), and
``AI_PROVIDER_ERROR`` (502, after the failed attempt has been recorded).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import (
    AnalysisServiceDep,
    CurrentUserDep,
    Pagination,
    RequestCtx,
    require_permission,
)
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.analysis import PredictionRead, SessionAnalysisResult
from app.schemas.common import Page, ProblemDetail
from app.services.analysis_service import DEFAULT_SESSION_BATCH, MAX_SESSION_BATCH

#: A turn addressed directly.
message_router = APIRouter(prefix="/messages", tags=["analysis"])

#: A conversation as a whole.
session_router = APIRouter(prefix="/sessions", tags=["analysis"])

RequireAnalysisRun = Annotated[User, Depends(require_permission(Permission.ANALYSIS_RUN))]

_ANALYSE_ERRORS: dict[int | str, dict[str, object]] = {
    403: {"model": ProblemDetail, "description": "NOT_RESOURCE_OWNER or PERMISSION_DENIED"},
    404: {"model": ProblemDetail, "description": "No such message, or not yours to read"},
    409: {"model": ProblemDetail, "description": "ANALYSIS_IN_PROGRESS or ANALYSIS_ABANDONED"},
    502: {
        "model": ProblemDetail,
        "description": "AI_PROVIDER_ERROR — the attempt is recorded as a FAILED prediction",
    },
}


@message_router.post(
    "/{message_id}:analyze",
    response_model=PredictionRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": PredictionRead,
            "description": "The current models had already analysed this turn; nothing was run",
        },
        422: {"model": ProblemDetail, "description": "MESSAGE_NOT_ANALYSABLE — not a SUBJECT turn"},
        **_ANALYSE_ERRORS,
    },
    summary="Analyse a message",
    description=(
        "Runs distress, emotion and explainability over one SUBJECT turn and "
        "records the result as an immutable prediction bound to the three model "
        "versions that produced it. If those models have already analysed the "
        "turn, the existing prediction is returned with 200 and nothing runs; a "
        "failed earlier attempt is retried. Allowed on a closed conversation — "
        "analysing does not change the transcript."
    ),
)
async def analyse_message(
    message_id: uuid.UUID,
    service: AnalysisServiceDep,
    context: RequestCtx,
    response: Response,
    actor: RequireAnalysisRun,
) -> PredictionRead:
    outcome = await service.analyse_message(message_id, actor, context)
    if not outcome.created:
        response.status_code = status.HTTP_200_OK
    return outcome.prediction


@message_router.get(
    "/{message_id}/predictions",
    response_model=Page[PredictionRead],
    responses={404: {"model": ProblemDetail, "description": "No such message, or not yours"}},
    summary="Prediction history",
    description=(
        "Every analysis of one turn, newest first, across every model version — "
        "completed and failed alike. Predictions are never rewritten, so this is "
        "the full record of what each model said."
    ),
)
async def list_predictions(
    message_id: uuid.UUID,
    service: AnalysisServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
) -> Page[PredictionRead]:
    return await service.history(message_id, actor, params)


@session_router.post(
    "/{session_id}:analyze",
    response_model=SessionAnalysisResult,
    responses=_ANALYSE_ERRORS,
    summary="Re-analyse a conversation",
    description=(
        "Analyses up to `limit` SUBJECT turns that the current models have not, "
        "in reading order, and reports progress. Call again while "
        "`progress.awaiting` is above zero. Turns already analysed are skipped, "
        "so a repeated call is always safe. A provider failure on one turn is "
        "recorded and reported in `outcomes` without stopping the batch. "
        "The batch is also bounded by time: after the first turn, a turn starts "
        "only while the turns so far suggest it will finish inside the server's "
        "batch budget (8 s by default), so `attempted` may be smaller than "
        "`limit` even when turns are still awaiting."
    ),
)
async def analyse_session(
    session_id: uuid.UUID,
    service: AnalysisServiceDep,
    context: RequestCtx,
    actor: RequireAnalysisRun,
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_SESSION_BATCH,
            description="Most turns to analyse in this request",
        ),
    ] = DEFAULT_SESSION_BATCH,
) -> SessionAnalysisResult:
    return await service.analyse_session(session_id, actor, context, limit=limit)
