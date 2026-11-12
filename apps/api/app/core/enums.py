"""Domain vocabularies shared by the ORM and the wire schemas.

These live in ``core`` for the same reason ``Role`` does: a schema that imported
its enum from a model would make the domain layer depend on the infrastructure
layer, which is the one direction ADR-004 forbids. A model and a schema may both
depend on this module; neither depends on the other.

Every member is a ``StrEnum``, so Pydantic renders it as a closed enum in the
OpenAPI schema and ``openapi-typescript`` turns it into a closed TypeScript
union — the same mechanism that makes an unhandled emotion a compile error
(ADR-015). Adding a member here is therefore a contract change and needs a
migration, which is the correct amount of friction for a value the database
stores as a native enum.
"""

from __future__ import annotations

from enum import StrEnum


class AgeBand(StrEnum):
    """Coarse age grouping for a subject.

    Deliberately banded rather than a date of birth. ADR-008 makes subjects
    pseudonymous by schema, and an exact age is re-identifying in a small
    cohort while a band is not. Nullable on the model: absent means "not
    recorded", so there is no separate ``UNKNOWN`` member competing with NULL to
    mean the same thing.
    """

    UNDER_18 = "UNDER_18"
    AGE_18_24 = "AGE_18_24"
    AGE_25_34 = "AGE_25_34"
    AGE_35_44 = "AGE_35_44"
    AGE_45_54 = "AGE_45_54"
    AGE_55_64 = "AGE_55_64"
    AGE_65_PLUS = "AGE_65_PLUS"


class SessionChannel(StrEnum):
    """How a conversation reached the platform."""

    #: Typed into the composer, message by message.
    CHAT = "CHAT"
    #: Pasted in as a whole transcript.
    TRANSCRIPT = "TRANSCRIPT"
    #: Uploaded from a file.
    IMPORT = "IMPORT"


class SessionStatus(StrEnum):
    """Where a conversation is in its lifecycle.

    ``CLOSED`` is what makes a session safe to report on: an open session can
    still gain messages, so any metric computed over it is provisional.
    """

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"


class Speaker(StrEnum):
    """Who produced a message.

    Only ``SUBJECT`` turns are analysed for distress — running a distress model
    over a counsellor's words would attribute the counsellor's language to the
    subject. The distinction is recorded here in M3 so that M4 has it without a
    migration.
    """

    SUBJECT = "SUBJECT"
    COUNSELOR = "COUNSELOR"
    SYSTEM = "SYSTEM"


class SessionSort(StrEnum):
    """Ordering options exposed on the session list endpoint."""

    STARTED_AT = "started_at"
    CREATED_AT = "created_at"
    TITLE = "title"
    MESSAGE_COUNT = "message_count"


class PersonSort(StrEnum):
    """Ordering options exposed on the person list endpoint."""

    CODE = "code"
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"


class SortDirection(StrEnum):
    ASC = "asc"
    DESC = "desc"


class ModelKind(StrEnum):
    """Which of the three AI components a ``model_versions`` row describes.

    A prediction is made by all three, and is bound to one row of each kind —
    which is what lets a report say not only *that* a message was rated High,
    but which classifier said so and which explainer chose the highlighted
    words (ADR-009).
    """

    DISTRESS = "DISTRESS"
    EMOTION = "EMOTION"
    EXPLAINABILITY = "EXPLAINABILITY"


class PredictionStatus(StrEnum):
    """A prediction's lifecycle (ADR-003).

    ``PENDING`` exists from the first commit, while inference is instant, so
    that moving inference to a worker queue later changes no client. A
    prediction moves out of ``PENDING`` exactly once, to one of the two terminal
    states, and is never modified again (ADR-009) — the database enforces that
    with a trigger, not only this comment.
    """

    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class TagColor(StrEnum):
    """The hues a tag may carry — names, never colour values (ADR-045).

    A tag stores which of eight palette slots it uses, not a hex string, for
    the same reason the emotion palette is keyed by label (ADR-015): frontend
    invariant 5 says no component hard-codes a colour, so the design system maps
    each slot to a token, and a slot it forgot is a TypeScript error rather than
    an arbitrary colour a user typed. None is named for risk — red is left out
    on purpose — and a tag's meaning is always its name, never its colour.
    """

    SLATE = "SLATE"
    BLUE = "BLUE"
    TEAL = "TEAL"
    GREEN = "GREEN"
    AMBER = "AMBER"
    ORANGE = "ORANGE"
    PINK = "PINK"
    PURPLE = "PURPLE"


class Granularity(StrEnum):
    """How an analytics trend buckets time (architecture §9).

    The values are PostgreSQL ``date_trunc`` fields, deliberately: the service
    passes one straight through as a bound parameter, and a value outside this
    enum never reaches the database. Weeks start on Monday (ISO 8601), which is
    what ``date_trunc('week', …)`` does.
    """

    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class ReportScope(StrEnum):
    """What a report is about (M7).

    ``SESSION`` is one conversation, whole. ``PERSON`` is one person over a
    date range. §4.1 also planned ``GLOBAL``, a report on the whole workspace;
    M7 builds the two a clinician asked for, and a third scope is a new value
    here and a new document builder, nothing else (ADR-068).
    """

    SESSION = "SESSION"
    PERSON = "PERSON"


class ReportStatus(StrEnum):
    """A report's lifecycle (ADR-067), the prediction's pattern (ADR-003) extended.

    ``PENDING`` → ``GENERATING`` → ``READY`` or ``FAILED``. ``WITHDRAWN`` is
    reached from any state when the person or the conversation it describes is
    deleted (ADR-071), and is final. A trigger in migration ``0008`` refuses
    every other move, so the lifecycle is a property of the table and not only
    of this code.
    """

    PENDING = "PENDING"
    GENERATING = "GENERATING"
    READY = "READY"
    FAILED = "FAILED"
    WITHDRAWN = "WITHDRAWN"


class SearchSort(StrEnum):
    """How message search orders what it found (M8, ADR-076).

    ``RELEVANCE`` ranks whole-word matches by how well they cover the words
    asked for, newest first among equals; with no words asked for it is
    ``NEWEST``, because there is nothing to rank.
    """

    RELEVANCE = "relevance"
    NEWEST = "newest"
    OLDEST = "oldest"


class ReviewState(StrEnum):
    """A message's review, as the search facet asks about it (M8, ADR-076).

    ``AWAITING`` is the dashboard's "awaiting review": a High rating at or
    above the reader's threshold with no live reviewer note (ADR-056, ADR-062).
    ``REVIEWED`` is any message with a live reviewer note, whatever its rating.
    """

    AWAITING = "awaiting"
    REVIEWED = "reviewed"
