"""Search (M8, ADR-076): the command palette's quick search, the search page's
results and the values its facets offer.

Everything here is under the caller's read scope (ADR-025): a Researcher finds
their own people, conversations and messages; an Admin and a Reviewer find
everyone's. A message carries its latest completed analysis as the transcript
does (ADR-041), so the web app decides "uncertain" the way it does everywhere
else (ADR-063), with the threshold this response names.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.ai.labels import Emotion, RiskLevel
from app.core.enums import ReviewState, SearchSort, Speaker, TagColor
from app.core.pagination import PageMeta
from app.core.permissions import Role


class SnippetPart(BaseModel):
    """A run of a message's text; ``match`` runs are what the search found."""

    text: str
    match: bool


class SearchAnalysis(BaseModel):
    """A message's latest completed analysis."""

    risk_level: RiskLevel
    risk_confidence: float = Field(ge=0.0, le=1.0)
    primary_emotion: Emotion
    emotion_confidence: float = Field(ge=0.0, le=1.0)


class SearchTag(BaseModel):
    """A tag on the message, by name. Two people's tags of one name are one entry."""

    name: str
    color: TagColor


class MessageHit(BaseModel):
    """One message a search found, with where it is and what was said about it."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    session_title: str
    sequence_no: int
    speaker: Speaker
    sent_at: datetime
    snippet: list[SnippetPart] = Field(
        description="The text around the first match, matched words flagged; "
        "the opening of the message when no words were searched for"
    )
    analysis: SearchAnalysis | None = Field(description="Null until the message is analysed")
    note_count: int = Field(ge=0, description="Live reviewer notes on the message")
    tags: list[SearchTag]


class AppliedSearch(BaseModel):
    """What the search was, as the server read it."""

    q: str | None
    risk: list[RiskLevel]
    emotion: list[Emotion]
    uncertain: bool
    review: ReviewState | None
    author: list[uuid.UUID]
    tag: list[str]
    start_date: date | None
    end_date: date | None
    timezone: str = Field(description="The zone the dates are days in (ADR-055)")
    sort: SearchSort = Field(description="`relevance` only when words were searched for")


class MessageSearchResults(BaseModel):
    """A page of messages, the newest or most relevant first."""

    items: list[MessageHit]
    meta: PageMeta
    search: AppliedSearch
    high_risk_threshold: float = Field(
        description="The caller's threshold: a rating below it is uncertain (ADR-063), "
        "and a High at or above it is high risk (ADR-056)"
    )


class PersonHit(BaseModel):
    id: uuid.UUID
    code: str
    description: str | None


class ConversationHit(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    title: str
    started_at: datetime


class QuickSearch(BaseModel):
    """The command palette's results: a few of each kind, and how many messages matched."""

    q: str
    people: list[PersonHit] = Field(description="Code or description matches, closest first")
    conversations: list[ConversationHit] = Field(description="Title matches, the latest first")
    messages: list[MessageHit] = Field(description="The most relevant messages")
    message_total: int = Field(ge=0, description="Every message that matched")
    high_risk_threshold: float


class NoteAuthorFacet(BaseModel):
    """Someone who has written a live reviewer note on a message the caller can read."""

    id: uuid.UUID
    full_name: str
    role: Role
    messages: int = Field(ge=1, description="Readable messages carrying their notes")


class TagFacet(BaseModel):
    """A tag name on a message the caller can read, from anyone's vocabulary."""

    name: str
    color: TagColor = Field(description="The caller's own colour for it, if they have the tag")
    messages: int = Field(ge=1)


class SearchFacets(BaseModel):
    """The values the search page offers for its reviewer and tag facets."""

    authors: list[NoteAuthorFacet] = Field(description="By name")
    tags: list[TagFacet] = Field(description="By name")
