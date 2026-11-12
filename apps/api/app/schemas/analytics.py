"""Wire schemas for the analytics engine (architecture §9, M6).

Three reads share one vocabulary: the dashboard's overview, one subject over
time, and one conversation. Every figure is computed over the turns in the
caller's read scope, and every risk figure over analysed turns only — those
with a completed analysis (ADR-053).

Conventions, so a chart never has to guess:

* **Every field is present.** A figure that cannot be computed is ``null``, never
  absent and never ``0``: a mean of no values is unknown, not zero. Counts are
  integers and are ``0`` when nothing matched.
* **Distributions list every label**, in the vocabulary's own order (risk
  High → Low, emotions as ADR-015 declares them), zeros included, so a chart's
  legend and colours are stable from one range to the next.
* **Risk as a number is ``RISK_SCORE``**: Low 1, Medium 2, High 3. A mean of
  1.4 sits between Low and Medium. ``SCORE_TO_RISK`` in ``labels.py`` names
  a whole score; the API never rounds a mean back into a level.
* **A spread is a mean and a sample standard deviation**, because a mean
  confidence without its spread is misleading (§9). ``sd`` is null below two
  values.
* **Dates are local calendar dates** in ``range.timezone``; instants are UTC.
* **Reviewed** means a high-risk turn carries at least one live reviewer note
  (M6 review). Writing a note is how a clinician records that they have read it.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.labels import Emotion, RiskLevel
from app.core.enums import Granularity, SessionChannel, SessionStatus


class AnalyticsRange(BaseModel):
    """The window a read covers, as the server resolved it (ADR-055)."""

    start_date: date = Field(description="First local day in the range, inclusive")
    end_date: date = Field(description="Last local day in the range, inclusive")
    days: int = Field(ge=1, description="Calendar days in the range")
    timezone: str = Field(
        description="IANA zone every day, week and month boundary is drawn in",
        examples=["Asia/Kolkata"],
    )
    granularity: Granularity = Field(description="How the trend buckets the range")
    max_days: int = Field(description="The longest range the server accepts")


class Spread(BaseModel):
    """A mean with its spread."""

    mean: float | None = Field(description="Null when there are no values")
    sd: float | None = Field(description="Sample standard deviation; null below two values")


class TurnReference(BaseModel):
    """A turn named beside a figure, with enough to link to it and quote it."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    session_title: str
    sequence_no: int
    sent_at: datetime
    excerpt: str = Field(description="The turn's opening characters")
    excerpt_truncated: bool = Field(description="Whether the turn continues past the excerpt")
    risk_level: RiskLevel
    risk_confidence: float = Field(ge=0.0, le=1.0)
    primary_emotion: Emotion


class AnalyticsKpis(BaseModel):
    """The headline figures for a scope."""

    people: int = Field(description="Subjects in scope (for one subject or conversation, 1)")
    people_active: int = Field(description="Subjects with at least one turn in the range")
    sessions_active: int = Field(description="Conversations with at least one turn in the range")
    turns: int = Field(description="Every live turn in the range, all speakers")
    subject_turns: int = Field(description="Turns spoken by the subject — the analysable ones")
    analysed: int = Field(description="Subject turns with a completed analysis")
    awaiting: int = Field(description="Subject turns with no completed analysis yet")
    high_risk: int = Field(
        description="Turns rated High with confidence at or above `high_risk_threshold`"
    )
    high_risk_threshold: float = Field(
        ge=0.0, le=1.0, description="The caller's own threshold, from their settings"
    )
    unreviewed_high_risk: int = Field(
        description="High-risk turns that no one has written a reviewer note on yet"
    )
    risk: Spread = Field(description="Ordinal risk: Low 1, Medium 2, High 3")
    confidence: Spread = Field(description="The risk classifier's confidence")
    dominant_emotion: Emotion | None = Field(
        description="The most frequent emotion; ties go to the label ADR-015 lists first"
    )
    highest: TurnReference | None = Field(
        description="The highest risk: highest score, then most confident, then most recent"
    )
    lowest: TurnReference | None = Field(
        description="The lowest risk: lowest score, then most confident, then most recent"
    )


class RiskCount(BaseModel):
    level: RiskLevel
    count: int
    share: float = Field(ge=0.0, le=1.0, description="Of analysed turns; 0 when there are none")


class EmotionCount(BaseModel):
    emotion: Emotion
    count: int
    share: float = Field(ge=0.0, le=1.0, description="Of analysed turns; 0 when there are none")


class TrendPoint(BaseModel):
    """One bucket of the trend. Buckets with no turns are present, with nulls."""

    bucket: date = Field(
        description="The bucket's first local day. The first and last may begin "
        "outside the range when the range does not start on a bucket boundary"
    )
    turns: int
    analysed: int
    high_risk: int
    risk_mean: float | None
    risk_moving_average: float | None = Field(
        description="Mean of this and up to six earlier buckets' means, skipping empty ones"
    )
    risk: list[RiskCount] = Field(description="High, Medium, Low")
    confidence: Spread
    confidence_moving_average: float | None
    emotions: list[EmotionCount] = Field(description="All eight, in ADR-015 order")


class ActivityDay(BaseModel):
    day: date = Field(description="Local calendar day")
    turns: int = Field(description="Live turns sent that day, all speakers")


class RiskTransition(BaseModel):
    """How often one analysed turn's risk was followed by another's (§9)."""

    from_level: RiskLevel
    to_level: RiskLevel
    count: int


class SessionAnalyticsRow(BaseModel):
    """One conversation's figures inside a scope."""

    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    title: str
    status: SessionStatus
    started_at: datetime
    last_activity_at: datetime = Field(description="Its latest turn in the range")
    turns: int = Field(description="Every speaker's turns in the range")
    subject_turns: int = Field(description="Turns spoken by the subject — the analysable ones")
    analysed: int
    high_risk: int
    unreviewed_high_risk: int = Field(description="Its high-risk turns with no reviewer note")
    risk_mean: float | None
    peak_risk: RiskLevel | None = Field(description="The highest level any of its turns was rated")
    dominant_emotion: Emotion | None


RiskDirection = Literal["rising", "steady", "falling"]


class ReviewNote(BaseModel):
    """The latest live reviewer note on a turn, quoted."""

    excerpt: str
    excerpt_truncated: bool
    author_name: str
    created_at: datetime


class FlaggedMessage(BaseModel):
    """A high-risk turn, quoted, with whether anyone has reviewed it."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID
    session_title: str
    sequence_no: int
    sent_at: datetime
    excerpt: str = Field(description="The turn's opening characters")
    excerpt_truncated: bool
    risk_level: RiskLevel
    primary_emotion: Emotion
    note_count: int = Field(description="Live reviewer notes on the turn")
    reviewed: bool = Field(description="Whether it carries at least one reviewer note")
    latest_note: ReviewNote | None


class AttentionItem(BaseModel):
    """A subject with high-risk turns no one has reviewed."""

    person_id: uuid.UUID
    person_code: str
    unreviewed: int = Field(description="Their unreviewed high-risk turns in the range")
    latest: FlaggedMessage = Field(description="The most recent of them")
    direction: RiskDirection | None = Field(
        description="Their latest conversation's highest level against the one before; "
        "null with only one analysed conversation"
    )


class RisingPerson(BaseModel):
    """A subject whose latest conversation peaked higher than the one before (ADR-062)."""

    person_id: uuid.UUID
    person_code: str
    latest_peak: RiskLevel = Field(description="The highest level in their latest conversation")
    previous_peak: RiskLevel = Field(description="The highest level in the one before")


class AnalyticsOverview(BaseModel):
    """The dashboard: everything in the caller's scope, in one read."""

    range: AnalyticsRange
    kpis: AnalyticsKpis
    risk_distribution: list[RiskCount]
    emotion_distribution: list[EmotionCount]
    trend: list[TrendPoint]
    activity: list[ActivityDay] = Field(description="Every day of the range, oldest first")
    transitions: list[RiskTransition] = Field(description="All nine pairs, zeros included")
    recent_sessions: list[SessionAnalyticsRow] = Field(
        description="The conversations with the latest turns in the range, newest first"
    )
    high_risk_sessions: list[SessionAnalyticsRow] = Field(
        description="Conversations with high-risk turns in the range, the most first"
    )
    attention: list[AttentionItem] = Field(
        description="Subjects awaiting review, the most recent unreviewed turn first"
    )
    people_awaiting_review: int = Field(
        description="Subjects with at least one unreviewed high-risk turn in the range"
    )
    people_rising: int = Field(
        description="Subjects with turns in the range whose latest conversation peaked "
        "higher than the one before"
    )
    rising: list[RisingPerson] = Field(
        description="Who they are, the highest latest peak first (at most eight; "
        "`people_rising` counts them all)"
    )


class PersonReference(BaseModel):
    id: uuid.UUID
    code: str


class PersonAnalytics(BaseModel):
    """One subject over time."""

    person: PersonReference
    range: AnalyticsRange
    kpis: AnalyticsKpis
    risk_distribution: list[RiskCount]
    emotion_distribution: list[EmotionCount]
    trend: list[TrendPoint]
    activity: list[ActivityDay]
    transitions: list[RiskTransition]
    sessions: list[SessionAnalyticsRow] = Field(
        description="Every conversation with a turn in the range, oldest first"
    )
    flagged: list[FlaggedMessage] = Field(
        description="High-risk turns in the range, the newest first (at most 50)"
    )
    direction: RiskDirection | None = Field(
        description="The latest conversation's highest level against the one before"
    )


class SessionAnalyticsHeader(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    title: str
    status: SessionStatus
    channel: SessionChannel
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int | None = Field(
        description="`ended_at - started_at` (§9: session length); null while it has no end"
    )
    first_turn_at: datetime | None
    last_turn_at: datetime | None
    turn_span_seconds: int | None = Field(description="From the first turn to the last")


class TurnPoint(BaseModel):
    """One analysed turn, in reading order."""

    message_id: uuid.UUID
    sequence_no: int
    sent_at: datetime
    risk_level: RiskLevel
    risk_score: int = Field(ge=1, le=3)
    risk_confidence: float = Field(ge=0.0, le=1.0)
    primary_emotion: Emotion
    emotion_confidence: float = Field(ge=0.0, le=1.0)


class SessionAnalytics(BaseModel):
    """One conversation, whole: no date range applies."""

    session: SessionAnalyticsHeader
    kpis: AnalyticsKpis
    words_per_turn: Spread = Field(description="Every live turn, all speakers")
    risk_distribution: list[RiskCount]
    emotion_distribution: list[EmotionCount]
    turns: list[TurnPoint] = Field(description="Analysed turns only")
    transitions: list[RiskTransition]
    flagged: list[FlaggedMessage] = Field(description="Its high-risk turns, in reading order")
    summary: str = Field(
        description="A fixed template over the figures above (§9), not generated text. "
        "It describes model output and is not a clinical assessment"
    )
