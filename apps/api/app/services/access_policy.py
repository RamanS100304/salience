"""Row-level authorization for the conversation hierarchy.

§6.3 of the architecture requires two layers of enforcement. The route guard
(``require_permission``) answers *may this role call this endpoint*; it cannot
answer *does this row belong to this user*. This module is the second layer, and
every service in M3 routes its ownership decision through it.

**Why it is one object rather than a check per service.** There are three
aggregates, nine write paths and six read paths in M3, and by M7 there will be
twice that. A scope rule copied into each of them is a rule that will be
copied wrongly at least once, and the one place it is wrong is the place that
leaks. Concentrating it here also means the assignment table planned for M9
(ADR-025) narrows the Reviewer's scope by changing ``read_scope`` and nothing
else.

**The rules, in full.**

======================  =========================  ===========================
Role                    May read                   May write
======================  =========================  ===========================
Admin                   every subject              every subject
Researcher              subjects they own          subjects they own
Reviewer                every subject              nothing
======================  =========================  ===========================

Expressed in capabilities rather than role names throughout, so splitting or
renaming a role changes ``permissions.py`` and nothing here.
"""

from __future__ import annotations

import uuid

from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.permissions import Permission, has_permission
from app.models.person import Person
from app.models.user import User


class ConversationAccessPolicy:
    """Decides who may see and change a subject's conversation data."""

    @staticmethod
    def read_scope(user: User) -> uuid.UUID | None:
        """The owner id a list query must filter on, or ``None`` for unrestricted.

        Returned rather than applied so the caller can push it into the SQL
        ``WHERE`` clause. Filtering in the database rather than discarding rows
        in Python is not only faster — it is the only way the pagination totals
        can be correct.
        """
        if has_permission(user.role, Permission.PERSON_READ_ALL):
            return None
        return user.id

    @staticmethod
    def can_read(person: Person, user: User) -> bool:
        if has_permission(user.role, Permission.PERSON_READ_ALL):
            return True
        return person.owner_id == user.id

    @staticmethod
    def can_write(person: Person, user: User) -> bool:
        """Whether ``user`` may modify anything beneath ``person``.

        Note that this is deliberately independent of ``can_read``: a Reviewer
        reads everything and writes nothing, so the two are not a hierarchy.
        The endpoint has already established that the caller holds the specific
        write capability it needs (PERSON_WRITE, SESSION_WRITE, MESSAGE_WRITE);
        what is decided here is only whether *this row* is in reach.
        """
        if has_permission(user.role, Permission.PERSON_WRITE_ALL):
            return True
        return person.owner_id == user.id

    @classmethod
    def assert_readable(
        cls, person: Person | None, user: User, *, entity: str = "Person"
    ) -> Person:
        """Return ``person`` if the caller may read it, else raise.

        Absence and inaccessibility raise the *same* 404, deliberately. A 403 on
        a subject that exists but is not yours confirms the identifier is real,
        which turns the endpoint into an existence oracle over a pseudonymous
        dataset — exactly what ``NotFoundError.for_entity`` was written to avoid.
        """
        if person is None or not cls.can_read(person, user):
            raise NotFoundError.for_entity(entity, "requested")
        return person

    @classmethod
    def assert_writable(cls, person: Person, user: User) -> None:
        """Raise unless the caller may modify data beneath ``person``.

        403 rather than 404 here, and the asymmetry with ``assert_readable`` is
        intentional: this is only ever reached after a successful read, so the
        caller already knows the row exists and hiding the refusal would tell
        them nothing they do not have. What they need to be told is *why* the
        write was refused.
        """
        if not cls.can_write(person, user):
            raise AuthorizationError(
                "This subject belongs to another researcher.",
                code="NOT_RESOURCE_OWNER",
            )
