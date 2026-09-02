"""Person use cases.

Every method here follows the same shape, and it is worth stating once rather
than repeating in each docstring: resolve the row, authorize it through
``ConversationAccessPolicy``, apply the rule, write the audit entry, commit
through the ``UnitOfWork``. Nothing in this file imports ``fastapi``, and nothing
imports a SQLAlchemy session.
"""

from __future__ import annotations

import uuid

from app.core.context import RequestContext
from app.core.enums import PersonSort, SortDirection
from app.core.exceptions import ConflictError
from app.core.pagination import Page, PageParams
from app.models.audit_log import AuditAction
from app.models.person import Person
from app.models.user import User
from app.repositories.protocols import PersonRepositoryProtocol
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.person import PersonCreate, PersonRead, PersonUpdate
from app.services.access_policy import ConversationAccessPolicy
from app.services.audit_service import AuditService


class PersonService:
    def __init__(
        self,
        persons: PersonRepositoryProtocol,
        audit: AuditService,
        uow: UnitOfWork,
    ) -> None:
        self._persons = persons
        self._audit = audit
        self._uow = uow

    # --------------------------------------------------------------- reads --
    async def get(self, person_id: uuid.UUID, actor: User) -> PersonRead:
        person = ConversationAccessPolicy.assert_readable(await self._persons.get(person_id), actor)
        sessions, messages = await self._persons.counts_for(person.id)
        return _to_read(person, session_count=sessions, message_count=messages)

    async def list_persons(
        self,
        *,
        params: PageParams,
        actor: User,
        search: str | None = None,
        sort: PersonSort = PersonSort.CREATED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> Page[PersonRead]:
        rows, total = await self._persons.paginate_with_counts(
            params=params,
            owner_id=ConversationAccessPolicy.read_scope(actor),
            search=search,
            sort=sort,
            direction=direction,
        )
        return Page[PersonRead].build(
            items=[
                _to_read(
                    row.person,
                    session_count=row.session_count,
                    message_count=row.message_count,
                )
                for row in rows
            ],
            params=params,
            total_items=total,
        )

    # -------------------------------------------------------------- writes --
    async def create(self, data: PersonCreate, actor: User, context: RequestContext) -> PersonRead:
        """Create a subject owned by the caller.

        The owner is taken from the authenticated user and never from the
        request body. An endpoint that accepts an owner is an endpoint that
        writes into someone else's dataset.
        """
        await self._assert_code_is_free(owner_id=actor.id, code=data.code)

        person = await self._persons.add(
            Person(
                owner_id=actor.id,
                code=data.code,
                description=data.description,
                age_band=data.age_band,
                attributes=data.attributes,
            )
        )
        await self._audit.record(
            action=AuditAction.PERSON_CREATED,
            context=context,
            actor_id=actor.id,
            entity_type="person",
            entity_id=person.id,
            changes={"code": person.code},
        )
        await self._uow.commit()
        return _to_read(person, session_count=0, message_count=0)

    async def update(
        self,
        person_id: uuid.UUID,
        data: PersonUpdate,
        actor: User,
        context: RequestContext,
    ) -> PersonRead:
        person = ConversationAccessPolicy.assert_readable(await self._persons.get(person_id), actor)
        ConversationAccessPolicy.assert_writable(person, actor)

        changes = data.model_dump(exclude_unset=True)
        if "code" in changes and changes["code"] != person.code:
            # Scoped to the *person's* owner, not the caller's id — an Admin
            # renaming someone else's subject must not collide with their own
            # codes, and must not be allowed to shadow one of the owner's.
            await self._assert_code_is_free(
                owner_id=person.owner_id, code=changes["code"], excluding=person.id
            )

        if changes:
            await self._persons.update(person, **changes)
            await self._audit.record(
                action=AuditAction.PERSON_UPDATED,
                context=context,
                actor_id=actor.id,
                entity_type="person",
                entity_id=person.id,
                changes={"fields": sorted(changes)},
            )
            await self._uow.commit()

        sessions, messages = await self._persons.counts_for(person.id)
        return _to_read(person, session_count=sessions, message_count=messages)

    async def delete(self, person_id: uuid.UUID, actor: User, context: RequestContext) -> None:
        """Soft delete (ADR-007).

        The subject's sessions and messages are left as they are rather than
        cascaded. They are unreachable through every read path, because every
        read path resolves the person first and a deleted person is not
        readable — and leaving them intact is what makes restoring a subject
        restore their whole conversation history rather than an empty shell.
        """
        person = ConversationAccessPolicy.assert_readable(await self._persons.get(person_id), actor)
        ConversationAccessPolicy.assert_writable(person, actor)

        await self._persons.soft_delete(person)
        await self._audit.record(
            action=AuditAction.PERSON_DELETED,
            context=context,
            actor_id=actor.id,
            entity_type="person",
            entity_id=person.id,
            changes={"code": person.code},
        )
        await self._uow.commit()

    # ----------------------------------------------------------- internals --
    async def _assert_code_is_free(
        self, *, owner_id: uuid.UUID, code: str, excluding: uuid.UUID | None = None
    ) -> None:
        """Reject a duplicate pseudonym with a message that names the problem.

        The partial unique index enforces this too, and would raise a 409 of its
        own through the integrity-error handler. Checking here as well is not
        redundant: it produces an error that says *which* field collided, which
        the form can attach to the right input. The index remains the thing that
        is actually true under concurrency.
        """
        if await self._persons.code_is_taken(owner_id=owner_id, code=code, excluding=excluding):
            raise ConflictError(
                f"You already have a subject with the code {code!r}.",
                code="PERSON_CODE_TAKEN",
            )


def _to_read(person: Person, *, session_count: int, message_count: int) -> PersonRead:
    read = PersonRead.model_validate(person)
    return read.model_copy(update={"session_count": session_count, "message_count": message_count})
