"""Data access for reviewer notes and their revisions (M5a)."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, insert, select, update
from sqlalchemy.orm import contains_eager, joinedload

from app.core.pagination import PageParams
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.reviewer_note import ReviewerNote, ReviewerNoteRevision
from app.repositories.base import BaseRepository
from app.repositories.protocols import NoteEditStamp
from app.repositories.windowed import fetch_page


class ReviewerNoteRepository(BaseRepository[ReviewerNote]):
    model = ReviewerNote

    # ----------------------------------------------------------------- reads --
    async def get_in_context(
        self, note_id: uuid.UUID, *, lock: bool = False
    ) -> ReviewerNote | None:
        """A live note with everything needed to authorize and answer, in one statement.

        Its turn, that turn's conversation and subject (for the read check),
        and its author and editor (for the answer). A note on a deleted turn or
        in a deleted conversation is ``None``, as if it were gone itself.

        With ``lock``, the note's row — and only that row — is locked
        ``FOR UPDATE``, which is what serialises two edits of one note.
        ``OF reviewer_notes`` because PostgreSQL refuses to lock the nullable
        side of the outer joins that load the editor and the subject.
        """
        query = (
            select(ReviewerNote)
            .join(ReviewerNote.message)
            .join(Message.session)
            .where(
                ReviewerNote.id == note_id,
                ReviewerNote.deleted_at.is_(None),
                Message.deleted_at.is_(None),
                ConversationSession.deleted_at.is_(None),
            )
            .options(
                contains_eager(ReviewerNote.message).contains_eager(Message.session),
                joinedload(ReviewerNote.author),
                joinedload(ReviewerNote.editor),
            )
        )
        if lock:
            query = query.with_for_update(of=ReviewerNote)
        return (await self.session.execute(query)).unique().scalar_one_or_none()

    async def page_for_message(
        self, message_id: uuid.UUID, params: PageParams
    ) -> tuple[list[ReviewerNote], int]:
        """One page of a turn's thread, oldest first, with authors and editors."""
        live = (ReviewerNote.message_id == message_id, ReviewerNote.deleted_at.is_(None))
        query: Select[tuple[ReviewerNote]] = (
            select(ReviewerNote)
            .where(*live)
            .options(joinedload(ReviewerNote.author), joinedload(ReviewerNote.editor))
            .order_by(ReviewerNote.created_at.asc(), ReviewerNote.id.asc())
        )
        count = select(func.count()).select_from(ReviewerNote).where(*live)
        return await fetch_page(self.session, query, params=params, count=count)

    async def page_revisions(
        self, note_id: uuid.UUID, params: PageParams
    ) -> tuple[list[ReviewerNoteRevision], int]:
        """One page of the bodies a note has had, oldest first, with their writers."""
        query: Select[tuple[ReviewerNoteRevision]] = (
            select(ReviewerNoteRevision)
            .where(ReviewerNoteRevision.note_id == note_id)
            .options(joinedload(ReviewerNoteRevision.writer))
            .order_by(ReviewerNoteRevision.revision.asc())
        )
        count = (
            select(func.count())
            .select_from(ReviewerNoteRevision)
            .where(ReviewerNoteRevision.note_id == note_id)
        )
        return await fetch_page(self.session, query, params=params, count=count)

    # ---------------------------------------------------------------- writes --
    async def apply_edit(
        self, note: ReviewerNote, *, body: str, editor_id: uuid.UUID
    ) -> NoteEditStamp:
        """Keep the current body as a revision, then replace it. Two statements.

        The caller holds the row lock from ``get_in_context(lock=True)``, so
        ``note.revision`` and ``note.body`` are the current ones and the next
        revision number is free. The update answers through ``RETURNING`` and is
        written with Core, so the loaded ``note`` is left untouched rather than
        refreshed — its relationships stay loaded for the caller.
        """
        await self.session.execute(
            insert(ReviewerNoteRevision).values(
                note_id=note.id,
                revision=note.revision,
                body=note.body,
                written_by=note.edited_by or note.author_id,
                written_at=note.edited_at or note.created_at,
            )
        )
        stamp = (
            await self.session.execute(
                update(ReviewerNote)
                .where(ReviewerNote.id == note.id)
                .values(
                    body=body,
                    revision=ReviewerNote.revision + 1,
                    edited_by=editor_id,
                    edited_at=func.now(),
                    updated_at=func.now(),
                )
                .returning(ReviewerNote.revision, ReviewerNote.edited_at, ReviewerNote.updated_at)
                .execution_options(synchronize_session=False)
            )
        ).one()
        revision, edited_at, updated_at = stamp
        return NoteEditStamp(revision=revision, edited_at=edited_at, updated_at=updated_at)

    async def mark_deleted(self, note_id: uuid.UUID) -> None:
        """Soft delete (ADR-007, ADR-044), in one statement and without a read-back."""
        await self.session.execute(
            update(ReviewerNote)
            .where(ReviewerNote.id == note_id, ReviewerNote.deleted_at.is_(None))
            .values(deleted_at=func.now(), updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
