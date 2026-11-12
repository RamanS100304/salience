"""Search (M8, ADR-076).

Three reads, each one statement after the caller is loaded:

* ``GET /search`` — the command palette: a few people, conversations and
  messages matching what was typed, and how many messages matched in all.
* ``GET /search/messages`` — the search page: messages matching words and
  facets, a page at a time, the total in the same statement.
* ``GET /search/facets`` — the values the page offers for its reviewer and tag
  facets: who has written notes, and which tags are on, what the caller can
  read.

Every role may call them, and each finds only what it may read (ADR-025). The
words are read the way a search box is (``websearch_to_tsquery``): words,
"quoted phrases", ``or`` and ``-excluded``, stemmed in English. Three
characters or more also match inside words.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.ai.labels import Emotion, RiskLevel
from app.api.deps import CurrentUserDep, Pagination, SearchServiceDep
from app.core.constants import SEARCH_QUERY_MAX_CHARS
from app.core.enums import ReviewState, SearchSort
from app.schemas.common import ProblemDetail
from app.schemas.search import MessageSearchResults, QuickSearch, SearchFacets
from app.services.search_service import MessageSearchRequest

router = APIRouter(prefix="/search", tags=["search"])


def message_search_request(
    q: Annotated[
        str | None,
        Query(
            max_length=SEARCH_QUERY_MAX_CHARS,
            description="Words to find. Quoted phrases, `or` and `-word` work as in a search "
            "engine; three characters or more also match inside words",
        ),
    ] = None,
    risk: Annotated[
        list[RiskLevel] | None, Query(description="Latest rating; repeat for several")
    ] = None,
    emotion: Annotated[
        list[Emotion] | None, Query(description="Latest emotion; repeat for several")
    ] = None,
    uncertain: Annotated[
        bool,
        Query(description="Only ratings below the caller's high-risk threshold (ADR-063)"),
    ] = False,
    review: Annotated[
        ReviewState | None,
        Query(
            description="`awaiting`: high risk with no reviewer note; `reviewed`: any message "
            "with a reviewer note"
        ),
    ] = None,
    author: Annotated[
        list[uuid.UUID] | None,
        Query(description="Messages with a live reviewer note by any of these users"),
    ] = None,
    tag: Annotated[
        list[str] | None, Query(description="Messages carrying a tag of any of these names")
    ] = None,
    start_date: Annotated[
        date | None, Query(alias="from", description="First local day, inclusive")
    ] = None,
    end_date: Annotated[
        date | None, Query(alias="to", description="Last local day, inclusive")
    ] = None,
    tz: Annotated[
        str | None,
        Query(
            max_length=64,
            description="IANA zone the days are drawn in. Default: the caller's settings",
            examples=["Asia/Kolkata"],
        ),
    ] = None,
    sort: Annotated[
        SearchSort | None,
        Query(description="Default: `relevance` when words are given, else `newest`"),
    ] = None,
) -> MessageSearchRequest:
    return MessageSearchRequest(
        q=q,
        risk=tuple(risk or ()),
        emotion=tuple(emotion or ()),
        uncertain=uncertain,
        review=review,
        authors=tuple(author or ()),
        tags=tuple(tag or ()),
        start_date=start_date,
        end_date=end_date,
        timezone=tz,
        sort=sort,
    )


SearchRequest = Annotated[MessageSearchRequest, Depends(message_search_request)]


@router.get(
    "",
    response_model=QuickSearch,
    responses={422: {"model": ProblemDetail, "description": "VALIDATION_FAILED: blank text"}},
    summary="Quick search",
    description=(
        "People whose code or description contains the text, conversations whose title "
        "does, and the most relevant messages, a few of each, with the number of "
        "messages that matched."
    ),
)
async def quick_search(
    service: SearchServiceDep,
    actor: CurrentUserDep,
    q: Annotated[str, Query(min_length=1, max_length=SEARCH_QUERY_MAX_CHARS)],
) -> QuickSearch:
    return await service.quick(q, actor)


@router.get(
    "/messages",
    response_model=MessageSearchResults,
    responses={
        422: {
            "model": ProblemDetail,
            "description": "INVALID_TIMEZONE, INVALID_DATE_RANGE or SEARCH_TOO_MANY_VALUES",
        }
    },
    summary="Search messages",
    description=(
        "Messages matching the words and every facet given — the values within one "
        "facet are alternatives — with each one's latest analysis, note count and tags, "
        "and the text around its first match."
    ),
)
async def search_messages(
    service: SearchServiceDep,
    actor: CurrentUserDep,
    params: Pagination,
    request: SearchRequest,
) -> MessageSearchResults:
    return await service.messages(request, params, actor)


@router.get(
    "/facets",
    response_model=SearchFacets,
    summary="Facet values",
    description=(
        "Everyone who has written a live reviewer note, and every tag name in use, on the "
        "messages the caller can read, with how many messages each covers."
    ),
)
async def search_facets(service: SearchServiceDep, actor: CurrentUserDep) -> SearchFacets:
    return await service.facets(actor)
