"""SessionService rules, against in-memory repositories."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.enums import SessionChannel, SessionSort, SessionStatus, SortDirection
from app.core.exceptions import ConflictError, NotFoundError
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.schemas.conversation_session import (
    ConversationSessionCreate,
    ConversationSessionUpdate,
)
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from tests.factories.conversation_builders import SYSTEM, make_person, make_session, make_user
from tests.factories.conversation_fakes import (
    FakeConversationSessionRepository,
    FakePersonRepository,
)
from tests.factories.fakes import FakeAuditRepository, FakeUnitOfWork


def build(
    persons: list[object] | None = None, sessions: list[object] | None = None
) -> tuple[SessionService, dict[str, object]]:
    person_repo = FakePersonRepository(persons)  # type: ignore[arg-type]
    session_repo = FakeConversationSessionRepository(sessions, persons=person_repo)  # type: ignore[arg-type]
    audit_repo = FakeAuditRepository()
    uow = FakeUnitOfWork()
    service = SessionService(session_repo, person_repo, AuditService(audit_repo), uow)
    return service, {
        "persons": person_repo,
        "sessions": session_repo,
        "audit": audit_repo,
        "uow": uow,
    }


class TestCreate:
    async def test_a_session_is_created_under_a_subject_the_caller_owns(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        service, ctx = build([person])

        created = await service.create(
            ConversationSessionCreate(person_id=person.id, title="Intake call"), owner, SYSTEM
        )

        assert created.person_id == person.id
        assert created.created_by == owner.id
        assert created.person_code == person.code
        assert created.message_count == 0
        assert ctx["audit"].actions() == [AuditAction.SESSION_CREATED]  # type: ignore[union-attr]

    async def test_another_researchers_subject_is_not_reachable(self) -> None:
        owner, intruder = make_user(), make_user()
        person = make_person(owner=owner)
        service, _ = build([person])

        with pytest.raises(NotFoundError):
            await service.create(
                ConversationSessionCreate(person_id=person.id, title="Intake call"),
                intruder,
                SYSTEM,
            )

    async def test_an_admin_may_work_inside_another_researchers_data(self) -> None:
        owner, admin = make_user(), make_user(role=Role.ADMIN)
        person = make_person(owner=owner)
        service, _ = build([person])

        created = await service.create(
            ConversationSessionCreate(person_id=person.id, title="Audit review"), admin, SYSTEM
        )

        # The subject keeps its owner; only the creator differs.
        assert created.created_by == admin.id

    async def test_started_at_defaults_to_now_but_an_import_carries_its_own(self) -> None:
        """Analytics buckets on ``started_at``, never on the row's creation time."""
        owner = make_user()
        person = make_person(owner=owner)
        service, _ = build([person])
        march = datetime(2026, 3, 4, 10, 30, tzinfo=UTC)

        imported = await service.create(
            ConversationSessionCreate(
                person_id=person.id,
                title="March transcript",
                channel=SessionChannel.IMPORT,
                started_at=march,
            ),
            owner,
            SYSTEM,
        )

        assert imported.started_at == march

    async def test_an_interval_that_ends_before_it_starts_is_rejected_at_the_schema(
        self,
    ) -> None:
        person_id = make_person(owner=make_user()).id
        now = datetime.now(UTC)

        with pytest.raises(ValueError, match="ended_at cannot precede started_at"):
            ConversationSessionCreate(
                person_id=person_id,
                title="Impossible",
                started_at=now,
                ended_at=now - timedelta(hours=1),
            )


class TestLifecycle:
    async def test_closing_a_session_stamps_its_end(self) -> None:
        """A closed session with no end has no duration, and every metric in §9
        that divides by elapsed time would have to invent one."""
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person, status=SessionStatus.ACTIVE)
        service, _ = build([person], [session])

        closed = await service.update(
            session.id, ConversationSessionUpdate(status=SessionStatus.CLOSED), owner, SYSTEM
        )

        assert closed.status is SessionStatus.CLOSED
        assert closed.ended_at is not None

    async def test_an_explicit_end_is_not_overwritten(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person)
        service, _ = build([person], [session])
        actual_end = session.started_at + timedelta(minutes=45)

        closed = await service.update(
            session.id,
            ConversationSessionUpdate(status=SessionStatus.CLOSED, ended_at=actual_end),
            owner,
            SYSTEM,
        )

        assert closed.ended_at == actual_end

    async def test_reopening_keeps_the_previous_end(self) -> None:
        """The earlier end is a fact about what happened; the next close replaces it."""
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person)
        service, _ = build([person], [session])

        await service.update(
            session.id, ConversationSessionUpdate(status=SessionStatus.CLOSED), owner, SYSTEM
        )
        stamped = session.ended_at

        reopened = await service.update(
            session.id, ConversationSessionUpdate(status=SessionStatus.ACTIVE), owner, SYSTEM
        )

        assert reopened.status is SessionStatus.ACTIVE
        assert reopened.ended_at == stamped

    async def test_moving_the_start_past_the_end_is_refused(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person)
        session.ended_at = session.started_at + timedelta(minutes=10)
        service, _ = build([person], [session])

        with pytest.raises(ConflictError) as exc:
            await service.update(
                session.id,
                ConversationSessionUpdate(started_at=session.started_at + timedelta(hours=2)),
                owner,
                SYSTEM,
            )

        assert exc.value.code == "SESSION_INVALID_INTERVAL"

    async def test_a_closed_session_refuses_new_messages(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person, status=SessionStatus.CLOSED)
        service, _ = build([person], [session])

        with pytest.raises(ConflictError) as exc:
            await service.assert_appendable(session, owner)

        assert exc.value.code == "SESSION_CLOSED"

    async def test_an_empty_patch_neither_audits_nor_commits(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person)
        service, ctx = build([person], [session])

        await service.update(session.id, ConversationSessionUpdate(), owner, SYSTEM)

        assert ctx["uow"].commits == 0  # type: ignore[union-attr]


class TestReadScope:
    async def test_deleting_a_subject_hides_their_conversations(self) -> None:
        """Sessions are not cascaded — they become unreachable because every read
        path resolves the subject first."""
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person)
        service, _ = build([person], [session])
        person.deleted_at = datetime.now(UTC)

        with pytest.raises(NotFoundError):
            await service.get(session.id, owner)

    async def test_a_researcher_sees_only_their_own_conversations(self) -> None:
        owner, other = make_user(), make_user()
        mine, theirs = make_person(owner=owner), make_person(owner=other)
        service, _ = build(
            [mine, theirs],
            [make_session(person=mine), make_session(person=theirs)],
        )

        page = await service.list_sessions(params=PageParams(), actor=owner)

        assert page.meta.total_items == 1

    async def test_a_reviewer_sees_every_conversation(self) -> None:
        owner, other = make_user(), make_user()
        mine, theirs = make_person(owner=owner), make_person(owner=other)
        service, _ = build(
            [mine, theirs],
            [make_session(person=mine), make_session(person=theirs)],
        )

        page = await service.list_sessions(params=PageParams(), actor=make_user(role=Role.REVIEWER))

        assert page.meta.total_items == 2

    async def test_asking_for_an_unreachable_subject_is_404_not_an_empty_page(self) -> None:
        """An empty page is indistinguishable from "no sessions" and would let a
        caller probe for which identifiers exist."""
        owner, intruder = make_user(), make_user()
        person = make_person(owner=owner)
        service, _ = build([person], [make_session(person=person)])

        with pytest.raises(NotFoundError):
            await service.list_sessions(params=PageParams(), actor=intruder, person_id=person.id)

    async def test_filters_and_ordering(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        service, _ = build(
            [person],
            [
                make_session(person=person, title="Alpha", status=SessionStatus.DRAFT),
                make_session(person=person, title="Bravo", status=SessionStatus.CLOSED),
                make_session(person=person, title="Charlie", status=SessionStatus.CLOSED),
            ],
        )

        closed = await service.list_sessions(
            params=PageParams(),
            actor=owner,
            status=SessionStatus.CLOSED,
            sort=SessionSort.TITLE,
            direction=SortDirection.ASC,
        )

        assert [item.title for item in closed.items] == ["Bravo", "Charlie"]


class TestDelete:
    async def test_it_is_reversible_and_leaves_a_trail(self) -> None:
        owner = make_user()
        person = make_person(owner=owner)
        session = make_session(person=person, message_count=12)
        service, ctx = build([person], [session])

        await service.delete(session.id, owner, SYSTEM)

        assert session.deleted_at is not None
        entry = ctx["audit"].entries[-1]  # type: ignore[union-attr]
        assert entry.action == AuditAction.SESSION_DELETED
        assert entry.changes["message_count"] == 12
