"""In-memory doubles for the M5a annotation repositories.

Same contract as the other fakes: each satisfies its protocol and reproduces the
behaviour that matters, including the parts PostgreSQL enforces —

* a deleted note, a note on a deleted turn, or a note in a deleted conversation
  is not found, as the real join filters it;
* a note's replaced body becomes a revision, numbered, and revisions are never
  rewritten;
* a vocabulary's names are unique ignoring case (``CITEXT``);
* a tag can be applied only by its owner (the composite foreign key), so
  ``replace_on_message`` never touches another owner's rows and reports which
  requested tags the owner actually holds.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.enums import TagColor
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.models.reviewer_note import ReviewerNote, ReviewerNoteRevision
from app.models.tag import Tag
from app.models.user import User
from app.repositories.protocols import (
    AnnotationSummary,
    AppliedTagRow,
    NoteEditStamp,
    TagReplacement,
)
from tests.factories.conversation_fakes import FakeMessageRepository


def _now() -> datetime:
    return datetime.now(UTC)


class Directory:
    """The users a fake can name — what the real queries join to ``users`` for."""

    def __init__(self, users: Sequence[User] = ()) -> None:
        self.users: dict[uuid.UUID, User] = {user.id: user for user in users}

    def add(self, user: User) -> User:
        self.users[user.id] = user
        return user

    def __getitem__(self, user_id: uuid.UUID) -> User:
        return self.users[user_id]


# --------------------------------------------------------------------- notes --
class FakeNoteRepository:
    def __init__(self, messages: FakeMessageRepository, directory: Directory) -> None:
        self.messages = messages
        self.directory = directory
        self.notes: list[ReviewerNote] = []
        self.revisions: list[ReviewerNoteRevision] = []
        #: Every note locked through ``get_in_context(lock=True)``, in order.
        self.locks: list[uuid.UUID] = []

    async def add(self, entity: ReviewerNote) -> ReviewerNote:
        entity.id = entity.id or uuid7()
        entity.created_at = entity.updated_at = _now()
        self.notes.append(entity)
        return entity

    async def get_in_context(
        self, note_id: uuid.UUID, *, lock: bool = False
    ) -> ReviewerNote | None:
        note = next((n for n in self.notes if n.id == note_id and n.deleted_at is None), None)
        if note is None:
            return None
        message = await self.messages.get_with_session(note.message_id)
        if message is None:
            return None
        if lock:
            self.locks.append(note_id)
        note.message = message
        note.author = self.directory[note.author_id]
        note.editor = None if note.edited_by is None else self.directory[note.edited_by]
        return note

    async def page_for_message(
        self, message_id: uuid.UUID, params: PageParams
    ) -> tuple[list[ReviewerNote], int]:
        rows = sorted(
            (n for n in self.notes if n.message_id == message_id and n.deleted_at is None),
            key=lambda n: (n.created_at, n.id),
        )
        for note in rows:
            note.author = self.directory[note.author_id]
            note.editor = None if note.edited_by is None else self.directory[note.edited_by]
        return rows[params.offset : params.offset + params.limit], len(rows)

    async def page_revisions(
        self, note_id: uuid.UUID, params: PageParams
    ) -> tuple[list[ReviewerNoteRevision], int]:
        rows = sorted((r for r in self.revisions if r.note_id == note_id), key=lambda r: r.revision)
        for row in rows:
            row.writer = self.directory[row.written_by]
        return rows[params.offset : params.offset + params.limit], len(rows)

    async def apply_edit(
        self, note: ReviewerNote, *, body: str, editor_id: uuid.UUID
    ) -> NoteEditStamp:
        assert not any(
            r.note_id == note.id and r.revision == note.revision for r in self.revisions
        ), "revision numbers are unique per note"
        self.revisions.append(
            ReviewerNoteRevision(
                id=uuid7(),
                note_id=note.id,
                revision=note.revision,
                body=note.body,
                written_by=note.edited_by or note.author_id,
                written_at=note.edited_at or note.created_at,
                superseded_at=_now(),
            )
        )
        stamp = NoteEditStamp(revision=note.revision + 1, edited_at=_now(), updated_at=_now())
        # The fake's row is its database, so it moves; the service must answer
        # from the stamp, as the real repository leaves the loaded row alone.
        note.body = body
        note.revision = stamp.revision
        note.edited_by = editor_id
        note.edited_at = stamp.edited_at
        note.updated_at = stamp.updated_at
        return stamp

    async def mark_deleted(self, note_id: uuid.UUID) -> None:
        for note in self.notes:
            if note.id == note_id and note.deleted_at is None:
                note.deleted_at = _now()


# ---------------------------------------------------------------------- tags --
@dataclass
class _Applied:
    message_id: uuid.UUID
    tag_id: uuid.UUID
    tagged_by: uuid.UUID
    created_at: datetime


class FakeTagRepository:
    def __init__(self) -> None:
        self.tags: list[Tag] = []
        self.applied: list[_Applied] = []

    async def page_for_owner(
        self, owner_id: uuid.UUID, params: PageParams, *, search: str | None = None
    ) -> tuple[list[Tag], int]:
        rows = [t for t in self.tags if t.owner_id == owner_id]
        if search:
            rows = [t for t in rows if search.lower() in t.name.lower()]
        rows.sort(key=lambda t: (t.name.lower(), t.id))
        return rows[params.offset : params.offset + params.limit], len(rows)

    async def try_add(self, *, owner_id: uuid.UUID, name: str, color: TagColor) -> Tag | None:
        if any(t.owner_id == owner_id and t.name.lower() == name.lower() for t in self.tags):
            return None
        now = _now()
        tag = Tag(
            id=uuid7(), owner_id=owner_id, name=name, color=color, created_at=now, updated_at=now
        )
        self.tags.append(tag)
        return tag

    async def replace_on_message(
        self, *, message_id: uuid.UUID, owner_id: uuid.UUID, tag_ids: Sequence[uuid.UUID]
    ) -> TagReplacement:
        owned = frozenset(
            t.id for t in self.tags if t.owner_id == owner_id and t.id in set(tag_ids)
        )
        mine = [a for a in self.applied if a.message_id == message_id and a.tagged_by == owner_id]
        removed = [a.tag_id for a in mine if a.tag_id not in owned]
        self.applied = [a for a in self.applied if not (a in mine and a.tag_id in removed)]
        present = {a.tag_id for a in mine}
        added = [tag_id for tag_id in owned if tag_id not in present]
        for tag_id in added:
            self.applied.append(_Applied(message_id, tag_id, owner_id, _now()))
        return TagReplacement(
            owned=owned,
            removed=tuple(sorted(removed, key=str)),
            added=tuple(sorted(added, key=str)),
        )


class FakeAnnotationReader:
    """The transcript's annotation read, over the two fakes above."""

    def __init__(
        self, notes: FakeNoteRepository, tags: FakeTagRepository, directory: Directory
    ) -> None:
        self.notes = notes
        self.tags = tags
        self.directory = directory

    async def summaries(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, AnnotationSummary]:
        by_id = {t.id: t for t in self.tags.tags}
        result: dict[uuid.UUID, AnnotationSummary] = {}
        for message_id in message_ids:
            count = sum(
                1 for n in self.notes.notes if n.message_id == message_id and n.deleted_at is None
            )
            rows = []
            for applied in sorted(
                (a for a in self.tags.applied if a.message_id == message_id),
                key=lambda a: (a.created_at, by_id[a.tag_id].name),
            ):
                tag = by_id[applied.tag_id]
                tagger = self.directory[applied.tagged_by]
                rows.append(
                    AppliedTagRow(
                        tag_id=tag.id,
                        name=tag.name,
                        color=tag.color,
                        tagged_at=applied.created_at,
                        tagger_id=tagger.id,
                        tagger_name=tagger.full_name,
                        tagger_role=tagger.role,
                    )
                )
            result[message_id] = AnnotationSummary(note_count=count, tags=tuple(rows))
        return result
