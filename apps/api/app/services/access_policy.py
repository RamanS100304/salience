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

**Annotation (M5a, ADR-044).** Notes and tags are not writes to a subject's
data: they are judgements *about* it, recorded beside it. So annotating a turn
needs only *read* reach over its subject — which is what lets a Reviewer, who
writes nothing, do the work the role exists for. Changing a note needs one
thing more: being its author, or holding ``NOTE_MODERATE``. Tagging uses the
caller's own vocabulary (ADR-045), decided by ``vocabulary_owner``.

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

    # ------------------------------------------------------------ annotation --
    @staticmethod
    def can_manage_note(author_id: uuid.UUID, user: User) -> bool:
        """Whether ``user`` may edit or delete a note ``author_id`` wrote.

        Assumes the caller has already established read reach over the note's
        turn; a note on a subject you cannot see is a 404 before this is asked.
        """
        if has_permission(user.role, Permission.NOTE_MODERATE):
            return True
        return author_id == user.id

    @classmethod
    def assert_note_manageable(cls, author_id: uuid.UUID, user: User) -> None:
        """Raise unless ``user`` wrote the note or may moderate notes.

        403, not 404: the caller can read the note — it is in the thread they
        are looking at — so hiding it would tell them nothing; what they need to
        hear is that the note is someone else's.
        """
        if not cls.can_manage_note(author_id, user):
            raise AuthorizationError(
                "Only the note's author or an administrator may change it.",
                code="NOT_NOTE_AUTHOR",
            )

    @staticmethod
    def vocabulary_owner(user: User) -> uuid.UUID:
        """Whose tags ``user`` creates, lists and applies: their own (ADR-045).

        Every user, a Reviewer included, owns a vocabulary — tags are not
        subject data, so owning one needs no subject. A shared, organisation-wide
        vocabulary would be a new ADR, and a change to this method alone.
        """
        return user.id
