"""TagService rules, against in-memory repositories.

Whose vocabulary each role tags with (ADR-045), what "replace the set" replaces
and — just as important — what it leaves alone, and what is refused. The races,
and the foreign key that makes "only the owner applies a tag" a database rule,
are in ``tests/integration/test_annotation_flow.py``.
"""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.core.enums import SessionStatus, TagColor
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.models.user import User
from app.schemas.annotation import MAX_TAGS_PER_MESSAGE, MessageTagsUpdate, TagCreate
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from app.services.tag_service import TagService
from tests.factories.annotation_fakes import (
    Directory,
    FakeAnnotationReader,
    FakeNoteRepository,
    FakeTagRepository,
)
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


class World:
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
        self.tags = FakeTagRepository()
        notes = FakeNoteRepository(self.messages, self.directory)
        self.audit_repo = FakeAuditRepository()
        self.uow = FakeUnitOfWork()
        audit = AuditService(self.audit_repo)
        self.service = TagService(
            tags=self.tags,
            messages=self.messages,
            annotations=FakeAnnotationReader(notes, self.tags, self.directory),
            session_service=SessionService(sessions, persons, audit, self.uow),  # type: ignore[arg-type]
            audit=audit,
            uow=self.uow,
        )

    async def tag(self, owner: User, name: str, color: TagColor = TagColor.SLATE) -> uuid.UUID:
        return (await self.service.create(TagCreate(name=name, color=color), owner, SYSTEM)).id

    async def apply(self, who: User, *tag_ids: uuid.UUID) -> list[tuple[str, uuid.UUID]]:
        result = await self.service.replace_on_message(
            self.turn.id, MessageTagsUpdate(tag_ids=list(tag_ids)), who, SYSTEM
        )
        return [(t.name, t.tagged_by.id) for t in result.tags]


# -------------------------------------------------------------- vocabulary --
class TestVocabularies:
    @pytest.mark.parametrize("who", ["owner", "reviewer", "admin"])
    async def test_every_role_owns_a_vocabulary(self, who: str) -> None:
        """A Reviewer owns no subjects, but a vocabulary is not subject data."""
        world = World()
        user: User = getattr(world, who)

        await world.tag(user, "Escalation", TagColor.AMBER)
        page = await world.service.vocabulary(user, PageParams())

        assert [(t.name, t.color) for t in page.items] == [("Escalation", TagColor.AMBER)]

    async def test_a_vocabulary_is_private_to_its_owner(self) -> None:
        world = World()
        await world.tag(world.owner, "Owner's")
        await world.tag(world.reviewer, "Reviewer's")

        owner = await world.service.vocabulary(world.owner, PageParams())
        reviewer = await world.service.vocabulary(world.reviewer, PageParams())

        assert [t.name for t in owner.items] == ["Owner's"]
        assert [t.name for t in reviewer.items] == ["Reviewer's"]

    async def test_names_are_unique_per_owner_ignoring_case(self) -> None:
        world = World()
        await world.tag(world.owner, "Crisis")

        with pytest.raises(ConflictError) as caught:
            await world.tag(world.owner, "crisis")
        await world.tag(world.reviewer, "crisis")

        assert caught.value.code == "TAG_NAME_TAKEN"

    async def test_search_narrows_by_part_of_a_name(self) -> None:
        world = World()
        for name in ("Escalation", "De-escalation", "Sleep"):
            await world.tag(world.owner, name)

        page = await world.service.vocabulary(world.owner, PageParams(), search="ESCAL")

        assert [t.name for t in page.items] == ["De-escalation", "Escalation"]

    async def test_creating_a_tag_is_audited_without_its_name(self) -> None:
        world = World()
        tag_id = await world.tag(world.reviewer, "Suicidal ideation", TagColor.PURPLE)

        (entry,) = world.audit_repo.entries
        assert (entry.action, entry.entity_id) == (AuditAction.TAG_CREATED, tag_id)
        assert entry.changes == {"color": "PURPLE"}


# ----------------------------------------------------------------- applying --
class TestReplacingTags:
    async def test_the_caller_sets_their_own_tags(self) -> None:
        world = World()
        a = await world.tag(world.reviewer, "A")
        b = await world.tag(world.reviewer, "B")

        assert sorted(await world.apply(world.reviewer, a, b)) == [
            ("A", world.reviewer.id),
            ("B", world.reviewer.id),
        ]
        assert await world.apply(world.reviewer, b) == [("B", world.reviewer.id)]
        assert await world.apply(world.reviewer) == []

    async def test_replacing_my_tags_never_touches_anyone_elses(self) -> None:
        """The reason vocabularies are personal: one annotator's PUT cannot erase
        another's judgement."""
        world = World()
        mine = await world.tag(world.owner, "Researcher")
        theirs = await world.tag(world.reviewer, "Reviewer")
        await world.apply(world.reviewer, theirs)

        await world.apply(world.owner, mine)
        after = await world.apply(world.owner)

        assert after == [("Reviewer", world.reviewer.id)]

    async def test_someone_elses_tag_is_refused_like_an_unknown_one(self) -> None:
        world = World()
        mine = await world.tag(world.owner, "Mine")
        theirs = await world.tag(world.reviewer, "Theirs")

        with pytest.raises(ValidationFailedError) as caught:
            await world.apply(world.owner, mine, theirs, uuid.uuid4())

        assert caught.value.code == "UNKNOWN_TAGS"
        assert [e["field"] for e in caught.value.errors] == ["body.tag_ids.1", "body.tag_ids.2"]
        assert world.uow.rollbacks == 1
        assert world.uow.commits == 2, "only the two tag creations"

    async def test_the_turn_is_locked_before_its_tags_change(self) -> None:
        world = World()
        a = await world.tag(world.owner, "A")

        await world.apply(world.owner, a)

        assert world.messages.locks == [world.turn.id]

    async def test_a_change_is_audited_by_tag_id_and_no_change_is_not_audited(self) -> None:
        world = World()
        a = await world.tag(world.owner, "Private judgement")
        await world.apply(world.owner, a)
        await world.apply(world.owner, a)

        tagged = [e for e in world.audit_repo.entries if e.action == AuditAction.MESSAGE_TAGGED]
        (entry,) = tagged
        assert entry.entity_id == world.turn.id
        assert entry.changes["added"] == [str(a)]
        assert entry.changes["removed"] == []
        assert "Private judgement" not in str(entry.changes)

    async def test_a_reviewer_tags_a_closed_conversation(self) -> None:
        world = World(status=SessionStatus.CLOSED)
        a = await world.tag(world.reviewer, "Reviewed")

        assert await world.apply(world.reviewer, a) == [("Reviewed", world.reviewer.id)]

    async def test_a_second_researcher_cannot_find_the_turn(self) -> None:
        world = World()
        a = await world.tag(world.stranger, "Nosy")

        with pytest.raises(NotFoundError) as caught:
            await world.apply(world.stranger, a)

        assert caught.value.code == "MESSAGE_NOT_FOUND"


class TestTheRequestShape:
    def test_a_repeated_tag_is_a_client_error(self) -> None:
        tag_id = uuid.uuid4()
        with pytest.raises(ValidationError):
            MessageTagsUpdate(tag_ids=[tag_id, tag_id])

    def test_the_set_is_bounded(self) -> None:
        with pytest.raises(ValidationError):
            MessageTagsUpdate(tag_ids=[uuid.uuid4() for _ in range(MAX_TAGS_PER_MESSAGE + 1)])

    def test_a_name_is_trimmed_and_must_say_something(self) -> None:
        assert TagCreate(name="  Escalation  ").name == "Escalation"
        with pytest.raises(ValidationError):
            TagCreate(name="   ")
