"""What an audit read *is*: who, which actions, which days, and what each entry names (ADR-082).

The reader is a fake that records the criteria it was given, so these rules
are tested without a database.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.core.constants import AUDIT_ANONYMOUS_ACTION
from app.core.enums import AuditActionName, AuditNoAccount, AuditSubjectKind, ReportScope
from app.core.exceptions import ValidationFailedError
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.audit_log import AuditAction
from app.models.user import User
from app.models.user_settings import UserSettings
from app.repositories.protocols import (
    AuditActorRow,
    AuditActorRows,
    AuditEntryCriteria,
    AuditEntryRow,
)
from app.services.audit_log_service import RENEWAL, AuditLogRequest, AuditLogService
from tests.factories.conversation_builders import make_user


def entry(**overrides: Any) -> AuditEntryRow:
    values: dict[str, Any] = {
        "id": uuid7(),
        "created_at": datetime(2026, 11, 13, 9, 30, tzinfo=UTC),
        "action": "person.create",
        "actor_id": uuid7(),
        "actor_name": "Rita Researcher",
        "actor_role": Role.RESEARCHER,
        "actor_email": "researcher@salience.example.com",
        "entity_type": None,
        "entity_id": None,
        "ip_address": "127.0.0.1",
        "user_agent": "Chrome on Windows",
        "changes": {},
        "message_id": None,
        "message_sequence_no": None,
        "message_deleted": None,
        "session_id": None,
        "session_title": None,
        "session_deleted": None,
        "person_id": None,
        "person_code": None,
        "person_deleted": None,
        "report_id": None,
        "report_scope": None,
        "report_person_code": None,
        "report_session_title": None,
        "account_id": None,
        "account_name": None,
    }
    values.update(overrides)
    return AuditEntryRow(**values)


class FakeReader:
    def __init__(self) -> None:
        self.criteria: list[AuditEntryCriteria] = []
        self.rows: list[AuditEntryRow] = [entry()]

    async def entries(
        self, criteria: AuditEntryCriteria, *, offset: int, limit: int
    ) -> tuple[list[AuditEntryRow], int]:
        self.criteria.append(criteria)
        return self.rows, 61

    async def actors(self) -> AuditActorRows:
        return AuditActorRows(
            accounts=(
                AuditActorRow(
                    id=uuid7(),
                    full_name="Ada Admin",
                    role=Role.ADMIN,
                    email="admin@salience.example.com",
                ),
            ),
            anonymous=True,
            system=False,
        )


def admin(zone: str = "Asia/Kolkata") -> User:
    user = make_user(role=Role.ADMIN)
    user.settings = UserSettings(user_id=user.id, timezone=zone, high_risk_threshold=0.7)
    return user


@pytest.fixture
def fake() -> FakeReader:
    return FakeReader()


async def read(fake: FakeReader, request: AuditLogRequest | None = None) -> Any:
    return await AuditLogService(fake).entries(
        request or AuditLogRequest(), PageParams(page=2, page_size=25), admin()
    )


class TestTheVocabulary:
    def test_the_viewer_knows_every_action_the_writer_records(self) -> None:
        """An action added to ``AuditAction`` and forgotten here fails, here."""
        written = {
            value
            for name, value in vars(AuditAction).items()
            if name.isupper() and isinstance(value, str)
        }
        assert written == {action.value for action in AuditActionName}

    def test_the_anonymous_action_is_a_failed_sign_in(self) -> None:
        assert AUDIT_ANONYMOUS_ACTION == AuditAction.AUTH_LOGIN_FAILED


class TestRenewals:
    async def test_left_out_by_default(self, fake: FakeReader) -> None:
        body = await read(fake)
        assert fake.criteria[-1].actions == ()
        assert fake.criteria[-1].excluded == (RENEWAL,)
        assert body.filters.renewals is False

    async def test_listed_when_asked_for(self, fake: FakeReader) -> None:
        body = await read(fake, AuditLogRequest(renewals=True))
        assert fake.criteria[-1].excluded == ()
        assert body.filters.renewals is True

    async def test_implied_when_they_are_the_only_action_asked_for(self, fake: FakeReader) -> None:
        body = await read(fake, AuditLogRequest(actions=(RENEWAL,)))
        assert fake.criteria[-1].actions == (RENEWAL,)
        assert fake.criteria[-1].excluded == ()
        assert body.filters.renewals is True

    async def test_left_out_of_a_group_that_contains_them(self, fake: FakeReader) -> None:
        group = (AuditActionName.AUTH_LOGIN, RENEWAL, AuditActionName.AUTH_LOGOUT)
        body = await read(fake, AuditLogRequest(actions=group))
        assert fake.criteria[-1].excluded == (RENEWAL,)
        assert body.filters.renewals is False


class TestWhoAndWhat:
    async def test_actions_once_each_in_the_vocabularys_order(self, fake: FakeReader) -> None:
        asked = (
            AuditActionName.REPORT_CLEAR,
            AuditActionName.PERSON_CREATE,
            AuditActionName.REPORT_CLEAR,
        )
        body = await read(fake, AuditLogRequest(actions=asked))
        expected = (AuditActionName.PERSON_CREATE, AuditActionName.REPORT_CLEAR)
        assert fake.criteria[-1].actions == expected
        assert body.filters.action == list(expected)

    async def test_one_account_or_no_account_never_both(self, fake: FakeReader) -> None:
        with pytest.raises(ValidationFailedError) as raised:
            await read(fake, AuditLogRequest(actor=uuid7(), no_account=AuditNoAccount.ANONYMOUS))
        assert raised.value.code == "AUDIT_FILTER_CONFLICT"
        assert fake.criteria == []

    async def test_who_reaches_the_reader(self, fake: FakeReader) -> None:
        someone = uuid7()
        await read(fake, AuditLogRequest(actor=someone))
        assert fake.criteria[-1].actor_id == someone
        await read(fake, AuditLogRequest(no_account=AuditNoAccount.SYSTEM))
        assert fake.criteria[-1].no_account is AuditNoAccount.SYSTEM
        assert fake.criteria[-1].actor_id is None

    async def test_days_become_instants_in_the_readers_zone(self, fake: FakeReader) -> None:
        body = await read(
            fake,
            AuditLogRequest(
                start_date=date(2026, 11, 13), end_date=date(2026, 11, 13), timezone="Asia/Calcutta"
            ),
        )
        criteria = fake.criteria[-1]
        assert criteria.start == datetime(2026, 11, 12, 18, 30, tzinfo=UTC)
        assert criteria.end == datetime(2026, 11, 13, 18, 30, tzinfo=UTC)
        assert body.filters.timezone == "Asia/Kolkata"

    async def test_without_a_zone_the_viewers_applies(self, fake: FakeReader) -> None:
        body = await read(fake, AuditLogRequest(start_date=date(2026, 11, 1)))
        assert body.filters.timezone == "Asia/Kolkata"

    @pytest.mark.parametrize(
        ("request_", "code"),
        [
            (AuditLogRequest(timezone="Mars/Olympus"), "INVALID_TIMEZONE"),
            (
                AuditLogRequest(start_date=date(2026, 11, 13), end_date=date(2026, 11, 1)),
                "INVALID_DATE_RANGE",
            ),
        ],
    )
    async def test_a_bad_range_is_refused(
        self, fake: FakeReader, request_: AuditLogRequest, code: str
    ) -> None:
        with pytest.raises(ValidationFailedError) as raised:
            await read(fake, request_)
        assert raised.value.code == code

    async def test_the_page_and_its_total(self, fake: FakeReader) -> None:
        body = await read(fake)
        assert body.meta.page == 2
        assert body.meta.total_items == 61
        assert body.meta.total_pages == 3


class TestWhoMadeIt:
    async def test_an_account(self, fake: FakeReader) -> None:
        body = await read(fake)
        made = body.items[0]
        assert made.actor.full_name == "Rita Researcher"
        assert made.actor.role is Role.RESEARCHER
        assert made.no_account is None

    async def test_a_sign_in_with_an_unknown_address_is_someone_without_an_account(
        self, fake: FakeReader
    ) -> None:
        fake.rows = [
            entry(
                action="auth.login_failed",
                actor_id=None,
                actor_name=None,
                actor_role=None,
                actor_email=None,
                changes={"email": "nobody@example.com", "reason": "unknown_account"},
            )
        ]
        made = (await read(fake)).items[0]
        assert made.actor is None
        assert made.no_account is AuditNoAccount.ANONYMOUS
        # The address typed travels only as recorded, for Technical details.
        assert made.changes["email"] == "nobody@example.com"

    async def test_anything_else_with_no_account_is_salience_itself(self, fake: FakeReader) -> None:
        fake.rows = [
            entry(
                action="report.file_remove",
                actor_id=None,
                actor_name=None,
                actor_role=None,
                actor_email=None,
            )
        ]
        made = (await read(fake)).items[0]
        assert made.no_account is AuditNoAccount.SYSTEM


class TestWhatItWasAbout:
    async def subject(self, fake: FakeReader, **row: Any) -> Any:
        fake.rows = [entry(**row)]
        return (await read(fake)).items[0].subject

    async def test_nothing_stored(self, fake: FakeReader) -> None:
        assert await self.subject(fake) is None

    async def test_a_person_that_exists(self, fake: FakeReader) -> None:
        person = uuid7()
        subject = await self.subject(
            fake,
            entity_type="person",
            entity_id=person,
            person_id=person,
            person_code="Demo A",
            person_deleted=False,
        )
        assert subject.kind is AuditSubjectKind.PERSON
        assert subject.name == "Demo A"
        assert subject.exists is True

    async def test_a_deleted_person_is_still_named(self, fake: FakeReader) -> None:
        person = uuid7()
        subject = await self.subject(
            fake,
            action="person.delete",
            entity_type="person",
            entity_id=person,
            person_id=person,
            person_code="Demo B",
            person_deleted=True,
        )
        assert subject.name == "Demo B"
        assert subject.exists is False
        assert subject.deleted is AuditSubjectKind.PERSON

    async def test_a_conversation_whose_person_was_deleted_cannot_be_opened(
        self, fake: FakeReader
    ) -> None:
        session, person = uuid7(), uuid7()
        subject = await self.subject(
            fake,
            entity_type="conversation_session",
            entity_id=session,
            session_id=session,
            session_title="Night call",
            session_deleted=False,
            person_id=person,
            person_code="Demo A",
            person_deleted=True,
        )
        assert subject.kind is AuditSubjectKind.CONVERSATION
        assert subject.name == "Night call"
        assert subject.person_code == "Demo A"
        assert subject.exists is False
        # The conversation is there; its person is what was deleted.
        assert subject.deleted is AuditSubjectKind.PERSON

    async def test_a_note_is_about_its_message_and_never_its_text(self, fake: FakeReader) -> None:
        note, message, session, person = uuid7(), uuid7(), uuid7(), uuid7()
        subject = await self.subject(
            fake,
            action="note.create",
            entity_type="reviewer_note",
            entity_id=note,
            changes={"message_id": str(message), "session_id": str(session)},
            message_id=message,
            message_sequence_no=4,
            message_deleted=False,
            session_id=session,
            session_title="Night call",
            session_deleted=False,
            person_id=person,
            person_code="Demo A",
            person_deleted=False,
        )
        assert subject.kind is AuditSubjectKind.MESSAGE
        assert subject.id == message
        assert subject.sequence_no == 4
        assert (subject.session_id, subject.person_id) == (session, person)
        assert subject.exists is True
        assert subject.deleted is None
        assert subject.name is None

    @pytest.mark.parametrize(
        ("message", "session", "person", "deleted"),
        [
            (True, True, True, AuditSubjectKind.MESSAGE),
            (False, True, True, AuditSubjectKind.CONVERSATION),
            (False, False, True, AuditSubjectKind.PERSON),
        ],
    )
    async def test_the_nearest_deletion_is_named(
        self,
        fake: FakeReader,
        message: bool,
        session: bool,
        person: bool,
        deleted: AuditSubjectKind,
    ) -> None:
        message_id = uuid7()
        subject = await self.subject(
            fake,
            action="message.tag",
            entity_type="message",
            entity_id=message_id,
            message_id=message_id,
            message_sequence_no=2,
            message_deleted=message,
            session_id=uuid7(),
            session_deleted=session,
            person_id=uuid7(),
            person_deleted=person,
        )
        assert subject.exists is False
        assert subject.deleted is deleted

    async def test_a_message_not_found_is_not_openable(self, fake: FakeReader) -> None:
        note, message = uuid7(), uuid7()
        subject = await self.subject(
            fake,
            action="note.delete",
            entity_type="reviewer_note",
            entity_id=note,
            changes={"message_id": str(message)},
        )
        assert subject.id == message
        assert subject.exists is False
        # Not found is not known to be deleted.
        assert subject.deleted is None

    async def test_a_report_still_there_and_one_erased(self, fake: FakeReader) -> None:
        report = uuid7()
        there = await self.subject(
            fake,
            action="report.download",
            entity_type="report",
            entity_id=report,
            report_id=report,
            report_scope=ReportScope.SESSION,
            report_person_code="Demo A",
            report_session_title="Night call",
        )
        assert there.kind is AuditSubjectKind.REPORT
        assert (there.exists, there.person_code, there.report_scope) == (
            True,
            "Demo A",
            ReportScope.SESSION,
        )
        erased = await self.subject(
            fake, action="report.delete", entity_type="report", entity_id=uuid.uuid4()
        )
        assert erased.exists is False
        assert erased.deleted is AuditSubjectKind.REPORT
        assert erased.person_code is None

    async def test_an_account_a_tag_and_a_device(self, fake: FakeReader) -> None:
        account = await self.subject(
            fake, entity_type="user", entity_id=uuid7(), account_name="Ravi Reviewer"
        )
        assert (account.kind, account.name) == (AuditSubjectKind.ACCOUNT, "Ravi Reviewer")
        tag = await self.subject(fake, action="tag.create", entity_type="tag", entity_id=uuid7())
        assert (tag.kind, tag.name, tag.exists) == (AuditSubjectKind.TAG, None, None)
        device = await self.subject(
            fake, action="auth.session_revoked", entity_type="refresh_token", entity_id=uuid7()
        )
        assert device.kind is AuditSubjectKind.SIGN_IN

    async def test_an_entity_type_nobody_records_has_no_subject(self, fake: FakeReader) -> None:
        assert await self.subject(fake, entity_type="spaceship", entity_id=uuid7()) is None


class TestActors:
    async def test_the_accounts_and_the_kinds_of_no_account(self, fake: FakeReader) -> None:
        body = await AuditLogService(fake).actors()
        assert [account.full_name for account in body.accounts] == ["Ada Admin"]
        assert (body.anonymous, body.system) == (True, False)
