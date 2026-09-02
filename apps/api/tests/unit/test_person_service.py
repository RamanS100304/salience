"""PersonService rules, against in-memory repositories."""

from __future__ import annotations

import pytest

from app.core.enums import PersonSort, SortDirection
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.schemas.person import PersonCreate, PersonUpdate
from app.services.access_policy import ConversationAccessPolicy
from app.services.audit_service import AuditService
from app.services.person_service import PersonService
from tests.factories.conversation_builders import (
    SYSTEM,
    make_person,
    make_user,
)
from tests.factories.conversation_fakes import (
    FakeConversationSessionRepository,
    FakePersonRepository,
)
from tests.factories.fakes import FakeAuditRepository, FakeUnitOfWork


def build(persons: list[object] | None = None) -> tuple[PersonService, dict[str, object]]:
    person_repo = FakePersonRepository(persons)  # type: ignore[arg-type]
    session_repo = FakeConversationSessionRepository(persons=person_repo)
    audit_repo = FakeAuditRepository()
    uow = FakeUnitOfWork()
    service = PersonService(person_repo, AuditService(audit_repo), uow)
    return service, {
        "persons": person_repo,
        "sessions": session_repo,
        "audit": audit_repo,
        "uow": uow,
    }


class TestCreate:
    async def test_the_owner_is_the_caller_not_the_request(self) -> None:
        """An endpoint that accepts an owner writes into someone else's dataset."""
        service, _ = build()
        actor = make_user(role=Role.RESEARCHER)

        created = await service.create(PersonCreate(code="Person A"), actor, SYSTEM)

        assert created.owner_id == actor.id
        assert created.session_count == 0
        assert created.message_count == 0

    async def test_it_audits_and_commits(self) -> None:
        service, ctx = build()
        actor = make_user()

        await service.create(PersonCreate(code="Person A"), actor, SYSTEM)

        audit = ctx["audit"]
        assert audit.actions() == [AuditAction.PERSON_CREATED]  # type: ignore[union-attr]
        assert ctx["uow"].commits == 1  # type: ignore[union-attr]

    async def test_a_duplicate_code_is_refused_with_the_field_named(self) -> None:
        service, _ = build()
        actor = make_user()
        await service.create(PersonCreate(code="Person A"), actor, SYSTEM)

        with pytest.raises(ConflictError) as exc:
            await service.create(PersonCreate(code="Person A"), actor, SYSTEM)

        assert exc.value.code == "PERSON_CODE_TAKEN"

    async def test_two_researchers_may_each_have_a_person_a(self) -> None:
        """Codes are pseudonyms within one researcher's work, not global names."""
        service, _ = build()
        first, second = make_user(), make_user()

        await service.create(PersonCreate(code="Person A"), first, SYSTEM)
        created = await service.create(PersonCreate(code="Person A"), second, SYSTEM)

        assert created.owner_id == second.id

    async def test_a_deleted_code_becomes_available_again(self) -> None:
        """Deletion is reversible, so the name it held has to be reusable."""
        service, _ = build()
        actor = make_user()
        first = await service.create(PersonCreate(code="Person A"), actor, SYSTEM)
        await service.delete(first.id, actor, SYSTEM)

        recreated = await service.create(PersonCreate(code="Person A"), actor, SYSTEM)

        assert recreated.id != first.id


class TestReadScope:
    async def test_a_researcher_cannot_read_another_researchers_subject(self) -> None:
        owner, intruder = make_user(), make_user()
        person = make_person(owner=owner)
        service, _ = build([person])

        with pytest.raises(NotFoundError):
            await service.get(person.id, intruder)

    async def test_the_refusal_is_404_not_403(self) -> None:
        """403 on a real id confirms the id is real. 404 tells the caller nothing."""
        owner, intruder = make_user(), make_user()
        person = make_person(owner=owner)
        service, _ = build([person])

        with pytest.raises(NotFoundError) as exc:
            await service.get(person.id, intruder)

        assert exc.value.status_code == 404

    async def test_a_reviewer_reads_every_subject(self) -> None:
        owner = make_user()
        reviewer = make_user(role=Role.REVIEWER)
        person = make_person(owner=owner)
        service, _ = build([person])

        assert (await service.get(person.id, reviewer)).id == person.id

    async def test_an_admin_reads_every_subject(self) -> None:
        owner = make_user()
        admin = make_user(role=Role.ADMIN)
        person = make_person(owner=owner)
        service, _ = build([person])

        assert (await service.get(person.id, admin)).id == person.id

    async def test_a_list_is_scoped_and_its_total_reflects_the_scope(self) -> None:
        """The scope is pushed into the query, so the count is the count of what
        the caller can see. Filtering after pagination would produce a total that
        does not match the rows."""
        owner, other = make_user(), make_user()
        service, _ = build(
            [
                make_person(owner=owner, code="A"),
                make_person(owner=owner, code="B"),
                make_person(owner=other, code="C"),
            ]
        )

        mine = await service.list_persons(params=PageParams(), actor=owner)
        assert mine.meta.total_items == 2
        assert {item.code for item in mine.items} == {"A", "B"}

        everything = await service.list_persons(
            params=PageParams(), actor=make_user(role=Role.REVIEWER)
        )
        assert everything.meta.total_items == 3

    async def test_search_matches_code_and_description(self) -> None:
        owner = make_user()
        service, _ = build(
            [
                make_person(owner=owner, code="Person A", description="control arm"),
                make_person(owner=owner, code="Person B", description="treatment arm"),
            ]
        )

        page = await service.list_persons(params=PageParams(), actor=owner, search="treatment")

        assert [item.code for item in page.items] == ["Person B"]

    async def test_sorting_is_by_a_known_column_not_a_request_string(self) -> None:
        owner = make_user()
        service, _ = build(
            [
                make_person(owner=owner, code="Charlie"),
                make_person(owner=owner, code="Alpha"),
                make_person(owner=owner, code="Bravo"),
            ]
        )

        page = await service.list_persons(
            params=PageParams(),
            actor=owner,
            sort=PersonSort.CODE,
            direction=SortDirection.ASC,
        )

        assert [item.code for item in page.items] == ["Alpha", "Bravo", "Charlie"]


class TestUpdate:
    async def test_omitted_fields_are_untouched(self) -> None:
        owner = make_user()
        person = make_person(owner=owner, code="Person A", description="control arm")
        service, _ = build([person])

        updated = await service.update(
            person.id, PersonUpdate(description="treatment arm"), owner, SYSTEM
        )

        assert updated.code == "Person A"
        assert updated.description == "treatment arm"

    async def test_renaming_onto_a_taken_code_is_refused(self) -> None:
        owner = make_user()
        target = make_person(owner=owner, code="Person B")
        build_result = build([make_person(owner=owner, code="Person A"), target])
        service = build_result[0]

        with pytest.raises(ConflictError):
            await service.update(target.id, PersonUpdate(code="Person A"), owner, SYSTEM)

    async def test_an_unchanged_code_does_not_collide_with_itself(self) -> None:
        owner = make_user()
        person = make_person(owner=owner, code="Person A")
        service, _ = build([person])

        updated = await service.update(person.id, PersonUpdate(code="Person A"), owner, SYSTEM)

        assert updated.code == "Person A"

    async def test_an_empty_patch_neither_audits_nor_commits(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        service, ctx = build([person])

        await service.update(person.id, PersonUpdate(), owner, SYSTEM)

        assert ctx["audit"].entries == []  # type: ignore[union-attr]
        assert ctx["uow"].commits == 0  # type: ignore[union-attr]

    async def test_an_admin_renaming_a_subject_is_checked_against_its_owners_codes(
        self,
    ) -> None:
        """Not the admin's own codes — the collision that matters is in the
        namespace the row actually lives in."""
        owner, admin = make_user(), make_user(role=Role.ADMIN)
        service, _ = build(
            [
                make_person(owner=owner, code="Person A"),
                make_person(owner=owner, code="Person B"),
                make_person(owner=admin, code="Person Z"),
            ]
        )
        target = next(
            p
            for p in (await service.list_persons(params=PageParams(), actor=admin)).items
            if p.code == "Person B"
        )

        with pytest.raises(ConflictError):
            await service.update(target.id, PersonUpdate(code="Person A"), admin, SYSTEM)

        renamed = await service.update(target.id, PersonUpdate(code="Person Z"), admin, SYSTEM)
        assert renamed.code == "Person Z"


class TestDelete:
    async def test_it_is_reversible_and_leaves_a_trail(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        service, ctx = build([person])

        await service.delete(person.id, owner, SYSTEM)

        assert person.deleted_at is not None
        assert ctx["audit"].actions() == [AuditAction.PERSON_DELETED]  # type: ignore[union-attr]

    async def test_a_deleted_subject_is_gone_from_every_read_path(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        service, _ = build([person])
        await service.delete(person.id, owner, SYSTEM)

        with pytest.raises(NotFoundError):
            await service.get(person.id, owner)
        assert (await service.list_persons(params=PageParams(), actor=owner)).items == []


class TestPolicy:
    """The policy object directly, including the paths no endpoint can reach.

    A Reviewer never gets past the route guard on a write endpoint, so the
    service is never called — but the policy is what would refuse it, and a rule
    that is only ever exercised through the layer above it is a rule nobody has
    tested.
    """

    def test_a_reviewer_reads_everything_and_writes_nothing(self) -> None:
        owner = make_user()
        reviewer = make_user(role=Role.REVIEWER)
        person = make_person(owner=owner)

        assert ConversationAccessPolicy.can_read(person, reviewer)
        assert not ConversationAccessPolicy.can_write(person, reviewer)
        with pytest.raises(AuthorizationError) as exc:
            ConversationAccessPolicy.assert_writable(person, reviewer)
        assert exc.value.code == "NOT_RESOURCE_OWNER"

    def test_a_researcher_is_scoped_to_their_own_rows(self) -> None:
        owner, other = make_user(), make_user()
        person = make_person(owner=owner)

        assert ConversationAccessPolicy.read_scope(owner) == owner.id
        assert ConversationAccessPolicy.can_write(person, owner)
        assert not ConversationAccessPolicy.can_read(person, other)

    def test_unrestricted_scope_is_expressed_as_none(self) -> None:
        for role in (Role.ADMIN, Role.REVIEWER):
            assert ConversationAccessPolicy.read_scope(make_user(role=role)) is None
