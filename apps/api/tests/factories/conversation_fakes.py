"""In-memory doubles for the M3 repositories.

Same contract as ``fakes.py``: each satisfies the corresponding protocol in
``app.repositories.protocols``, so the services cannot tell them from the real
thing, and every business rule in M3 is tested in milliseconds without a
database.

These are doubles, not mocks — they implement the behaviour. That matters more
here than it did in M1, because two of the rules under test are about *state*
rather than about calls: that a sequence number is never reused, and that the
denormalised message counter matches the number of live messages. A mock that
recorded ``adjust_message_count`` was called would assert neither.

Where the real repository's behaviour is subtle, the fake reproduces the
subtlety rather than the convenient version of it — soft-deleted rows still
occupy their sequence numbers here, exactly as the unique constraint makes them
in PostgreSQL. A fake that is easier to satisfy than the database is a fake that
lets a broken service pass.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from app.core.enums import (
    PersonSort,
    SessionChannel,
    SessionSort,
    SessionStatus,
    SortDirection,
)
from app.core.exceptions import ValidationFailedError
from app.core.ids import uuid7
from app.core.pagination import CursorParams, PageParams
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.person import Person
from app.repositories.person_repository import PersonWithCounts


def _persist(entity: Any) -> Any:
    """Fill in what the database would have filled in on flush."""
    if getattr(entity, "id", None) is None:
        entity.id = uuid7()
    now = datetime.now(UTC)
    for field in ("created_at", "updated_at"):
        if hasattr(entity, field) and getattr(entity, field) is None:
            setattr(entity, field, now)
    if hasattr(entity, "deleted_at") and getattr(entity, "deleted_at", None) is None:
        entity.deleted_at = None
    return entity


class FakePersonRepository:
    def __init__(self, persons: list[Person] | None = None) -> None:
        self.persons: list[Person] = [_persist(p) for p in (persons or [])]
        #: Set by the session fake when both are wired together, so that
        #: ``counts_for`` reports real numbers rather than zeros.
        self.sessions: FakeConversationSessionRepository | None = None

    def _live(self) -> list[Person]:
        return [p for p in self.persons if p.deleted_at is None]

    async def get(self, entity_id: uuid.UUID, *, include_deleted: bool = False) -> Person | None:
        pool = self.persons if include_deleted else self._live()
        return next((p for p in pool if p.id == entity_id), None)

    async def add(self, entity: Person) -> Person:
        if entity.attributes is None:
            entity.attributes = {}
        self.persons.append(_persist(entity))
        return entity

    async def update(self, entity: Person, **changes: object) -> Person:
        for field, value in changes.items():
            setattr(entity, field, value)
        entity.updated_at = datetime.now(UTC)
        return entity

    async def soft_delete(self, entity: Person) -> Person:
        entity.deleted_at = datetime.now(UTC)
        return entity

    async def code_is_taken(
        self, *, owner_id: uuid.UUID, code: str, excluding: uuid.UUID | None = None
    ) -> bool:
        return any(
            p.owner_id == owner_id and p.code == code and p.id != excluding for p in self._live()
        )

    async def counts_for(self, person_id: uuid.UUID) -> tuple[int, int]:
        if self.sessions is None:
            return 0, 0
        rows = [
            s for s in self.sessions.sessions if s.person_id == person_id and s.deleted_at is None
        ]
        return len(rows), sum(s.message_count for s in rows)

    async def paginate_with_counts(
        self,
        *,
        params: PageParams,
        owner_id: uuid.UUID | None,
        search: str | None = None,
        sort: PersonSort = PersonSort.CREATED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> tuple[list[PersonWithCounts], int]:
        rows = self._live()
        if owner_id is not None:
            rows = [p for p in rows if p.owner_id == owner_id]
        if search:
            needle = search.lower()
            rows = [
                p
                for p in rows
                if needle in p.code.lower() or needle in (p.description or "").lower()
            ]

        key = {
            PersonSort.CODE: lambda p: p.code,
            PersonSort.CREATED_AT: lambda p: p.created_at,
            PersonSort.UPDATED_AT: lambda p: p.updated_at,
        }[sort]
        rows.sort(key=key, reverse=direction is SortDirection.DESC)

        total = len(rows)
        page = rows[params.offset : params.offset + params.limit]
        items = []
        for person in page:
            sessions, messages = await self.counts_for(person.id)
            items.append(
                PersonWithCounts(person=person, session_count=sessions, message_count=messages)
            )
        return items, total


class FakeConversationSessionRepository:
    def __init__(
        self,
        sessions: list[ConversationSession] | None = None,
        *,
        persons: FakePersonRepository | None = None,
    ) -> None:
        self.sessions: list[ConversationSession] = [_persist(s) for s in (sessions or [])]
        self.persons = persons
        #: Every ``lock`` call, in order. The concurrency rules in
        #: ``MessageService`` are only correct if the lock is taken *before* the
        #: read it protects, and a test can only assert that if the fake records it.
        self.locks: list[uuid.UUID] = []
        if persons is not None:
            persons.sessions = self

    def _live(self) -> list[ConversationSession]:
        return [s for s in self.sessions if s.deleted_at is None]

    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> ConversationSession | None:
        pool = self.sessions if include_deleted else self._live()
        return next((s for s in pool if s.id == entity_id), None)

    async def add(self, entity: ConversationSession) -> ConversationSession:
        if entity.message_count is None:
            entity.message_count = 0
        self.sessions.append(_persist(entity))
        return entity

    async def update(self, entity: ConversationSession, **changes: object) -> ConversationSession:
        for field, value in changes.items():
            setattr(entity, field, value)
        entity.updated_at = datetime.now(UTC)
        return entity

    async def soft_delete(self, entity: ConversationSession) -> ConversationSession:
        entity.deleted_at = datetime.now(UTC)
        return entity

    async def lock(self, session_id: uuid.UUID) -> bool:
        self.locks.append(session_id)
        return any(s.id == session_id for s in self.sessions)

    async def adjust_message_count(self, session_id: uuid.UUID, delta: int) -> None:
        for entity in self.sessions:
            if entity.id == session_id:
                entity.message_count += delta

    async def recount_messages(self, session_id: uuid.UUID, live_messages: int) -> None:
        for entity in self.sessions:
            if entity.id == session_id:
                entity.message_count = live_messages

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
    ) -> tuple[list[ConversationSession], int]:
        rows = [s for s in self._live() if s.person is None or s.person.deleted_at is None]
        if owner_id is not None:
            rows = [s for s in rows if s.person is not None and s.person.owner_id == owner_id]
        if person_id is not None:
            rows = [s for s in rows if s.person_id == person_id]
        if status is not None:
            rows = [s for s in rows if s.status is status]
        if channel is not None:
            rows = [s for s in rows if s.channel is channel]
        if search:
            needle = search.lower()
            rows = [s for s in rows if needle in s.title.lower()]

        key = {
            SessionSort.STARTED_AT: lambda s: s.started_at,
            SessionSort.CREATED_AT: lambda s: s.created_at,
            SessionSort.TITLE: lambda s: s.title,
            SessionSort.MESSAGE_COUNT: lambda s: s.message_count,
        }[sort]
        rows.sort(key=key, reverse=direction is SortDirection.DESC)

        total = len(rows)
        return rows[params.offset : params.offset + params.limit], total


class FakeMessageRepository:
    def __init__(
        self,
        messages: list[Message] | None = None,
        *,
        sessions: FakeConversationSessionRepository | None = None,
    ) -> None:
        self.messages: list[Message] = [_persist(m) for m in (messages or [])]
        #: Needed only by ``get_with_session``, which joins to the conversation
        #: as the real query does.
        self.sessions = sessions
        #: Every turn locked through ``get_with_session(lock=True)``, in order.
        self.locks: list[uuid.UUID] = []

    async def get(self, entity_id: uuid.UUID, *, include_deleted: bool = False) -> Message | None:
        pool = (
            self.messages if include_deleted else [m for m in self.messages if m.deleted_at is None]
        )
        return next((m for m in pool if m.id == entity_id), None)

    async def get_with_session(
        self, message_id: uuid.UUID, *, lock: bool = False
    ) -> Message | None:
        # A live turn in a live conversation, as the real join filters it.
        assert self.sessions is not None, "wire a session fake to use get_with_session"
        if lock:
            self.locks.append(message_id)
        message = await self.get(message_id)
        if message is None:
            return None
        session = await self.sessions.get(message.session_id)
        if session is None:
            return None
        message.session = session
        return message

    async def add(self, entity: Message) -> Message:
        self.messages.append(_persist(entity))
        return entity

    async def add_all(self, messages: Sequence[Message]) -> list[Message]:
        # One instant for the whole batch, as PostgreSQL gives every row of one
        # transaction the same ``now()`` — the import replay check relies on it.
        now = datetime.now(UTC)
        for message in messages:
            message.created_at = message.created_at or now
            self.messages.append(_persist(message))
        return list(messages)

    async def update(self, entity: Message, **changes: object) -> Message:
        for field, value in changes.items():
            setattr(entity, field, value)
        entity.updated_at = datetime.now(UTC)
        return entity

    async def soft_delete(self, entity: Message) -> Message:
        entity.deleted_at = datetime.now(UTC)
        return entity

    async def max_sequence_no(self, session_id: uuid.UUID) -> int:
        # Deleted rows counted, exactly as the unique constraint counts them.
        return max(
            (m.sequence_no for m in self.messages if m.session_id == session_id),
            default=0,
        )

    async def count_live(self, session_id: uuid.UUID) -> int:
        return len(
            [m for m in self.messages if m.session_id == session_id and m.deleted_at is None]
        )

    async def get_by_idempotency_key(self, *, session_id: uuid.UUID, key: str) -> Message | None:
        # Deleted rows included: a spent key stays spent.
        return next(
            (m for m in self.messages if m.session_id == session_id and m.idempotency_key == key),
            None,
        )

    async def get_range(
        self, *, session_id: uuid.UUID, first_sequence_no: int, count: int
    ) -> list[Message]:
        # Deleted rows included, like the real query.
        return sorted(
            (
                m
                for m in self.messages
                if m.session_id == session_id
                and first_sequence_no <= m.sequence_no < first_sequence_no + count
            ),
            key=lambda m: m.sequence_no,
        )

    async def page_transcript(
        self, *, session_id: uuid.UUID, params: CursorParams
    ) -> tuple[list[Message], str | None]:
        rows = sorted(
            (m for m in self.messages if m.session_id == session_id and m.deleted_at is None),
            key=lambda m: m.sequence_no,
        )

        payload = params.decode()
        if payload is not None:
            after = payload.get("after")
            if not isinstance(after, int) or isinstance(after, bool):
                raise ValidationFailedError("cursor is malformed")
            rows = [m for m in rows if m.sequence_no > after]

        if len(rows) <= params.limit:
            return rows, None
        page = rows[: params.limit]
        return page, CursorParams.encode({"after": page[-1].sequence_no})
