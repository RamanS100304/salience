"""Search's use cases (M8, ADR-076).

The repository finds; this layer decides what a search *is*: the caller's read
scope (``ConversationAccessPolicy``), whose threshold makes a rating uncertain
or a High high risk (ADR-056, ADR-063), which local days a date range covers
and in which zone (ADR-055), how a sort applies when nothing was typed, and
what part of each message a result shows.

**What "uncertain" and "awaiting review" mean here is what they mean on every
other page**: a rating below the reader's threshold, and a High at or above it
with no live reviewer note (ADR-062). So a message the dashboard counts as
awaiting review is exactly one this search finds as awaiting review.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import TypeVar, cast
from zoneinfo import ZoneInfo

from app.ai.labels import Emotion, RiskLevel
from app.core.constants import (
    SEARCH_FACET_MAX_VALUES,
    SEARCH_PARTIAL_MIN_CHARS,
    SEARCH_QUICK_LIMIT,
    SEARCH_SNIPPET_CHARS,
)
from app.core.enums import ReviewState, SearchSort, Speaker, TagColor
from app.core.exceptions import ValidationFailedError
from app.core.pagination import PageMeta, PageParams
from app.models.tag import MAX_TAG_NAME_LENGTH
from app.models.user import User
from app.models.user_settings import DEFAULT_HIGH_RISK_THRESHOLD
from app.repositories.protocols import (
    MessageHitRow,
    MessageSearchCriteria,
    SearchRepositoryProtocol,
)
from app.schemas.search import (
    AppliedSearch,
    ConversationHit,
    MessageHit,
    MessageSearchResults,
    NoteAuthorFacet,
    PersonHit,
    QuickSearch,
    SearchAnalysis,
    SearchFacets,
    SearchTag,
    SnippetPart,
    TagFacet,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.analytics_range import resolve_zone
from app.services.search_snippet import build_snippet

_FALLBACK_ZONE = "UTC"
ValueT = TypeVar("ValueT")


@dataclass(frozen=True, slots=True)
class MessageSearchRequest:
    """What the caller asked for. Every field may be empty."""

    q: str | None = None
    risk: Sequence[RiskLevel] = field(default_factory=tuple)
    emotion: Sequence[Emotion] = field(default_factory=tuple)
    uncertain: bool = False
    review: ReviewState | None = None
    authors: Sequence[uuid.UUID] = field(default_factory=tuple)
    tags: Sequence[str] = field(default_factory=tuple)
    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None
    sort: SearchSort | None = None


def _threshold(user: User) -> Decimal:
    settings = getattr(user, "settings", None)
    value = settings.high_risk_threshold if settings is not None else DEFAULT_HIGH_RISK_THRESHOLD
    return Decimal(str(value))


def _zone(user: User) -> str:
    settings = getattr(user, "settings", None)
    return settings.timezone if settings is not None else _FALLBACK_ZONE


def normalise_text(value: str | None) -> str | None:
    """The words as searched: runs of whitespace made one space, ends trimmed."""
    if value is None:
        return None
    words = " ".join(value.split())
    return words or None


def matches_inside_words(words: str | None) -> bool:
    """Whether ``words`` may also match inside words (the trigram fallback, ADR-076).

    Only plain text of three characters or more: a quoted phrase, an ``or`` or
    a ``-word`` is search syntax, and matching it as a literal fragment would
    find "sleep -pills" by the very word it excludes.
    """
    if words is None or len(words) < SEARCH_PARTIAL_MIN_CHARS or '"' in words:
        return False
    return not any(token.startswith("-") or token.casefold() == "or" for token in words.split())


def _distinct(values: Iterable[ValueT], *, field_name: str) -> tuple[ValueT, ...]:
    """The values once each, in the order given, and not too many of them."""
    seen: dict[ValueT, None] = dict.fromkeys(values)
    if len(seen) > SEARCH_FACET_MAX_VALUES:
        raise ValidationFailedError(
            f"A search may name at most {SEARCH_FACET_MAX_VALUES} values for {field_name}.",
            code="SEARCH_TOO_MANY_VALUES",
            errors=[
                {"field": f"query.{field_name}", "message": f"At most {SEARCH_FACET_MAX_VALUES}"}
            ],
        )
    return tuple(seen)


def _tags(values: Iterable[str]) -> tuple[str, ...]:
    """Tag names as a tag is named: trimmed, case kept, 1 to 40 characters (ADR-045)."""
    names: list[str] = []
    for value in values:
        name = value.strip()
        if not 1 <= len(name) <= MAX_TAG_NAME_LENGTH:
            raise ValidationFailedError(
                f"A tag name is 1 to {MAX_TAG_NAME_LENGTH} characters.",
                errors=[{"field": "query.tag", "message": "Not a tag name"}],
            )
        if name.casefold() not in {existing.casefold() for existing in names}:
            names.append(name)
    return _distinct(names, field_name="tag")


def _instants(
    start_date: date | None, end_date: date | None, zone_name: str
) -> tuple[datetime | None, datetime | None]:
    """Local days, both inclusive, as UTC instants, the end exclusive (ADR-055)."""
    if start_date is not None and end_date is not None and end_date < start_date:
        raise ValidationFailedError(
            "The range ends before it starts.",
            code="INVALID_DATE_RANGE",
            errors=[{"field": "query.to", "message": "`to` must be on or after `from`"}],
        )
    zone = ZoneInfo(zone_name)
    start = (
        datetime.combine(start_date, time.min, tzinfo=zone).astimezone(UTC)
        if start_date is not None
        else None
    )
    end = (
        datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
        if end_date is not None
        else None
    )
    return start, end


def _snippet(row: MessageHitRow, fragment: str | None) -> list[SnippetPart]:
    return [
        SnippetPart(text=span.text, match=span.match)
        for span in build_snippet(row.headline, fragment=fragment, width=SEARCH_SNIPPET_CHARS)
    ]


def _hit(row: MessageHitRow, fragment: str | None) -> MessageHit:
    analysis = (
        SearchAnalysis(
            risk_level=cast(RiskLevel, row.risk_level),
            risk_confidence=float(row.risk_confidence or 0),
            primary_emotion=cast(Emotion, row.primary_emotion),
            emotion_confidence=float(row.emotion_confidence or 0),
        )
        if row.risk_level is not None
        else None
    )
    return MessageHit(
        message_id=row.message_id,
        session_id=row.session_id,
        person_id=row.person_id,
        person_code=row.person_code,
        session_title=row.session_title,
        sequence_no=row.sequence_no,
        speaker=Speaker(row.speaker),
        sent_at=row.sent_at,
        snippet=_snippet(row, fragment),
        analysis=analysis,
        note_count=row.note_count,
        tags=[SearchTag(name=tag.name, color=TagColor(tag.color)) for tag in row.tags],
    )


class SearchService:
    def __init__(self, search: SearchRepositoryProtocol) -> None:
        self._search = search

    def _criteria(
        self, request: MessageSearchRequest, actor: User
    ) -> tuple[MessageSearchCriteria, AppliedSearch]:
        words = normalise_text(request.q)
        zone = resolve_zone(request.timezone, _zone(actor))
        start, end = _instants(request.start_date, request.end_date, zone)
        sort = request.sort or (SearchSort.RELEVANCE if words else SearchSort.NEWEST)
        if words is None and sort is SearchSort.RELEVANCE:
            sort = SearchSort.NEWEST
        risk = _distinct(request.risk, field_name="risk")
        emotion = _distinct(request.emotion, field_name="emotion")
        authors = _distinct(request.authors, field_name="author")
        tags = _tags(request.tags)
        criteria = MessageSearchCriteria(
            owner_id=ConversationAccessPolicy.read_scope(actor),
            caller_id=actor.id,
            text=words,
            partial=matches_inside_words(words),
            risk=risk,
            emotion=emotion,
            uncertain=request.uncertain,
            review=request.review,
            authors=authors,
            tags=tags,
            start=start,
            end=end,
            threshold=_threshold(actor),
            sort=sort,
        )
        applied = AppliedSearch(
            q=words,
            risk=list(risk),
            emotion=list(emotion),
            uncertain=request.uncertain,
            review=request.review,
            author=list(authors),
            tag=list(tags),
            start_date=request.start_date,
            end_date=request.end_date,
            timezone=zone,
            sort=sort,
        )
        return criteria, applied

    async def messages(
        self, request: MessageSearchRequest, params: PageParams, actor: User
    ) -> MessageSearchResults:
        criteria, applied = self._criteria(request, actor)
        rows, total = await self._search.messages(
            criteria, offset=params.offset, limit=params.limit
        )
        fragment = criteria.text if criteria.partial else None
        return MessageSearchResults(
            items=[_hit(row, fragment) for row in rows],
            meta=PageMeta.build(params=params, total_items=total),
            search=applied,
            high_risk_threshold=float(criteria.threshold),
        )

    async def quick(self, q: str, actor: User) -> QuickSearch:
        words = normalise_text(q)
        if words is None:
            raise ValidationFailedError(
                "Type something to search for.",
                errors=[{"field": "query.q", "message": "Must not be blank"}],
            )
        criteria, _ = self._criteria(MessageSearchRequest(q=words), actor)
        rows = await self._search.quick(criteria, limit=SEARCH_QUICK_LIMIT)
        fragment = criteria.text if criteria.partial else None
        return QuickSearch(
            q=words,
            people=[
                PersonHit(id=row.id, code=row.code, description=row.description)
                for row in rows.people
            ],
            conversations=[
                ConversationHit(
                    id=row.id,
                    person_id=row.person_id,
                    person_code=row.person_code,
                    title=row.title,
                    started_at=row.started_at,
                )
                for row in rows.conversations
            ],
            messages=[_hit(row, fragment) for row in rows.messages],
            message_total=rows.message_total,
            high_risk_threshold=float(criteria.threshold),
        )

    async def facets(self, actor: User) -> SearchFacets:
        rows = await self._search.facets(
            owner_id=ConversationAccessPolicy.read_scope(actor), caller_id=actor.id
        )
        return SearchFacets(
            authors=[
                NoteAuthorFacet(
                    id=row.id, full_name=row.full_name, role=row.role, messages=row.messages
                )
                for row in rows.authors
            ],
            tags=[
                TagFacet(name=row.name, color=TagColor(row.color), messages=row.messages)
                for row in rows.tags
            ],
        )
