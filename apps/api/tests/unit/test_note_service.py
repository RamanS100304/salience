"""NoteService rules, against in-memory repositories.

Who may read, write, edit and delete a note — every role, including the
Reviewer and a second Researcher — what an edit keeps, and what the audit trail
is never told. The real-database versions of the concurrency rules, and of the
trigger that keeps revisions append-only, are in
``tests/integration/test_annotation_flow.py``.
"""

from __future__ import annotations

import uuid

import pytest

from app.core.enums import SessionStatus
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.models.user import User
from app.schemas.annotation import ReviewerNoteCreate, ReviewerNoteUpdate
from app.services.audit_service import AuditService
from app.services.note_service import NoteService
from app.services.session_service import SessionService
from tests.factories.annotation_fakes import Directory, FakeNoteRepository
from tests.factories.conversation_builders import (
    SYSTEM,
    make_message,
    make_person,
    make_session,
    make_user,
)
from tests.factories.conversation_fakes import (
    FakeConversationSessionRepository,
    FakeMessageRepository,
    FakePersonRepository,
)
from tests.factories.fakes import FakeAuditRepository, FakeUnitOfWork

SECRET = "The subject mentions a plan; flag for the clinical lead."


class World:
    """A researcher's subject with one turn, and every kind of caller."""

    def __init__(self, *, status: SessionStatus = SessionStatus.ACTIVE) -> None:
        self.owner = make_user()
        self.reviewer = make_user(role=Role.REVIEWER)
        self.admin = make_user(role=Role.ADMIN)
        self.stranger = make_user()
        self.directory = Directory([self.owner, self.reviewer, self.admin, self.stranger])

        self.person = make_person(owner=self.owner)
        self.session = make_session(person=self.person, status=status)
        self.turn = make_message(session=self.session, sequence_no=1)

        persons = FakePersonRepository([self.person])
        sessions = FakeConversationSessionRepository(
            [self.session],  # type: ignore[list-item]
            persons=persons,  # type: ignore[arg-type]
        )
        self.messages = FakeMessageRepository([self.turn], sessions=sessions)
        self.notes = FakeNoteRepository(self.messages, self.directory)
        self.audit_repo = FakeAuditRepository()
        self.uow = FakeUnitOfWork()
        audit = AuditService(self.audit_repo)
        self.service = NoteService(
            notes=self.notes,
            messages=self.messages,
            session_service=SessionService(sessions, persons, audit, self.uow),  # type: ignore[arg-type]
            audit=audit,
            uow=self.uow,
        )

    async def note(self, author: User, body: str = SECRET) -> uuid.UUID:
        created = await self.service.create(
            self.turn.id, ReviewerNoteCreate(body=body), author, SYSTEM
        )
        return created.id


# ------------------------------------------------------------------- write --
class TestWritingANote:
    @pytest.mark.parametrize("who", ["owner", "reviewer", "admin"])
    async def test_every_role_that_can_read_the_turn_can_annotate_it(self, who: str) -> None:
        world = World()
        author: User = getattr(world, who)

        note = await world.service.create(
            world.turn.id, ReviewerNoteCreate(body=SECRET), author, SYSTEM
        )

        assert note.body == SECRET
        assert note.author.id == author.id
        assert note.author.role is author.role
        assert (note.revision, note.edited_by, note.edited_at) == (1, None, None)
        assert world.uow.commits == 1

    async def test_a_second_researcher_cannot_find_the_turn(self) -> None:
        world = World()

        with pytest.raises(NotFoundError) as caught:
            await world.service.create(
                world.turn.id, ReviewerNoteCreate(body=SECRET), world.stranger, SYSTEM
            )

        assert caught.value.code == "MESSAGE_NOT_FOUND"
        assert world.notes.notes == []

    async def test_an_unknown_turn_and_a_hidden_one_answer_alike(self) -> None:
        world = World()
        with pytest.raises(NotFoundError) as unknown:
            await world.service.create(
                uuid.uuid4(), ReviewerNoteCreate(body=SECRET), world.owner, SYSTEM
            )
        with pytest.raises(NotFoundError) as hidden:
            await world.service.create(
                world.turn.id, ReviewerNoteCreate(body=SECRET), world.stranger, SYSTEM
            )
        assert unknown.value.code == hidden.value.code

    async def test_a_closed_conversation_can_still_be_annotated(self) -> None:
        """ADR-029 closes the transcript; a note changes nothing in it."""
        world = World(status=SessionStatus.CLOSED)

        note = await world.service.create(
            world.turn.id, ReviewerNoteCreate(body=SECRET), world.reviewer, SYSTEM
        )

        assert note.body == SECRET

    async def test_the_audit_trail_records_the_note_but_never_its_text(self) -> None:
        world = World()
        note_id = await world.note(world.reviewer)

        (entry,) = world.audit_repo.entries
        assert entry.action == AuditAction.NOTE_CREATED
        assert entry.entity_id == note_id
        assert entry.actor_id == world.reviewer.id
        assert SECRET not in str(entry.changes)
        assert entry.changes == {
            "message_id": str(world.turn.id),
            "session_id": str(world.session.id),
        }


# -------------------------------------------------------------------- read --
class TestReadingTheThread:
    async def test_the_thread_is_oldest_first_and_everyone_who_reads_the_turn_sees_it(
        self,
    ) -> None:
        world = World()
        first = await world.note(world.owner, "first")
        second = await world.note(world.reviewer, "second")

        for reader in (world.owner, world.reviewer, world.admin):
            page = await world.service.list_for_message(world.turn.id, reader, PageParams())
            assert [n.id for n in page.items] == [first, second]
            assert page.meta.total_items == 2

    async def test_a_second_researcher_cannot_read_the_thread(self) -> None:
        world = World()
        await world.note(world.owner)

        with pytest.raises(NotFoundError):
            await world.service.list_for_message(world.turn.id, world.stranger, PageParams())


# -------------------------------------------------------------------- edit --
class TestEditingANote:
    async def test_an_edit_keeps_the_old_body_as_a_revision(self) -> None:
        world = World()
        note_id = await world.note(world.reviewer, "first draft")

        edited = await world.service.update(
            note_id, ReviewerNoteUpdate(body="second draft", revision=1), world.reviewer, SYSTEM
        )

        assert (edited.body, edited.revision) == ("second draft", 2)
        assert edited.edited_by is not None
        assert edited.edited_by.id == world.reviewer.id
        assert edited.edited_at is not None
        history = await world.service.revisions(note_id, world.owner, PageParams())
        (kept,) = history.items
        assert (kept.revision, kept.body, kept.written_by.id) == (
            1,
            "first draft",
            world.reviewer.id,
        )

    async def test_every_revision_names_who_wrote_it(self) -> None:
        """An Admin may edit any note, so revision 2 may not be the author's."""
        world = World()
        note_id = await world.note(world.reviewer, "v1")
        await world.service.update(
            note_id, ReviewerNoteUpdate(body="v2", revision=1), world.admin, SYSTEM
        )
        await world.service.update(
            note_id, ReviewerNoteUpdate(body="v3", revision=2), world.reviewer, SYSTEM
        )

        history = await world.service.revisions(note_id, world.reviewer, PageParams())

        assert [(r.revision, r.body, r.written_by.id) for r in history.items] == [
            (1, "v1", world.reviewer.id),
            (2, "v2", world.admin.id),
        ]

    async def test_an_edit_against_an_old_revision_is_refused(self) -> None:
        world = World()
        note_id = await world.note(world.owner, "v1")
        await world.service.update(
            note_id, ReviewerNoteUpdate(body="v2", revision=1), world.owner, SYSTEM
        )

        with pytest.raises(ConflictError) as caught:
            await world.service.update(
                note_id, ReviewerNoteUpdate(body="stale", revision=1), world.owner, SYSTEM
            )

        assert caught.value.code == "NOTE_REVISION_CONFLICT"
        page = await world.service.list_for_message(world.turn.id, world.owner, PageParams())
        assert page.items[0].body == "v2"

    async def test_an_unchanged_body_is_not_a_revision(self) -> None:
        world = World()
        note_id = await world.note(world.owner, "same")
        commits = world.uow.commits

        result = await world.service.update(
            note_id, ReviewerNoteUpdate(body="same", revision=1), world.owner, SYSTEM
        )

        assert result.revision == 1
        assert world.notes.revisions == []
        assert world.uow.commits == commits

    async def test_the_note_is_locked_before_its_revision_is_checked(self) -> None:
        world = World()
        note_id = await world.note(world.owner)

        await world.service.update(
            note_id, ReviewerNoteUpdate(body="edited", revision=1), world.owner, SYSTEM
        )

        assert world.notes.locks == [note_id]

    @pytest.mark.parametrize("who", ["owner", "reviewer"])
    async def test_someone_else_may_not_edit_a_note(self, who: str) -> None:
        world = World()
        author, other = (
            (world.reviewer, world.owner) if who == "owner" else (world.owner, world.reviewer)
        )
        note_id = await world.note(author)

        with pytest.raises(AuthorizationError) as caught:
            await world.service.update(
                note_id, ReviewerNoteUpdate(body="mine now", revision=1), other, SYSTEM
            )

        assert caught.value.code == "NOT_NOTE_AUTHOR"

    async def test_an_admin_may_edit_any_note_and_is_named_as_its_editor(self) -> None:
        world = World()
        note_id = await world.note(world.reviewer)

        edited = await world.service.update(
            note_id, ReviewerNoteUpdate(body="moderated", revision=1), world.admin, SYSTEM
        )

        assert edited.author.id == world.reviewer.id
        assert edited.edited_by is not None
        assert edited.edited_by.id == world.admin.id

    async def test_a_second_researcher_cannot_even_find_the_note(self) -> None:
        world = World()
        note_id = await world.note(world.owner)

        with pytest.raises(NotFoundError) as caught:
            await world.service.update(
                note_id, ReviewerNoteUpdate(body="x", revision=1), world.stranger, SYSTEM
            )

        assert caught.value.code == "NOTE_NOT_FOUND"

    async def test_the_edit_audit_carries_the_revision_and_no_text(self) -> None:
        world = World()
        note_id = await world.note(world.owner, "v1")
        await world.service.update(
            note_id, ReviewerNoteUpdate(body=SECRET, revision=1), world.owner, SYSTEM
        )

        entry = world.audit_repo.entries[-1]
        assert entry.action == AuditAction.NOTE_UPDATED
        assert entry.changes == {"message_id": str(world.turn.id), "revision": 2}


# ------------------------------------------------------------------ delete --
class TestDeletingANote:
    async def test_a_deleted_note_leaves_the_thread_and_cannot_be_found(self) -> None:
        world = World()
        note_id = await world.note(world.owner)

        await world.service.delete(note_id, world.owner, SYSTEM)

        page = await world.service.list_for_message(world.turn.id, world.owner, PageParams())
        assert page.items == []
        assert world.notes.notes[0].deleted_at is not None, "soft, never hard (ADR-044)"
        with pytest.raises(NotFoundError):
            await world.service.delete(note_id, world.owner, SYSTEM)

    async def test_only_the_author_or_an_admin_may_delete(self) -> None:
        world = World()
        note_id = await world.note(world.reviewer)

        with pytest.raises(AuthorizationError):
            await world.service.delete(note_id, world.owner, SYSTEM)
        await world.service.delete(note_id, world.admin, SYSTEM)

        entry = world.audit_repo.entries[-1]
        assert entry.action == AuditAction.NOTE_DELETED
        assert entry.actor_id == world.admin.id
        assert entry.changes["author_id"] == str(world.reviewer.id)

    async def test_a_note_on_a_deleted_turn_is_gone_with_it(self) -> None:
        world = World()
        note_id = await world.note(world.owner)
        world.turn.deleted_at = world.turn.created_at

        with pytest.raises(NotFoundError):
            await world.service.revisions(note_id, world.owner, PageParams())
