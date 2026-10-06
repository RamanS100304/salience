"""Reviewer note use cases (M5a).

**Who may do what (ADR-044).** Reading a turn's notes, and adding one, needs
exactly the reach that reading the turn needs — so a Reviewer, who reads every
subject and writes none, annotates every subject. Editing or deleting a note
needs one thing more: having written it, or holding ``NOTE_MODERATE`` (an
Admin). Both decisions are ``ConversationAccessPolicy``'s; this service only
asks.

**Edits are serialised and checked.** An edit locks the note's row and must
name the revision it was made against. If someone else's edit landed first,
the second is refused with 409 ``NOTE_REVISION_CONFLICT`` rather than written
over the first — and either way, the replaced body is kept as a revision.

**The audit trail never holds a note's text** — only that a note was written,
edited or deleted, where, and by whom. The text is research data, behind the
same access rule as the turn; the audit log is a second copy readable by
whoever administers the system.
"""

from __future__ import annotations

import uuid

from app.core.context import RequestContext
from app.core.exceptions import ConflictError, NotFoundError
from app.core.pagination import Page, PageParams
from app.models.audit_log import AuditAction
from app.models.message import Message
from app.models.reviewer_note import ReviewerNote, ReviewerNoteRevision
from app.models.user import User
from app.repositories.protocols import (
    MessageRepositoryProtocol,
    NoteEditStamp,
    ReviewerNoteRepositoryProtocol,
)
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.annotation import (
    Annotator,
    ReviewerNoteCreate,
    ReviewerNoteRead,
    ReviewerNoteRevisionRead,
    ReviewerNoteUpdate,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from app.services.turns import readable_turn


class NoteService:
    def __init__(
        self,
        *,
        notes: ReviewerNoteRepositoryProtocol,
        messages: MessageRepositoryProtocol,
        session_service: SessionService,
        audit: AuditService,
        uow: UnitOfWork,
    ) -> None:
        self._notes = notes
        self._messages = messages
        self._session_service = session_service
        self._audit = audit
        self._uow = uow

    # --------------------------------------------------------------- reads --
    async def list_for_message(
        self, message_id: uuid.UUID, actor: User, params: PageParams
    ) -> Page[ReviewerNoteRead]:
        """A turn's thread, oldest first — readable by whoever may read the turn."""
        message = await self._readable_message(message_id, actor)
        rows, total = await self._notes.page_for_message(message.id, params)
        return Page[ReviewerNoteRead].build(
            items=[_to_read(row) for row in rows], params=params, total_items=total
        )

    async def revisions(
        self, note_id: uuid.UUID, actor: User, params: PageParams
    ) -> Page[ReviewerNoteRevisionRead]:
        """The bodies a note has had before its current one, oldest first."""
        note = await self._readable_note(note_id, actor, lock=False)
        rows, total = await self._notes.page_revisions(note.id, params)
        return Page[ReviewerNoteRevisionRead].build(
            items=[_revision_to_read(row) for row in rows], params=params, total_items=total
        )

    # -------------------------------------------------------------- writes --
    async def create(
        self,
        message_id: uuid.UUID,
        data: ReviewerNoteCreate,
        actor: User,
        context: RequestContext,
    ) -> ReviewerNoteRead:
        """Add a note to a turn. Allowed on a CLOSED conversation.

        ADR-029 closes a conversation's *transcript*. A note changes nothing
        in it — it is a judgement recorded beside it — and reviewing a
        conversation after it has ended is the ordinary case, not the exception.
        """
        message = await self._readable_message(message_id, actor)
        note = await self._notes.add(
            ReviewerNote(
                message_id=message.id,
                author_id=actor.id,
                body=data.body,
                revision=1,
                edited_by=None,
                edited_at=None,
                deleted_at=None,
            )
        )
        await self._audit.record(
            action=AuditAction.NOTE_CREATED,
            context=context,
            actor_id=actor.id,
            entity_type="reviewer_note",
            entity_id=note.id,
            changes={"message_id": str(message.id), "session_id": str(message.session_id)},
        )
        await self._uow.commit()
        return _to_read(note, author=actor)

    async def update(
        self,
        note_id: uuid.UUID,
        data: ReviewerNoteUpdate,
        actor: User,
        context: RequestContext,
    ) -> ReviewerNoteRead:
        """Edit a note's body, keeping the old one as a revision."""
        note = await self._manageable_note(note_id, actor)
        if data.revision != note.revision:
            raise ConflictError(
                f"This note has been edited since revision {data.revision}; it is now at "
                f"revision {note.revision}. Reload it and edit again.",
                code="NOTE_REVISION_CONFLICT",
            )
        if data.body == note.body:
            return _to_read(note)

        stamp = await self._notes.apply_edit(note, body=data.body, editor_id=actor.id)
        await self._audit.record(
            action=AuditAction.NOTE_UPDATED,
            context=context,
            actor_id=actor.id,
            entity_type="reviewer_note",
            entity_id=note.id,
            changes={"message_id": str(note.message_id), "revision": stamp.revision},
        )
        await self._uow.commit()
        return _edited(note, body=data.body, editor=actor, stamp=stamp)

    async def delete(self, note_id: uuid.UUID, actor: User, context: RequestContext) -> None:
        """Soft delete (ADR-044). Its revisions stay, and so does the audit trail's link."""
        note = await self._manageable_note(note_id, actor)
        await self._notes.mark_deleted(note.id)
        await self._audit.record(
            action=AuditAction.NOTE_DELETED,
            context=context,
            actor_id=actor.id,
            entity_type="reviewer_note",
            entity_id=note.id,
            changes={
                "message_id": str(note.message_id),
                "revision": note.revision,
                "author_id": str(note.author_id),
            },
        )
        await self._uow.commit()

    # ----------------------------------------------------------- internals --
    async def _readable_message(self, message_id: uuid.UUID, actor: User) -> Message:
        return await readable_turn(self._messages, self._session_service, message_id, actor)

    async def _readable_note(self, note_id: uuid.UUID, actor: User, *, lock: bool) -> ReviewerNote:
        """A live note on a turn the caller may read, or the same 404 either way."""
        note = await self._notes.get_in_context(note_id, lock=lock)
        if note is None:
            raise NotFoundError.for_entity("Note", note_id)
        try:
            self._session_service.check_readable(note.message.session, actor)
        except NotFoundError:
            # The note's own identifier, not its conversation's: a caller who
            # may not see the turn learns nothing about which turn it was.
            raise NotFoundError.for_entity("Note", note_id) from None
        return note

    async def _manageable_note(self, note_id: uuid.UUID, actor: User) -> ReviewerNote:
        """A note the caller may read *and* change, locked for the change."""
        note = await self._readable_note(note_id, actor, lock=True)
        ConversationAccessPolicy.assert_note_manageable(note.author_id, actor)
        return note


def _annotator(user: User) -> Annotator:
    return Annotator(id=user.id, full_name=user.full_name, role=user.role)


def _to_read(note: ReviewerNote, *, author: User | None = None) -> ReviewerNoteRead:
    """The wire shape of a note whose author (and editor, if any) are loaded.

    ``author`` is passed for a note this request created, whose relationship
    was never loaded because the author is the caller.
    """
    editor = None if note.edited_by is None else note.editor
    return ReviewerNoteRead(
        id=note.id,
        message_id=note.message_id,
        body=note.body,
        author=_annotator(author or note.author),
        revision=note.revision,
        edited_by=None if editor is None else _annotator(editor),
        edited_at=note.edited_at,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


def _edited(
    note: ReviewerNote, *, body: str, editor: User, stamp: NoteEditStamp
) -> ReviewerNoteRead:
    """The note as an edit left it, from the loaded row and what the edit returned."""
    return ReviewerNoteRead(
        id=note.id,
        message_id=note.message_id,
        body=body,
        author=_annotator(note.author),
        revision=stamp.revision,
        edited_by=_annotator(editor),
        edited_at=stamp.edited_at,
        created_at=note.created_at,
        updated_at=stamp.updated_at,
    )


def _revision_to_read(row: ReviewerNoteRevision) -> ReviewerNoteRevisionRead:
    return ReviewerNoteRevisionRead(
        revision=row.revision,
        body=row.body,
        written_by=_annotator(row.writer),
        written_at=row.written_at,
        superseded_at=row.superseded_at,
    )
