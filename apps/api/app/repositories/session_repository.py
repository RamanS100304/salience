"""Data access for the ConversationSession aggregate."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import ColumnExpressionArgument

from app.core.enums import SessionChannel, SessionSort, SessionStatus, SortDirection
from app.core.pagination import PageParams
from app.models.conversation_session import ConversationSession
from app.models.person import Person
from app.repositories.base import BaseRepository

_SORT_COLUMNS: dict[SessionSort, InstrumentedAttribute[Any]] = {
    SessionSort.STARTED_AT: ConversationSession.started_at,
    SessionSort.CREATED_AT: ConversationSession.created_at,
    SessionSort.TITLE: ConversationSession.title,
    SessionSort.MESSAGE_COUNT: ConversationSession.message_count,
}


class ConversationSessionRepository(BaseRepository[ConversationSession]):
    model = ConversationSession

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
        """One page of sessions, filtered and scoped.

        ``owner_id`` is the read scope from ``ConversationAccessPolicy``. It is
        applied by joining to ``persons`` rather than by fetching the person's
        sessions in Python, so the total count is the count of what the caller
        may actually see.
        """
        filters: list[ColumnExpressionArgument[bool]] = [
            ConversationSession.deleted_at.is_(None),
            Person.deleted_at.is_(None),
        ]
        if owner_id is not None:
            filters.append(Person.owner_id == owner_id)
        if person_id is not None:
            filters.append(ConversationSession.person_id == person_id)
        if status is not None:
            filters.append(ConversationSession.status == status)
        if channel is not None:
            filters.append(ConversationSession.channel == channel)
        if search:
            pattern = f"%{_escape_like(search)}%"
            filters.append(ConversationSession.title.ilike(pattern, escape="\\"))

        total = (
            await self.session.execute(
                select(func.count())
                .select_from(ConversationSession)
                .join(Person, Person.id == ConversationSession.person_id)
                .where(*filters)
            )
        ).scalar_one()

        column = _SORT_COLUMNS[sort]
        ordering = column.asc() if direction is SortDirection.ASC else column.desc()

        query = (
            select(ConversationSession)
            .join(Person, Person.id == ConversationSession.person_id)
            .where(*filters)
            .order_by(ordering, ConversationSession.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        rows = (await self.session.execute(query)).unique().scalars().all()
        return list(rows), int(total)

    async def lock(self, session_id: uuid.UUID) -> bool:
        """Take a row lock on one session, returning whether it exists.

        This is the serialisation point for message appends. Allocating
        ``sequence_no`` means reading the current maximum and writing one more
        than it, and maintaining ``message_count`` means reading it and writing
        one more than it — both are read-modify-write cycles, and both are
        wrong under concurrency without a lock.

        Locking the *parent* rather than the messages is what makes that cheap:
        a gap in the sequence has no row to lock, so no lock on ``messages``
        could prevent two appends from choosing the same number. Two appends to
        one session therefore queue behind each other; appends to different
        sessions never contend at all.

        Only the primary key is selected. Selecting the entity would drag in the
        eager join to ``persons``, and PostgreSQL refuses ``FOR UPDATE`` on the
        nullable side of an outer join.
        """
        query = (
            select(ConversationSession.id)
            .where(ConversationSession.id == session_id)
            .with_for_update()
        )
        return (await self.session.execute(query)).scalar_one_or_none() is not None

    async def adjust_message_count(self, session_id: uuid.UUID, delta: int) -> None:
        """Move the denormalised counter by ``delta``, in the database.

        Expressed as ``message_count = message_count + :delta`` rather than as a
        Python read-modify-write so the arithmetic happens where the row lock is
        held, and so a stale in-memory instance can never overwrite a newer
        value with an older one.
        """
        await self.session.execute(
            update(ConversationSession)
            .where(ConversationSession.id == session_id)
            .values(message_count=ConversationSession.message_count + delta)
        )
        await self.session.flush()

    async def recount_messages(self, session_id: uuid.UUID, live_messages: int) -> None:
        """Set the counter to a known-correct absolute value.

        Used by the soft-delete path, where the number of messages removed is
        already known exactly and an increment would be a second chance to be
        wrong.
        """
        await self.session.execute(
            update(ConversationSession)
            .where(ConversationSession.id == session_id)
            .values(message_count=live_messages)
        )
        await self.session.flush()


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
