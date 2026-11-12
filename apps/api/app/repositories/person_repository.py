"""Data access for the Person aggregate."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import ColumnExpressionArgument

from app.core.enums import PersonSort, SortDirection
from app.core.pagination import PageParams
from app.models.conversation_session import ConversationSession
from app.models.person import Person
from app.repositories.base import BaseRepository
from app.repositories.windowed import fetch_rows

#: Sort key → the column it orders by. A dictionary rather than ``getattr`` on a
#: request string: a lookup table cannot be coerced into ordering by a column the
#: endpoint never meant to expose.
_SORT_COLUMNS: dict[PersonSort, InstrumentedAttribute[Any]] = {
    PersonSort.CODE: Person.code,
    PersonSort.CREATED_AT: Person.created_at,
    PersonSort.UPDATED_AT: Person.updated_at,
}


@dataclass(frozen=True, slots=True)
class PersonWithCounts:
    """A person together with the size of the conversation data beneath them.

    The counts are what the person list actually shows, and computing them in
    the same query is what keeps that list one round trip instead of N+1.
    """

    person: Person
    session_count: int
    message_count: int


class PersonRepository(BaseRepository[Person]):
    model = Person

    async def get_by_code(self, *, owner_id: uuid.UUID, code: str) -> Person | None:
        """Find a live person by the code its owner gave it."""
        query = self._base_query().where(Person.owner_id == owner_id, Person.code == code).limit(1)
        return (await self.session.execute(query)).scalar_one_or_none()

    async def code_is_taken(
        self, *, owner_id: uuid.UUID, code: str, excluding: uuid.UUID | None = None
    ) -> bool:
        """Whether ``code`` is already in use by this owner.

        ``excluding`` skips the row being renamed, so a PATCH that leaves the
        code unchanged does not collide with itself.
        """
        query = (
            select(func.count())
            .select_from(Person)
            .where(
                Person.owner_id == owner_id,
                Person.code == code,
                Person.deleted_at.is_(None),
            )
        )
        if excluding is not None:
            query = query.where(Person.id != excluding)
        return bool((await self.session.execute(query)).scalar_one())

    def _filters(
        self, *, owner_id: uuid.UUID | None, search: str | None
    ) -> list[ColumnExpressionArgument[bool]]:
        filters: list[ColumnExpressionArgument[bool]] = []
        if owner_id is not None:
            filters.append(Person.owner_id == owner_id)
        if search:
            # ILIKE with a leading wildcard cannot use a B-tree index, which is
            # fine at this scale and is not where the real search lives — M8
            # adds trigram indexes and a proper search service. Escaping the
            # LIKE metacharacters matters regardless: an unescaped '%' turns a
            # user's search box into a full-table scan they did not ask for.
            pattern = f"%{_escape_like(search)}%"
            filters.append(
                Person.code.ilike(pattern, escape="\\")
                | Person.description.ilike(pattern, escape="\\")
            )
        return filters

    def _counts_subquery(self) -> Select[tuple[uuid.UUID, int, int]]:
        """Per-person session and message totals, over live sessions only."""
        return (
            select(
                ConversationSession.person_id.label("person_id"),
                func.count(ConversationSession.id).label("session_count"),
                func.coalesce(func.sum(ConversationSession.message_count), 0).label(
                    "message_count"
                ),
            )
            .where(ConversationSession.deleted_at.is_(None))
            .group_by(ConversationSession.person_id)
        )

    async def paginate_with_counts(
        self,
        *,
        params: PageParams,
        owner_id: uuid.UUID | None,
        search: str | None = None,
        sort: PersonSort = PersonSort.CREATED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> tuple[list[PersonWithCounts], int]:
        """One page of persons, each carrying its session and message totals."""
        filters = self._filters(owner_id=owner_id, search=search)
        counts = self._counts_subquery().subquery()
        column = _SORT_COLUMNS[sort]
        ordering = column.asc() if direction is SortDirection.ASC else column.desc()

        query = (
            select(
                Person,
                func.coalesce(counts.c.session_count, 0),
                func.coalesce(counts.c.message_count, 0),
            )
            .outerjoin(counts, counts.c.person_id == Person.id)
            .where(Person.deleted_at.is_(None), *filters)
            # A secondary sort on the primary key. Without it, two persons
            # sharing a ``created_at`` have no defined order, and a row can
            # appear on both page 1 and page 2 — the classic unstable-pagination
            # bug, which only ever reproduces on a machine with real data.
            .order_by(ordering, Person.id.desc())
        )
        count = (
            select(func.count()).select_from(Person).where(Person.deleted_at.is_(None), *filters)
        )
        # One statement: the total rides on each row (M8; ``windowed.py``).
        rows, total = await fetch_rows(self.session, query, params=params, count=count)
        return [
            PersonWithCounts(
                person=person, session_count=int(sessions), message_count=int(messages)
            )
            for person, sessions, messages in rows
        ], total

    async def counts_for(self, person_id: uuid.UUID) -> tuple[int, int]:
        """Session and message totals for one person."""
        query = select(
            func.count(ConversationSession.id),
            func.coalesce(func.sum(ConversationSession.message_count), 0),
        ).where(
            ConversationSession.person_id == person_id,
            ConversationSession.deleted_at.is_(None),
        )
        sessions, messages = (await self.session.execute(query)).one()
        return int(sessions), int(messages)


def _escape_like(value: str) -> str:
    """Neutralise LIKE metacharacters in user input."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
