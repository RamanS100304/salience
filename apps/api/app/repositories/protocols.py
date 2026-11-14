"""The interfaces the service layer depends on.

Services import these, never the concrete repositories. That is the dependency
inversion in ADR-004, and it has a very practical consequence: every service test
in ``tests/unit`` runs against in-memory fakes that satisfy these protocols, so
the business rules are tested without a database, in milliseconds, deterministically.

Add a method here only when a service actually needs it. A protocol that mirrors
every method of its implementation is not an abstraction, it is a duplicate.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

from app.ai.contracts import AnalysisResult
from app.core.enums import (
    AuditNoAccount,
    Granularity,
    ModelKind,
    PersonSort,
    ReportScope,
    ReportStatus,
    ReviewState,
    SearchSort,
    SessionChannel,
    SessionSort,
    SessionStatus,
    SortDirection,
    TagColor,
)
from app.core.pagination import CursorParams, PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditLog
from app.models.auth_token import PasswordResetToken, RefreshToken
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.model_version import ModelVersion
from app.models.person import Person
from app.models.prediction import Prediction
from app.models.report import Report
from app.models.reviewer_note import ReviewerNote, ReviewerNoteRevision
from app.models.tag import Tag
from app.models.user import User
from app.repositories.person_repository import PersonWithCounts


class UserRepositoryProtocol(Protocol):
    async def get(self, entity_id: uuid.UUID, *, include_deleted: bool = False) -> User | None: ...

    async def get_by_email(self, email: str) -> User | None: ...

    async def email_exists(self, email: str) -> bool: ...

    async def add(self, entity: User) -> User: ...

    async def paginate(
        self,
        *,
        params: PageParams,
        filters: list[object] | None = None,
        order_by: object | None = None,
        include_deleted: bool = False,
    ) -> tuple[list[User], int]: ...


class RefreshTokenRepositoryProtocol(Protocol):
    async def get_by_hash(self, token_hash: str) -> RefreshToken | None: ...

    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> RefreshToken | None: ...

    async def add(self, entity: RefreshToken) -> RefreshToken: ...

    async def list_active_for_user(self, user_id: uuid.UUID) -> list[RefreshToken]: ...

    async def revoke(self, token: RefreshToken, *, reason: str) -> None: ...

    async def revoke_family(self, family_id: uuid.UUID, *, reason: str) -> int: ...

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, reason: str) -> int: ...


class PasswordResetTokenRepositoryProtocol(Protocol):
    async def get_by_hash(self, token_hash: str) -> PasswordResetToken | None: ...

    async def add(self, entity: PasswordResetToken) -> PasswordResetToken: ...

    async def invalidate_outstanding(self, user_id: uuid.UUID) -> int: ...


class AuditRepositoryProtocol(Protocol):
    async def add(self, entity: AuditLog) -> AuditLog: ...


# --------------------------------------------------------------- M3 aggregates
class PersonRepositoryProtocol(Protocol):
    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> Person | None: ...

    async def add(self, entity: Person) -> Person: ...

    async def update(self, entity: Person, **changes: object) -> Person: ...

    async def soft_delete(self, entity: Person) -> Person: ...

    async def code_is_taken(
        self, *, owner_id: uuid.UUID, code: str, excluding: uuid.UUID | None = None
    ) -> bool: ...

    async def counts_for(self, person_id: uuid.UUID) -> tuple[int, int]: ...

    async def paginate_with_counts(
        self,
        *,
        params: PageParams,
        owner_id: uuid.UUID | None,
        search: str | None = None,
        sort: PersonSort = PersonSort.CREATED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> tuple[list[PersonWithCounts], int]: ...


class ConversationSessionRepositoryProtocol(Protocol):
    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> ConversationSession | None: ...

    async def add(self, entity: ConversationSession) -> ConversationSession: ...

    async def update(
        self, entity: ConversationSession, **changes: object
    ) -> ConversationSession: ...

    async def soft_delete(self, entity: ConversationSession) -> ConversationSession: ...

    async def lock(self, session_id: uuid.UUID) -> bool: ...

    async def adjust_message_count(self, session_id: uuid.UUID, delta: int) -> None: ...

    async def recount_messages(self, session_id: uuid.UUID, live_messages: int) -> None: ...

    async def paginate_sessions(
        self,
        *,
        params: PageParams,
        owner_id: uuid.UUID | None,
        person_id: uuid.UUID | None = None,
        status: SessionStatus | None = None,
        channel: SessionChannel | None = None,
        search: str | None = None,
        sort: SessionSort = SessionSort.STARTED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> tuple[list[ConversationSession], int]: ...


class MessageRepositoryProtocol(Protocol):
    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> Message | None: ...

    async def add(self, entity: Message) -> Message: ...

    async def add_all(self, messages: Sequence[Message]) -> list[Message]: ...

    async def update(self, entity: Message, **changes: object) -> Message: ...

    async def soft_delete(self, entity: Message) -> Message: ...

    async def get_with_session(
        self, message_id: uuid.UUID, *, lock: bool = False
    ) -> Message | None: ...

    async def max_sequence_no(self, session_id: uuid.UUID) -> int: ...

    async def count_live(self, session_id: uuid.UUID) -> int: ...

    async def get_by_idempotency_key(
        self, *, session_id: uuid.UUID, key: str
    ) -> Message | None: ...

    async def get_range(
        self, *, session_id: uuid.UUID, first_sequence_no: int, count: int
    ) -> list[Message]: ...

    async def page_transcript(
        self, *, session_id: uuid.UUID, params: CursorParams
    ) -> tuple[list[Message], str | None]: ...


# --------------------------------------------------------------- M4 analysis
#
# The value types below are what the analysis repositories and the analysis
# service exchange. They live beside the protocols, not in the repository
# modules, so a service can name them without importing an implementation.


@dataclass(frozen=True, slots=True)
class ModelIdentity:
    """The natural key of a ``model_versions`` row."""

    kind: ModelKind
    provider: str
    name: str
    version: str


@dataclass(frozen=True, slots=True)
class ModelVersionIds:
    """The three ``model_versions`` rows one prediction is bound to."""

    distress: uuid.UUID
    emotion: uuid.UUID
    explainability: uuid.UUID


@dataclass(frozen=True, slots=True)
class ResolvedModels:
    """The three ``model_versions`` rows of the running pipeline, as loaded.

    A prediction is bound by the ids; the rows themselves travel with them so a
    transition can answer with the full prediction without reading it back
    (ADR-042).
    """

    distress: ModelVersion
    emotion: ModelVersion
    explainability: ModelVersion

    @property
    def ids(self) -> ModelVersionIds:
        return ModelVersionIds(
            distress=self.distress.id,
            emotion=self.emotion.id,
            explainability=self.explainability.id,
        )


@dataclass(frozen=True, slots=True)
class SessionAnalysisProgress:
    """How much of one conversation the current models have analysed."""

    subject_messages: int
    up_to_date: int
    in_progress: int
    awaiting: int
    other_speakers: int


class ModelVersionRepositoryProtocol(Protocol):
    async def find(self, identities: Sequence[ModelIdentity]) -> list[ModelVersion]: ...

    async def insert_missing(self, identities: Sequence[ModelIdentity]) -> None: ...

    async def activate(self, entity: ModelVersion) -> ModelVersion: ...


class PredictionRepositoryProtocol(Protocol):
    async def get_live(
        self, message_id: uuid.UUID, models: ModelVersionIds
    ) -> Prediction | None: ...

    async def history(
        self, message_id: uuid.UUID, params: PageParams
    ) -> tuple[list[Prediction], int]: ...

    async def latest_for_messages(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, Prediction]: ...

    async def awaiting_analysis(
        self,
        session_id: uuid.UUID,
        models: ModelVersionIds,
        *,
        stale_before: datetime,
        limit: int,
    ) -> list[Message]: ...

    async def session_progress(
        self, session_id: uuid.UUID, models: ModelVersionIds, *, stale_before: datetime
    ) -> SessionAnalysisProgress: ...

    async def try_add_pending(
        self, message_id: uuid.UUID, models: ResolvedModels
    ) -> Prediction | None: ...

    async def complete(
        self,
        pending: Prediction,
        *,
        result: AnalysisResult,
        latency_ms: int,
        raw_output: dict[str, Any],
    ) -> Prediction | None: ...

    async def fail(
        self,
        prediction: Prediction,
        *,
        code: str,
        message: str,
        latency_ms: int | None,
    ) -> Prediction | None: ...


class PredictionReaderProtocol(Protocol):
    """The one read the transcript needs, and nothing that writes."""

    async def latest_for_messages(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, Prediction]: ...


# --------------------------------------------------------------- M5a annotation


@dataclass(frozen=True, slots=True)
class AppliedTagRow:
    """One tag on one turn, with who applied it — a row of the annotation read."""

    tag_id: uuid.UUID
    name: str
    color: TagColor
    tagged_at: datetime
    tagger_id: uuid.UUID
    tagger_name: str
    tagger_role: Role


@dataclass(frozen=True, slots=True)
class AnnotationSummary:
    """What the transcript carries for one turn: its live note count and its tags."""

    note_count: int
    tags: tuple[AppliedTagRow, ...]


@dataclass(frozen=True, slots=True)
class NoteEditStamp:
    """What the database generated when a note was edited."""

    revision: int
    edited_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class TagReplacement:
    """The outcome of replacing one person's tags on a turn.

    ``owned`` is which of the requested tags belong to that person; a request
    naming any other is refused, and the replacement rolled back.
    """

    owned: frozenset[uuid.UUID]
    removed: tuple[uuid.UUID, ...]
    added: tuple[uuid.UUID, ...]


class ReviewerNoteRepositoryProtocol(Protocol):
    async def add(self, entity: ReviewerNote) -> ReviewerNote: ...

    async def get_in_context(
        self, note_id: uuid.UUID, *, lock: bool = False
    ) -> ReviewerNote | None: ...

    async def page_for_message(
        self, message_id: uuid.UUID, params: PageParams
    ) -> tuple[list[ReviewerNote], int]: ...

    async def page_revisions(
        self, note_id: uuid.UUID, params: PageParams
    ) -> tuple[list[ReviewerNoteRevision], int]: ...

    async def apply_edit(
        self, note: ReviewerNote, *, body: str, editor_id: uuid.UUID
    ) -> NoteEditStamp: ...

    async def mark_deleted(self, note_id: uuid.UUID) -> None: ...


class TagRepositoryProtocol(Protocol):
    async def page_for_owner(
        self, owner_id: uuid.UUID, params: PageParams, *, search: str | None = None
    ) -> tuple[list[Tag], int]: ...

    async def try_add(self, *, owner_id: uuid.UUID, name: str, color: TagColor) -> Tag | None: ...

    async def replace_on_message(
        self, *, message_id: uuid.UUID, owner_id: uuid.UUID, tag_ids: Sequence[uuid.UUID]
    ) -> TagReplacement: ...


class AnnotationReaderProtocol(Protocol):
    """The one annotation read, shared by the transcript and the tag endpoint."""

    async def summaries(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, AnnotationSummary]: ...


# ----------------------------------------------------------------- M6 analytics


@dataclass(frozen=True, slots=True)
class AnalyticsWindow:
    """Which turns an aggregate covers, resolved before the repository is asked.

    ``start`` and ``end`` are instants (``end`` exclusive); ``first_day`` and
    ``last_day`` are the same range as local calendar dates in ``timezone``,
    which is where every day, week and month boundary is drawn (ADR-055).
    """

    owner_id: uuid.UUID | None
    start: datetime
    end: datetime
    first_day: date
    last_day: date
    timezone: str
    granularity: Granularity
    threshold: Decimal


@dataclass(frozen=True, slots=True)
class SpreadRow:
    """A mean and its sample standard deviation; ``sd`` is null below two values."""

    mean: float | None
    sd: float | None


@dataclass(frozen=True, slots=True)
class KpiRow:
    turns: int
    subject_turns: int
    analysed: int
    sessions_active: int
    people_active: int
    high_risk: int
    #: High-risk turns no one has written a live reviewer note on.
    unreviewed_high_risk: int
    risk: SpreadRow
    confidence: SpreadRow


@dataclass(frozen=True, slots=True)
class TurnReferenceRow:
    """A turn named beside a figure: the highest or lowest risk in a scope."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    session_title: str
    sequence_no: int
    sent_at: datetime
    excerpt: str
    excerpt_truncated: bool
    risk_level: str
    risk_confidence: float
    primary_emotion: str


@dataclass(frozen=True, slots=True)
class TrendBucketRow:
    bucket: date
    turns: int
    analysed: int
    high_risk: int
    risk_mean: float | None
    risk_moving_average: float | None
    risk_counts: dict[str, int]
    confidence: SpreadRow
    confidence_moving_average: float | None
    emotion_counts: dict[str, int]


@dataclass(frozen=True, slots=True)
class ActivityDayRow:
    day: date
    turns: int


@dataclass(frozen=True, slots=True)
class TransitionRow:
    from_level: str
    to_level: str
    count: int


@dataclass(frozen=True, slots=True)
class SessionStatsRow:
    """One conversation's figures inside a scope."""

    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    title: str
    status: SessionStatus
    started_at: datetime
    last_activity_at: datetime
    turns: int
    subject_turns: int
    analysed: int
    high_risk: int
    unreviewed_high_risk: int
    risk_mean: float | None
    peak_score: int | None
    dominant_emotion: str | None


@dataclass(frozen=True, slots=True)
class FlaggedNoteRow:
    """The latest live reviewer note on a flagged turn."""

    excerpt: str
    excerpt_truncated: bool
    author_name: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class FlaggedRow:
    """A high-risk turn, with whether anyone has reviewed it (written a note)."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID
    session_title: str
    sequence_no: int
    sent_at: datetime
    excerpt: str
    excerpt_truncated: bool
    risk_level: str
    primary_emotion: str
    note_count: int
    latest_note: FlaggedNoteRow | None


@dataclass(frozen=True, slots=True)
class PersonTrendRow:
    """The highest score of a subject's latest analysed conversation, and the one before."""

    person_id: uuid.UUID
    latest_peak: int | None
    previous_peak: int | None


@dataclass(frozen=True, slots=True)
class RisingRow:
    """A subject whose latest conversation peaked higher than the one before (M8)."""

    person_id: uuid.UUID
    person_code: str
    latest_peak: int
    previous_peak: int


@dataclass(frozen=True, slots=True)
class AttentionRow:
    """A subject with high-risk turns nobody has reviewed: the latest, and how many."""

    person_id: uuid.UUID
    person_code: str
    unreviewed: int
    latest: FlaggedRow
    trend: PersonTrendRow | None


@dataclass(frozen=True, slots=True)
class AggregateRows:
    """Every figure the three analytics reads have in common."""

    kpis: KpiRow
    risk_counts: dict[str, int]
    emotion_counts: dict[str, int]
    highest: TurnReferenceRow | None
    lowest: TurnReferenceRow | None
    transitions: tuple[TransitionRow, ...]


@dataclass(frozen=True, slots=True)
class OverviewRows:
    people: int
    aggregate: AggregateRows
    trend: tuple[TrendBucketRow, ...]
    activity: tuple[ActivityDayRow, ...]
    recent_sessions: tuple[SessionStatsRow, ...]
    high_risk_sessions: tuple[SessionStatsRow, ...]
    attention: tuple[AttentionRow, ...]
    #: Subjects with at least one high-risk turn nobody has reviewed.
    people_awaiting_review: int
    #: Subjects whose latest conversation peaked higher than the one before.
    people_rising: int
    #: Who they are, the highest latest peak first, at most the attention limit (M8).
    rising: tuple[RisingRow, ...]


@dataclass(frozen=True, slots=True)
class PersonRows:
    person_id: uuid.UUID
    person_code: str
    aggregate: AggregateRows
    trend: tuple[TrendBucketRow, ...]
    activity: tuple[ActivityDayRow, ...]
    sessions: tuple[SessionStatsRow, ...]
    flagged: tuple[FlaggedRow, ...]
    trend_peaks: PersonTrendRow | None


@dataclass(frozen=True, slots=True)
class TurnPointRow:
    """One analysed turn of a conversation, in reading order."""

    message_id: uuid.UUID
    sequence_no: int
    sent_at: datetime
    risk_level: str
    risk_score: int
    risk_confidence: float
    primary_emotion: str
    emotion_confidence: float


@dataclass(frozen=True, slots=True)
class SessionRows:
    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    title: str
    status: SessionStatus
    channel: SessionChannel
    started_at: datetime
    ended_at: datetime | None
    first_turn_at: datetime | None
    last_turn_at: datetime | None
    words_per_turn: SpreadRow
    aggregate: AggregateRows
    turns: tuple[TurnPointRow, ...]
    flagged: tuple[FlaggedRow, ...]


class AnalyticsRepositoryProtocol(Protocol):
    """Read-only aggregates over ``v_message_analysis`` — one statement each (ADR-054)."""

    async def overview(self, window: AnalyticsWindow) -> OverviewRows: ...

    async def person(self, person_id: uuid.UUID, window: AnalyticsWindow) -> PersonRows | None: ...

    async def session(
        self, session_id: uuid.UUID, *, owner_id: uuid.UUID | None, threshold: Decimal
    ) -> SessionRows | None: ...


# ---------------------------------------------------------------- search (M8)
@dataclass(frozen=True, slots=True)
class MessageSearchCriteria:
    """A message search, resolved: scope, words, facets and instants (ADR-076).

    ``owner_id`` is the read scope (``None`` for everyone's). ``partial`` says
    whether ``text`` may also match inside words, which needs a fragment long
    enough for a trigram index. ``start`` and ``end`` are instants, ``end``
    exclusive, already drawn from local days in the reader's zone.
    """

    owner_id: uuid.UUID | None
    caller_id: uuid.UUID
    text: str | None
    partial: bool
    risk: tuple[str, ...]
    emotion: tuple[str, ...]
    uncertain: bool
    review: ReviewState | None
    authors: tuple[uuid.UUID, ...]
    tags: tuple[str, ...]
    start: datetime | None
    end: datetime | None
    threshold: Decimal
    sort: SearchSort


@dataclass(frozen=True, slots=True)
class SearchTagRow:
    name: str
    color: TagColor


@dataclass(frozen=True, slots=True)
class MessageHitRow:
    """A message the search found. ``headline`` is its text, matches marked."""

    message_id: uuid.UUID
    session_id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    session_title: str
    sequence_no: int
    speaker: str
    sent_at: datetime
    headline: str
    risk_level: str | None
    risk_confidence: Decimal | None
    primary_emotion: str | None
    emotion_confidence: Decimal | None
    note_count: int
    tags: tuple[SearchTagRow, ...]


@dataclass(frozen=True, slots=True)
class PersonHitRow:
    id: uuid.UUID
    code: str
    description: str | None


@dataclass(frozen=True, slots=True)
class ConversationHitRow:
    id: uuid.UUID
    person_id: uuid.UUID
    person_code: str
    title: str
    started_at: datetime


@dataclass(frozen=True, slots=True)
class QuickSearchRows:
    people: tuple[PersonHitRow, ...]
    conversations: tuple[ConversationHitRow, ...]
    messages: tuple[MessageHitRow, ...]
    message_total: int


@dataclass(frozen=True, slots=True)
class NoteAuthorRow:
    id: uuid.UUID
    full_name: str
    role: Role
    messages: int


@dataclass(frozen=True, slots=True)
class TagFacetRow:
    name: str
    color: TagColor
    messages: int


@dataclass(frozen=True, slots=True)
class SearchFacetRows:
    authors: tuple[NoteAuthorRow, ...]
    tags: tuple[TagFacetRow, ...]


class SearchRepositoryProtocol(Protocol):
    """Read-only. Each method is one statement, under the caller's scope (ADR-076)."""

    async def messages(
        self, criteria: MessageSearchCriteria, *, offset: int, limit: int
    ) -> tuple[list[MessageHitRow], int]: ...

    async def quick(self, criteria: MessageSearchCriteria, *, limit: int) -> QuickSearchRows: ...

    async def facets(
        self, *, owner_id: uuid.UUID | None, caller_id: uuid.UUID
    ) -> SearchFacetRows: ...


# ---------------------------------------------------------------- reports (M7)
@dataclass(frozen=True, slots=True)
class ReportSourceRow:
    """What a report request is about, found under the caller's read scope."""

    person_id: uuid.UUID
    person_code: str
    session_id: uuid.UUID | None
    session_title: str | None


@dataclass(frozen=True, slots=True)
class ReportListRow:
    report: Report
    requested_by_name: str


@dataclass(frozen=True, slots=True)
class DeletedReportRow:
    """A report as it was when it was erased: enough to remove its file and audit it."""

    id: uuid.UUID
    requested_by: uuid.UUID
    status: ReportStatus
    storage_key: str | None


class AccountReaderProtocol(Protocol):
    """A user with their settings, in one statement: who a report is drawn for."""

    async def get_with_settings(self, user_id: object) -> User | None: ...


class ReportRepositoryProtocol(Protocol):
    """The ``reports`` table: requests, the lifecycle, and the history (ADR-067)."""

    async def locate_source(
        self,
        *,
        scope: ReportScope,
        subject_id: uuid.UUID,
        owner_id: uuid.UUID | None,
        requester_id: uuid.UUID,
    ) -> ReportSourceRow | None: ...

    async def add_if_room(self, report: Report, *, limit: int) -> Report | None: ...

    async def get_by_idempotency_key(self, requester_id: uuid.UUID, key: str) -> Report | None: ...

    async def get(self, report_id: uuid.UUID) -> Report | None: ...

    async def get_listed(self, report_id: uuid.UUID) -> ReportListRow | None: ...

    async def page(
        self, *, requested_by: uuid.UUID | None, params: PageParams
    ) -> tuple[list[ReportListRow], int]: ...

    async def claim(self, report_id: uuid.UUID) -> Report | None: ...

    async def complete(
        self, report_id: uuid.UUID, *, storage_key: str, file_size_bytes: int, page_count: int
    ) -> Report | None: ...

    async def fail(self, report_id: uuid.UUID, *, error_code: str) -> Report | None: ...

    async def requeue(self, report_id: uuid.UUID) -> Report | None: ...

    async def recover(
        self, *, stale_before: datetime, max_attempts: int
    ) -> tuple[list[uuid.UUID], int]: ...

    async def withdrawn_files(self, *, limit: int) -> list[tuple[uuid.UUID, str]]: ...

    async def forget_file(self, report_id: uuid.UUID) -> None: ...

    async def delete(
        self, report_id: uuid.UUID, *, requested_by: uuid.UUID | None
    ) -> DeletedReportRow | None: ...

    async def delete_all_of(self, requested_by: uuid.UUID) -> list[DeletedReportRow]: ...


@dataclass(frozen=True, slots=True)
class ReportTokenRow:
    """One word of an explanation: which word, and which way it pushed."""

    word: str
    type: str


@dataclass(frozen=True, slots=True)
class ReportNoteRow:
    author_name: str
    created_at: datetime
    edited: bool
    body: str


@dataclass(frozen=True, slots=True)
class ReportMessageRow:
    """One live message, with its latest completed analysis and its annotations.

    The confidences are carried so the report can mark a finding uncertain
    (ADR-063). They are never printed.
    """

    message_id: uuid.UUID
    session_id: uuid.UUID
    session_title: str
    sequence_no: int
    speaker: str
    sent_at: datetime
    content: str
    risk_level: str | None
    risk_confidence: float | None
    primary_emotion: str | None
    emotion_confidence: float | None
    tokens: tuple[ReportTokenRow, ...]
    notes: tuple[ReportNoteRow, ...]
    tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ModelUseRow:
    """One combination of model versions, and how many reported messages it rated."""

    distress: str
    emotion: str
    explainability: str
    messages: int


@dataclass(frozen=True, slots=True)
class ConversationContent:
    messages: tuple[ReportMessageRow, ...]
    models: tuple[ModelUseRow, ...]


@dataclass(frozen=True, slots=True)
class FlaggedContext:
    """A high-risk message with the messages either side of it in its conversation."""

    before: tuple[ReportMessageRow, ...]
    message: ReportMessageRow
    after: tuple[ReportMessageRow, ...]


@dataclass(frozen=True, slots=True)
class PersonContent:
    flagged: tuple[FlaggedContext, ...]
    models: tuple[ModelUseRow, ...]


class ReportContentReaderProtocol(Protocol):
    """The text a report prints, from ``v_message_analysis`` — one statement each.

    The figures come from ``AnalyticsService`` (ADR-054, ADR-056). This reader
    supplies only what the analytics reads deliberately leave out: whole
    messages, the words an explanation rested on, every note, and the models
    behind the ratings.
    """

    async def conversation(
        self, session_id: uuid.UUID, *, owner_id: uuid.UUID | None
    ) -> ConversationContent: ...

    async def person(
        self,
        person_id: uuid.UUID,
        *,
        owner_id: uuid.UUID | None,
        message_ids: Sequence[uuid.UUID],
        start: datetime,
        end: datetime,
        context: int,
    ) -> PersonContent: ...


# -------------------------------------------------------- audit viewer (ADR-082)
@dataclass(frozen=True, slots=True)
class AuditEntryCriteria:
    """An audit log read, resolved: who, which actions, and instants.

    At most one of ``actor_id`` and ``no_account`` is set. ``actions`` empty
    means every action; ``excluded`` is taken away from whatever ``actions``
    allow (the automatic sign-in renewals, unless asked for). ``start`` and
    ``end`` are instants, ``end`` exclusive, drawn from local days.
    """

    actor_id: uuid.UUID | None
    no_account: AuditNoAccount | None
    actions: tuple[str, ...]
    excluded: tuple[str, ...]
    start: datetime | None
    end: datetime | None


@dataclass(frozen=True, slots=True)
class AuditEntryRow:
    """One audit entry with the names of who made it and what it was about.

    The ``message_*``, ``session_*`` and ``person_*`` columns are filled for an
    entry about a person, a conversation, a message or a note on one, as far as
    the chain reaches; ``*_deleted`` is whether that record was deleted (all
    deletions there are soft, ADR-007). ``report_*`` is filled when the report
    still exists (reports are erased whole, ADR-075); ``account_*`` for an entry
    about an account.
    """

    id: uuid.UUID
    created_at: datetime
    action: str
    actor_id: uuid.UUID | None
    actor_name: str | None
    actor_role: Role | None
    actor_email: str | None
    entity_type: str | None
    entity_id: uuid.UUID | None
    ip_address: str | None
    user_agent: str | None
    changes: dict[str, Any]
    message_id: uuid.UUID | None
    message_sequence_no: int | None
    message_deleted: bool | None
    session_id: uuid.UUID | None
    session_title: str | None
    session_deleted: bool | None
    person_id: uuid.UUID | None
    person_code: str | None
    person_deleted: bool | None
    report_id: uuid.UUID | None
    report_scope: ReportScope | None
    report_person_code: str | None
    report_session_title: str | None
    account_id: uuid.UUID | None
    account_name: str | None


@dataclass(frozen=True, slots=True)
class AuditActorRow:
    id: uuid.UUID
    full_name: str
    role: Role
    email: str


@dataclass(frozen=True, slots=True)
class AuditActorRows:
    """The accounts that appear in the trail, and whether entries no account made exist."""

    accounts: tuple[AuditActorRow, ...]
    anonymous: bool
    system: bool


class AuditReaderProtocol(Protocol):
    """Read-only, one statement per method (ADR-082). The writer is ``AuditRepositoryProtocol``."""

    async def entries(
        self, criteria: AuditEntryCriteria, *, offset: int, limit: int
    ) -> tuple[list[AuditEntryRow], int]: ...

    async def actors(self) -> AuditActorRows: ...
