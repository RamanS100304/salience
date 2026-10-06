"""Data access for the Message entity."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select

from app.core.exceptions import ValidationFailedError
from app.core.pagination import CursorParams
from app.models.message import Message
from app.repositories.base import BaseRepository


class MessageRepository(BaseRepository[Message]):
    model = Message

    async def max_sequence_no(self, session_id: uuid.UUID) -> int:
        """The highest sequence number ever used in this session, or 0.

        Deliberately counts soft-deleted rows. A deleted message keeps its place
        in the transcript (see the unique constraint in ``models/message.py``),
        so reissuing its number would let a new message occupy a position an
        earlier report already described.
        """
        query = select(func.coalesce(func.max(Message.sequence_no), 0)).where(
            Message.session_id == session_id
        )
        return int((await self.session.execute(query)).scalar_one())

    async def count_live(self, session_id: uuid.UUID) -> int:
        """Messages currently visible in the transcript."""
        query = (
            select(func.count())
            .select_from(Message)
            .where(Message.session_id == session_id, Message.deleted_at.is_(None))
        )
        return int((await self.session.execute(query)).scalar_one())

    async def get_by_idempotency_key(self, *, session_id: uuid.UUID, key: str) -> Message | None:
        """The message a previous request with this key already created.

        Includes soft-deleted rows: a retry of a request whose result was later
        deleted must not resurrect the message under a new identifier. The key
        was spent, and the correct answer is the row it produced.
        """
        query = (
            select(Message)
            .where(Message.session_id == session_id, Message.idempotency_key == key)
            .limit(1)
        )
        return (await self.session.execute(query)).scalar_one_or_none()

    async def get_range(
        self, *, session_id: uuid.UUID, first_sequence_no: int, count: int
    ) -> list[Message]:
        """``count`` consecutive turns from ``first_sequence_no``, deleted ones included.

        Used to check an import replay (ADR-027, extended in M4). Soft-deleted
        rows are included for the same reason ``get_by_idempotency_key``
        includes them: the request that spent the key created those rows, and
        deleting one afterwards does not make the key reusable.
        """
        query = (
            select(Message)
            .where(
                Message.session_id == session_id,
                Message.sequence_no >= first_sequence_no,
                Message.sequence_no < first_sequence_no + count,
            )
            .order_by(Message.sequence_no.asc())
        )
        return list((await self.session.execute(query)).scalars().all())

    async def page_transcript(
        self, *, session_id: uuid.UUID, params: CursorParams
    ) -> tuple[list[Message], str | None]:
        """One slice of a transcript in reading order, with the next cursor.

        Keyset pagination on ``sequence_no``, which is unique within a session
        and never reused — so the cursor is stable even while the conversation
        is being appended to. Offset pagination over an append-only feed
        silently repeats or skips rows the moment a message lands mid-scroll,
        which is precisely the situation the composer creates.

        One row beyond the requested limit is fetched and discarded. That is how
        ``has_more`` is answered without a second ``COUNT(*)`` over the whole
        transcript on every slice.
        """
        query = (
            select(Message)
            .where(Message.session_id == session_id, Message.deleted_at.is_(None))
            .order_by(Message.sequence_no.asc())
            .limit(params.limit + 1)
        )

        payload = params.decode()
        if payload is not None:
            after = payload.get("after")
            # ``bool`` is a subclass of ``int``; a cursor of ``{"after": true}``
            # must not silently become ``sequence_no > 1``.
            if not isinstance(after, int) or isinstance(after, bool):
                raise ValidationFailedError("cursor is malformed")
            query = query.where(Message.sequence_no > after)

        rows = list((await self.session.execute(query)).scalars().all())

        if len(rows) <= params.limit:
            return rows, None

        page = rows[: params.limit]
        return page, CursorParams.encode({"after": page[-1].sequence_no})

    async def add_all(self, messages: Sequence[Message]) -> list[Message]:
        """Insert a whole transcript in one flush.

        ``add_all`` plus a single flush rather than a loop of ``add``: an import
        of several hundred turns should be one round trip's worth of statements,
        not several hundred.
        """
        self.session.add_all(messages)
        await self.session.flush()
        return list(messages)
