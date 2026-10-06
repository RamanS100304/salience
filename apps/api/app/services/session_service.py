"""ConversationSession use cases.

Authorization here is always resolved through the *person*, never through the
session itself. A session has no owner column; its owner is its subject's owner,
and expressing that once — by loading the person and asking the policy — is what
stops the two from ever disagreeing.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.context import RequestContext
from app.core.enums import SessionChannel, SessionSort, SessionStatus, SortDirection
from app.core.exceptions import ConflictError, NotFoundError
from app.core.pagination import Page, PageParams
from app.models.audit_log import AuditAction
from app.models.conversation_session import ConversationSession
from app.models.person import Person
from app.models.user import User
from app.repositories.protocols import (
    ConversationSessionRepositoryProtocol,
    PersonRepositoryProtocol,
)
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.conversation_session import (
    ConversationSessionCreate,
    ConversationSessionRead,
    ConversationSessionUpdate,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.audit_service import AuditService


class SessionService:
    def __init__(
        self,
        sessions: ConversationSessionRepositoryProtocol,
        persons: PersonRepositoryProtocol,
        audit: AuditService,
        uow: UnitOfWork,
    ) -> None:
        self._sessions = sessions
        self._persons = persons
        self._audit = audit
        self._uow = uow

    # --------------------------------------------------------------- reads --
    async def get_entity(self, session_id: uuid.UUID, actor: User) -> ConversationSession:
        """Resolve a session the caller may read, or raise 404.

        Returns the entity rather than a schema because ``MessageService``
        depends on this method for its own authorization — the transcript
        endpoints authorize by resolving their parent session exactly the way
        the session endpoints do, so there is one definition of "may I see this
        conversation" rather than two.
        """
        session = await self._sessions.get(session_id)
        if session is None:
            raise NotFoundError.for_entity("Session", session_id)
        return self.check_readable(session, actor)

    @staticmethod
    def check_readable(session: ConversationSession, actor: User) -> ConversationSession:
        """Authorize a session that is already loaded, or raise 404.

        Split out of ``get_entity`` in M5a so a caller that loaded the session
        together with something else — a turn, in one statement — authorizes it
        by exactly the same rule rather than by a copy of it.
        """
        # ``person`` is eagerly joined on the relationship, so this costs no
        # extra query — and a session whose subject is soft-deleted is treated
        # as gone, which is what makes deleting a person hide everything below.
        person: Person | None = session.person
        if person is not None and person.deleted_at is not None:
            person = None
        ConversationAccessPolicy.assert_readable(person, actor, entity="Session")
        return session

    async def get(self, session_id: uuid.UUID, actor: User) -> ConversationSessionRead:
        return _to_read(await self.get_entity(session_id, actor))

    async def list_sessions(
        self,
        *,
        params: PageParams,
        actor: User,
        person_id: uuid.UUID | None = None,
        status: SessionStatus | None = None,
        channel: SessionChannel | None = None,
        search: str | None = None,
        sort: SessionSort = SessionSort.STARTED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> Page[ConversationSessionRead]:
        """A page of sessions, scoped to what the caller may read.

        When ``person_id`` is given it is authorized first, so asking for
        another researcher's subject answers 404 rather than an empty page —
        an empty page is indistinguishable from "that subject has no sessions"
        and would let a caller probe for which identifiers exist.
        """
        if person_id is not None:
            ConversationAccessPolicy.assert_readable(await self._persons.get(person_id), actor)

        rows, total = await self._sessions.paginate_sessions(
            params=params,
            owner_id=ConversationAccessPolicy.read_scope(actor),
            person_id=person_id,
            status=status,
            channel=channel,
            search=search,
            sort=sort,
            direction=direction,
        )
        return Page[ConversationSessionRead].build(
            items=[_to_read(row) for row in rows], params=params, total_items=total
        )

    # -------------------------------------------------------------- writes --
    async def create(
        self, data: ConversationSessionCreate, actor: User, context: RequestContext
    ) -> ConversationSessionRead:
        person = ConversationAccessPolicy.assert_readable(
            await self._persons.get(data.person_id), actor
        )
        ConversationAccessPolicy.assert_writable(person, actor)

        started_at = data.started_at or datetime.now(UTC)
        session = await self._sessions.add(
            ConversationSession(
                person_id=person.id,
                created_by=actor.id,
                title=data.title,
                notes=data.notes,
                channel=data.channel,
                status=data.status,
                started_at=started_at,
                ended_at=data.ended_at,
                message_count=0,
            )
        )
        await self._audit.record(
            action=AuditAction.SESSION_CREATED,
            context=context,
            actor_id=actor.id,
            entity_type="conversation_session",
            entity_id=session.id,
            changes={"person_id": str(person.id), "channel": session.channel.value},
        )
        await self._uow.commit()

        session.person = person
        return _to_read(session)

    async def update(
        self,
        session_id: uuid.UUID,
        data: ConversationSessionUpdate,
        actor: User,
        context: RequestContext,
    ) -> ConversationSessionRead:
        """Apply a partial update.

        One domain rule beyond the field assignment: **closing a session stamps
        its end.** A session that is CLOSED with no ``ended_at`` has no duration,
        and every metric in §9 that divides by elapsed time would have to guess
        at one. Reopening does not clear the stamp — the previous end is a fact
        about what happened, and the next close overwrites it.
        """
        session = await self.get_entity(session_id, actor)
        ConversationAccessPolicy.assert_writable(session.person, actor)

        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return _to_read(session)

        closing = changes.get("status") is SessionStatus.CLOSED
        if closing and "ended_at" not in changes and session.ended_at is None:
            changes["ended_at"] = datetime.now(UTC)

        started_at = changes.get("started_at", session.started_at)
        ended_at = changes.get("ended_at", session.ended_at)
        if ended_at is not None and ended_at < started_at:
            raise ConflictError(
                "A session cannot end before it started.", code="SESSION_INVALID_INTERVAL"
            )

        await self._sessions.update(session, **changes)
        await self._audit.record(
            action=AuditAction.SESSION_UPDATED,
            context=context,
            actor_id=actor.id,
            entity_type="conversation_session",
            entity_id=session.id,
            changes={"fields": sorted(changes)},
        )
        await self._uow.commit()
        return _to_read(session)

    async def delete(self, session_id: uuid.UUID, actor: User, context: RequestContext) -> None:
        session = await self.get_entity(session_id, actor)
        ConversationAccessPolicy.assert_writable(session.person, actor)

        await self._sessions.soft_delete(session)
        await self._audit.record(
            action=AuditAction.SESSION_DELETED,
            context=context,
            actor_id=actor.id,
            entity_type="conversation_session",
            entity_id=session.id,
            changes={"title": session.title, "message_count": session.message_count},
        )
        await self._uow.commit()

    async def assert_appendable(self, session: ConversationSession, actor: User) -> None:
        """Guard the write paths that add or change messages.

        A CLOSED session refuses new turns. That is what makes a generated
        report defensible: if a closed conversation could still grow, every
        metric printed on a PDF would be provisional, and two reports of the
        same session could disagree without either being wrong. Reopening is a
        deliberate PATCH, which leaves an audit entry.
        """
        ConversationAccessPolicy.assert_writable(session.person, actor)
        if session.status is SessionStatus.CLOSED:
            raise ConflictError(
                "This session is closed. Reopen it before adding or changing messages.",
                code="SESSION_CLOSED",
            )


def _to_read(session: ConversationSession) -> ConversationSessionRead:
    read = ConversationSessionRead.model_validate(session)
    return read.model_copy(update={"person_code": session.person.code})
