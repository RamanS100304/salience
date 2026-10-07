"""Analytics (M6, architecture §9).

Three reads, each one statement (ADR-054):

* ``GET /analytics/overview`` — the dashboard, over everything the caller may
  read.
* ``GET /analytics/persons/{id}`` — one subject over time, with one row per
  conversation.
* ``GET /analytics/sessions/{id}`` — one conversation, whole, with its summary.

Every role may call them. What each sees is its read scope: an Admin or a
Reviewer every subject, a Researcher their own (ADR-025). A subject or
conversation outside it answers the same 404 as one that does not exist.

§5.2's ``/analytics/trends`` and ``/analytics/distribution`` are not separate
endpoints: the overview and the subject read carry both, at the granularity
asked for (ADR-054). The codes this module adds, all 422: ``INVALID_TIMEZONE``,
``INVALID_DATE_RANGE``, ``DATE_RANGE_TOO_LONG``.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import AnalyticsServiceDep, CurrentUserDep
from app.core.enums import Granularity
from app.schemas.analytics import AnalyticsOverview, PersonAnalytics, SessionAnalytics
from app.schemas.common import ProblemDetail
from app.services.analytics_range import RangeRequest

router = APIRouter(prefix="/analytics", tags=["analytics"])

_RANGE_ERRORS: dict[int | str, dict[str, object]] = {
    422: {
        "model": ProblemDetail,
        "description": "INVALID_TIMEZONE, INVALID_DATE_RANGE or DATE_RANGE_TOO_LONG",
    }
}


def range_request(
    start_date: Annotated[
        date | None,
        Query(
            alias="from",
            description="First local day, inclusive. Default: 29 days before `to`",
        ),
    ] = None,
    end_date: Annotated[
        date | None,
        Query(alias="to", description="Last local day, inclusive. Default: today in `tz`"),
    ] = None,
    tz: Annotated[
        str | None,
        Query(
            max_length=64,
            description="IANA zone the days are drawn in. Default: the caller's settings",
            examples=["Asia/Kolkata"],
        ),
    ] = None,
    granularity: Annotated[
        Granularity | None,
        Query(description="Trend buckets. Default: day up to 31 days, week up to 183, else month"),
    ] = None,
) -> RangeRequest:
    return RangeRequest(
        start_date=start_date, end_date=end_date, timezone=tz, granularity=granularity
    )


Range = Annotated[RangeRequest, Depends(range_request)]


@router.get(
    "/overview",
    response_model=AnalyticsOverview,
    responses=_RANGE_ERRORS,
    summary="The dashboard",
    description=(
        "Headline figures, the risk and emotion distributions, the trend, daily "
        "activity, the risk transition matrix and the recent and high-risk "
        "conversations, over every subject the caller may read, in one read."
    ),
)
async def overview(
    service: AnalyticsServiceDep, actor: CurrentUserDep, window: Range
) -> AnalyticsOverview:
    return await service.overview(window, actor)


@router.get(
    "/persons/{person_id}",
    response_model=PersonAnalytics,
    responses={
        **_RANGE_ERRORS,
        404: {"model": ProblemDetail, "description": "No such subject, or not yours to read"},
    },
    summary="One subject over time",
    description="The overview's figures for one subject, and one row per conversation.",
)
async def person_analytics(
    person_id: uuid.UUID, service: AnalyticsServiceDep, actor: CurrentUserDep, window: Range
) -> PersonAnalytics:
    return await service.person(person_id, window, actor)


@router.get(
    "/sessions/{session_id}",
    response_model=SessionAnalytics,
    responses={
        404: {"model": ProblemDetail, "description": "No such conversation, or not yours to read"}
    },
    summary="One conversation",
    description=(
        "Every figure for one conversation, whole — no date range applies — with "
        "its risk by turn and a summary composed from the figures."
    ),
)
async def session_analytics(
    session_id: uuid.UUID, service: AnalyticsServiceDep, actor: CurrentUserDep
) -> SessionAnalytics:
    return await service.session(session_id, actor)
