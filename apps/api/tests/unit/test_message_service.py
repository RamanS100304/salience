"""MessageService rules, against in-memory repositories.

The rules under test here are mostly about *state*: that a sequence number is
never reused, that the denormalised counter matches the number of live messages,
and that a retried request produces one row rather than two. That is why the
doubles implement behaviour rather than record calls — none of these could be
asserted against a mock.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.core.enums import SessionStatus, Speaker
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.core.pagination import CursorParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.schemas.message import MessageBulkCreate, MessageCreate, MessageUpdate
from app.services.audit_service import AuditService
from app.services.message_service import MessageService
from app.services.session_service import SessionService
from tests.factories.analysis_fakes import FakePredictionRepository
from tests.factories.annotation_fakes import (
    Directory,
    FakeAnnotationReader,
    FakeNoteRepository,
    FakeTagRepository,
)
from tests.factories.conversation_builders import SYSTEM, make_person, make_session, make_user
from tests.factories.conversation_fakes import (
    FakeConversationSessionRepository,
    FakeMessageRepository,
    FakePersonRepository,
)
from tests.factories.fakes import FakeAuditRepository, FakeUnitOfWork


def build(
    persons: list[object], sessions: list[object], messages: list[object] | None = None
) -> tuple[MessageService, dict[str, object]]:
    person_repo = FakePersonRepository(persons)  # type: ignore[arg-type]
    session_repo = FakeConversationSessionRepository(sessions, persons=person_repo)  # type: ignore[arg-type]
    message_repo = FakeMessageRepository(messages)  # type: ignore[arg-type]
    audit_repo = FakeAuditRepository()
    uow = FakeUnitOfWork()
    audit = AuditService(audit_repo)
    session_service = SessionService(session_repo, person_repo, audit, uow)
    directory = Directory()
    service = MessageService(
        message_repo,
        session_repo,
        session_service,
        audit,
        uow,
        predictions=FakePredictionRepository(message_repo),
        annotations=FakeAnnotationReader(
            FakeNoteRepository(message_repo, directory), FakeTagRepository(), directory
        ),
    )
    return service, {
        "persons": person_repo,
        "sessions": session_repo,
        "messages": message_repo,
        "audit": audit_repo,
        "uow": uow,
    }


def scenario(
    *, status: SessionStatus = SessionStatus.ACTIVE
) -> tuple[MessageService, dict[str, object], object, object, object]:
    """One researcher, one subject, one open conversation."""
    owner = make_user()
    person = make_person(owner=owner)
    session = make_session(person=person, status=status)
    service, ctx = build([person], [session])
    return service, ctx, owner, person, session


class TestAppend:
    async def test_sequence_numbers_start_at_one_and_increment(self) -> None:
        service, _, owner, _, session = scenario()

        first = await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)
        second = await service.append(session.id, MessageCreate(content="Two"), owner, SYSTEM)

        assert first.message.sequence_no == 1
        assert second.message.sequence_no == 2

    async def test_the_lock_is_taken_before_the_number_is_read(self) -> None:
        """The whole correctness argument for the allocation rests on this
        ordering, and it is invisible in the result — so it is asserted directly."""
        service, ctx, owner, _, session = scenario()

        await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)

        assert ctx["sessions"].locks == [session.id]  # type: ignore[union-attr]

    async def test_the_counter_tracks_the_transcript(self) -> None:
        service, _, owner, _, session = scenario()

        await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)
        await service.append(session.id, MessageCreate(content="Two"), owner, SYSTEM)

        assert session.message_count == 2

    async def test_sent_at_defaults_to_now_but_an_import_carries_its_own(self) -> None:
        service, _, owner, _, session = scenario()
        march = datetime(2026, 3, 4, 10, 30, tzinfo=UTC)

        result = await service.append(
            session.id, MessageCreate(content="Then", sent_at=march), owner, SYSTEM
        )

        assert result.message.sent_at == march

    async def test_a_closed_conversation_refuses_new_turns(self) -> None:
        """What makes a generated report defensible: a closed conversation
        cannot grow after the report was written."""
        service, _, owner, _, session = scenario(status=SessionStatus.CLOSED)

        with pytest.raises(ConflictError) as exc:
            await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)

        assert exc.value.code == "SESSION_CLOSED"

    async def test_another_researchers_conversation_is_not_reachable(self) -> None:
        service, _, _, _, session = scenario()

        with pytest.raises(NotFoundError):
            await service.append(session.id, MessageCreate(content="One"), make_user(), SYSTEM)

    async def test_the_audit_entry_never_carries_the_message_text(self) -> None:
        """A log that mirrors the corpus is a second, unprotected copy of it."""
        service, ctx, owner, _, session = scenario()
        secret = "I have not slept properly in three weeks."

        await service.append(session.id, MessageCreate(content=secret), owner, SYSTEM)

        entry = ctx["audit"].entries[-1]  # type: ignore[union-attr]
        assert entry.action == AuditAction.MESSAGE_CREATED
        assert secret not in str(entry.changes)
        assert set(entry.changes) == {"session_id", "sequence_no"}


class TestIdempotency:
    async def test_a_repeated_key_returns_the_first_message_and_creates_nothing(self) -> None:
        service, ctx, owner, _, session = scenario()

        first = await service.append(
            session.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="import-1"
        )
        second = await service.append(
            session.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="import-1"
        )

        assert second.message.id == first.message.id
        assert second.replayed is True
        assert first.replayed is False
        assert len(ctx["messages"].messages) == 1  # type: ignore[union-attr]
        assert session.message_count == 1

    async def test_the_duplicate_check_happens_under_the_lock(self) -> None:
        """A duplicate check that races the insert it protects is not a check."""
        service, ctx, owner, _, session = scenario()

        await service.append(
            session.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="k"
        )
        await service.append(
            session.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="k"
        )

        # Two calls, two locks — the second one still locked before deciding.
        assert ctx["sessions"].locks == [session.id, session.id]  # type: ignore[union-attr]

    async def test_a_spent_key_stays_spent_after_the_message_is_deleted(self) -> None:
        """Otherwise a retry resurrects a deleted turn under a new identifier."""
        service, ctx, owner, _, session = scenario()
        created = await service.append(
            session.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="k"
        )
        await service.delete(created.message.id, owner, SYSTEM)

        replayed = await service.append(
            session.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="k"
        )

        assert replayed.replayed is True
        assert replayed.message.id == created.message.id
        assert len(ctx["messages"].messages) == 1  # type: ignore[union-attr]

    async def test_the_same_key_in_two_conversations_is_two_messages(self) -> None:
        """The key is scoped to the conversation, so one import run can reuse
        its own numbering across sessions."""
        owner = make_user()
        person = make_person(owner=owner)
        first, second = make_session(person=person), make_session(person=person)
        service, ctx = build([person], [first, second])

        await service.append(
            first.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="row-1"
        )
        await service.append(
            second.id, MessageCreate(content="One"), owner, SYSTEM, idempotency_key="row-1"
        )

        assert len(ctx["messages"].messages) == 2  # type: ignore[union-attr]

    async def test_an_append_without_a_key_is_never_deduplicated(self) -> None:
        service, ctx, owner, _, session = scenario()

        await service.append(session.id, MessageCreate(content="Same"), owner, SYSTEM)
        await service.append(session.id, MessageCreate(content="Same"), owner, SYSTEM)

        assert len(ctx["messages"].messages) == 2  # type: ignore[union-attr]


class TestImport:
    async def test_a_transcript_is_numbered_contiguously_from_the_next_free_slot(
        self,
    ) -> None:
        service, _, owner, _, session = scenario()
        await service.append(session.id, MessageCreate(content="Existing"), owner, SYSTEM)

        outcome = await service.bulk_append(
            session.id,
            MessageBulkCreate(
                messages=[
                    MessageCreate(content="A", speaker=Speaker.SUBJECT),
                    MessageCreate(content="B", speaker=Speaker.COUNSELOR),
                    MessageCreate(content="C", speaker=Speaker.SUBJECT),
                ]
            ),
            owner,
            SYSTEM,
        )
        result = outcome.result

        assert outcome.replayed is False
        assert result.created == 3
        assert result.first_sequence_no == 2
        assert result.last_sequence_no == 4
        assert result.message_count == 4

    async def test_order_is_preserved_because_order_is_the_conversation(self) -> None:
        service, _, owner, _, session = scenario()

        await service.bulk_append(
            session.id,
            MessageBulkCreate(
                messages=[
                    MessageCreate(content="First thing said"),
                    MessageCreate(content="Second thing said"),
                ]
            ),
            owner,
            SYSTEM,
        )

        page = await service.list_transcript(session.id, owner, CursorParams())
        assert [m.content for m in page.items] == ["First thing said", "Second thing said"]

    async def test_it_audits_once_for_the_import_not_once_per_turn(self) -> None:
        service, ctx, owner, _, session = scenario()

        await service.bulk_append(
            session.id,
            MessageBulkCreate(messages=[MessageCreate(content=f"Turn {i}") for i in range(10)]),
            owner,
            SYSTEM,
        )

        assert ctx["audit"].actions() == [AuditAction.MESSAGE_IMPORTED]  # type: ignore[union-attr]
        assert ctx["uow"].commits == 1  # type: ignore[union-attr]

    async def test_a_closed_conversation_refuses_an_import(self) -> None:
        service, _, owner, _, session = scenario(status=SessionStatus.CLOSED)

        with pytest.raises(ConflictError):
            await service.bulk_append(
                session.id,
                MessageBulkCreate(messages=[MessageCreate(content="A")]),
                owner,
                SYSTEM,
            )

    def test_an_empty_import_is_rejected_at_the_schema(self) -> None:
        with pytest.raises(ValueError, match="at least 1 item"):
            MessageBulkCreate(messages=[])

    def test_the_batch_is_capped(self) -> None:
        """An uncapped import holds the session's lock — and therefore blocks
        every other append to that conversation — for an unbounded time."""
        with pytest.raises(ValueError, match="at most 500 items"):
            MessageBulkCreate(messages=[MessageCreate(content="x") for _ in range(501)])


class TestDelete:
    async def test_a_deleted_turn_keeps_its_number(self) -> None:
        """Reusing it would let a new message occupy a position an earlier
        report already described."""
        service, _, owner, _, session = scenario()
        first = await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)
        await service.append(session.id, MessageCreate(content="Two"), owner, SYSTEM)

        await service.delete(first.message.id, owner, SYSTEM)
        third = await service.append(session.id, MessageCreate(content="Three"), owner, SYSTEM)

        assert third.message.sequence_no == 3

    async def test_the_counter_is_corrected_to_the_live_total(self) -> None:
        service, _, owner, _, session = scenario()
        first = await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)
        await service.append(session.id, MessageCreate(content="Two"), owner, SYSTEM)

        await service.delete(first.message.id, owner, SYSTEM)

        assert session.message_count == 1

    async def test_a_deleted_turn_leaves_the_transcript(self) -> None:
        service, _, owner, _, session = scenario()
        first = await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)
        await service.append(session.id, MessageCreate(content="Two"), owner, SYSTEM)

        await service.delete(first.message.id, owner, SYSTEM)

        page = await service.list_transcript(session.id, owner, CursorParams())
        assert [m.content for m in page.items] == ["Two"]
        with pytest.raises(NotFoundError):
            await service.get(first.message.id, owner)


class TestUpdate:
    async def test_content_and_speaker_can_be_corrected(self) -> None:
        service, _, owner, _, session = scenario()
        created = await service.append(session.id, MessageCreate(content="Typo"), owner, SYSTEM)

        updated = await service.update(
            created.message.id,
            MessageUpdate(content="Corrected", speaker=Speaker.COUNSELOR),
            owner,
            SYSTEM,
        )

        assert updated.content == "Corrected"
        assert updated.speaker is Speaker.COUNSELOR
        assert updated.sequence_no == created.message.sequence_no

    def test_a_position_cannot_be_edited(self) -> None:
        """Reordering would invalidate every prediction, note and report that
        refers to a position. The schema forbids the field outright."""
        with pytest.raises(ValueError, match="sequence_no"):
            MessageUpdate.model_validate({"sequence_no": 1})

    async def test_an_empty_patch_neither_audits_nor_commits(self) -> None:
        service, ctx, owner, _, session = scenario()
        created = await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)
        commits_before = ctx["uow"].commits  # type: ignore[union-attr]

        await service.update(created.message.id, MessageUpdate(), owner, SYSTEM)

        assert ctx["uow"].commits == commits_before  # type: ignore[union-attr]


class TestTranscriptPagination:
    async def test_it_walks_the_whole_conversation_without_gaps_or_repeats(self) -> None:
        service, _, owner, _, session = scenario()
        await service.bulk_append(
            session.id,
            MessageBulkCreate(messages=[MessageCreate(content=f"Turn {i}") for i in range(25)]),
            owner,
            SYSTEM,
        )

        seen: list[int] = []
        cursor: str | None = None
        while True:
            page = await service.list_transcript(
                session.id, owner, CursorParams(cursor=cursor, limit=10)
            )
            seen.extend(m.sequence_no for m in page.items)
            cursor = page.meta.next_cursor
            if cursor is None:
                break

        assert seen == list(range(1, 26))

    async def test_the_last_page_reports_no_more(self) -> None:
        service, _, owner, _, session = scenario()
        await service.bulk_append(
            session.id,
            MessageBulkCreate(messages=[MessageCreate(content=f"Turn {i}") for i in range(3)]),
            owner,
            SYSTEM,
        )

        page = await service.list_transcript(session.id, owner, CursorParams(limit=10))

        assert page.meta.has_more is False
        assert page.meta.next_cursor is None

    async def test_a_forged_cursor_is_rejected_rather_than_coerced(self) -> None:
        service, _, owner, _, session = scenario()
        await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)

        forged = CursorParams.encode({"after": True})
        with pytest.raises(ValidationFailedError):
            await service.list_transcript(session.id, owner, CursorParams(cursor=forged))

    async def test_a_reviewer_may_read_a_transcript_they_do_not_own(self) -> None:
        service, _, _, _, session = scenario()
        reviewer = make_user(role=Role.REVIEWER)

        page = await service.list_transcript(session.id, reviewer, CursorParams())

        assert page.items == []

    async def test_a_reviewer_may_not_write_to_one(self) -> None:
        """The route guard stops this first; the policy is what refuses it if it
        is ever called another way."""
        service, _, _, _, session = scenario()
        reviewer = make_user(role=Role.REVIEWER)

        with pytest.raises(Exception, match="another researcher"):
            await service.append(session.id, MessageCreate(content="One"), reviewer, SYSTEM)


# --------------------------------------------------------------- M4 additions --
class TestImportIdempotency:
    """The M3b finding, closed: ``messages:bulk`` accepts an ``Idempotency-Key``."""

    def body(self, *texts: str) -> MessageBulkCreate:
        return MessageBulkCreate(messages=[MessageCreate(content=text) for text in texts])

    async def test_a_replay_returns_the_original_range_and_writes_nothing(self) -> None:
        service, ctx, owner, _, session = scenario()
        first = await service.bulk_append(
            session.id, self.body("A", "B"), owner, SYSTEM, idempotency_key="k1"
        )

        replay = await service.bulk_append(
            session.id, self.body("A", "B"), owner, SYSTEM, idempotency_key="k1"
        )

        assert replay.replayed is True
        assert replay.result == first.result
        assert len(ctx["messages"].messages) == 2  # type: ignore[union-attr]
        assert ctx["audit"].actions() == [AuditAction.MESSAGE_IMPORTED]  # type: ignore[union-attr]

    async def test_the_key_lives_on_the_first_turn_only(self) -> None:
        service, ctx, owner, _, session = scenario()
        await service.bulk_append(
            session.id, self.body("A", "B", "C"), owner, SYSTEM, idempotency_key="k1"
        )

        keys = [m.idempotency_key for m in ctx["messages"].messages]  # type: ignore[union-attr]
        assert keys == ["k1", None, None]

    @pytest.mark.parametrize(
        "other",
        [("A",), ("A", "B", "C"), ("A", "changed")],
        ids=["shorter", "longer", "different text"],
    )
    async def test_a_key_reused_for_a_different_import_is_refused(
        self, other: tuple[str, ...]
    ) -> None:
        service, _, owner, _, session = scenario()
        await service.bulk_append(
            session.id, self.body("A", "B"), owner, SYSTEM, idempotency_key="k1"
        )

        with pytest.raises(ConflictError) as caught:
            await service.bulk_append(
                session.id, self.body(*other), owner, SYSTEM, idempotency_key="k1"
            )
        assert caught.value.code == "IDEMPOTENCY_KEY_REUSED"

    async def test_a_different_speaker_is_a_different_import(self) -> None:
        service, _, owner, _, session = scenario()
        await service.bulk_append(session.id, self.body("A"), owner, SYSTEM, idempotency_key="k1")
        counsellor = MessageBulkCreate(
            messages=[MessageCreate(content="A", speaker=Speaker.COUNSELOR)]
        )

        with pytest.raises(ConflictError):
            await service.bulk_append(session.id, counsellor, owner, SYSTEM, idempotency_key="k1")

    async def test_a_key_spent_on_a_single_append_cannot_import(self) -> None:
        service, _, owner, _, session = scenario()
        await service.append(
            session.id, MessageCreate(content="A"), owner, SYSTEM, idempotency_key="k1"
        )

        with pytest.raises(ConflictError):
            await service.bulk_append(
                session.id, self.body("A", "B"), owner, SYSTEM, idempotency_key="k1"
            )

    async def test_explicit_timestamps_are_part_of_the_comparison(self) -> None:
        service, _, owner, _, session = scenario()
        march = datetime(2026, 3, 1, tzinfo=UTC)
        april = datetime(2026, 4, 1, tzinfo=UTC)
        original = MessageBulkCreate(messages=[MessageCreate(content="A", sent_at=march)])
        moved = MessageBulkCreate(messages=[MessageCreate(content="A", sent_at=april)])
        await service.bulk_append(session.id, original, owner, SYSTEM, idempotency_key="k1")

        assert (
            await service.bulk_append(session.id, original, owner, SYSTEM, idempotency_key="k1")
        ).replayed
        with pytest.raises(ConflictError):
            await service.bulk_append(session.id, moved, owner, SYSTEM, idempotency_key="k1")

    async def test_a_closed_conversation_still_refuses_before_the_key_is_checked(self) -> None:
        service, _, owner, _, session = scenario(status=SessionStatus.CLOSED)
        with pytest.raises(ConflictError) as caught:
            await service.bulk_append(
                session.id, self.body("A"), owner, SYSTEM, idempotency_key="k1"
            )
        assert caught.value.code == "SESSION_CLOSED"


class TestTranscriptAnalysis:
    async def test_an_unanalysed_transcript_carries_no_analysis(self) -> None:
        service, _, owner, _, session = scenario()
        await service.append(session.id, MessageCreate(content="One"), owner, SYSTEM)

        page = await service.list_transcript(session.id, owner, CursorParams())

        assert [item.analysis for item in page.items] == [None]
