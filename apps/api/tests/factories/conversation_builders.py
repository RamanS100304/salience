"""Object builders for the M3 tests.

Separate from ``conversation_fakes`` because they answer a different question:
the fakes are what a service talks to, these are the rows it talks about. Both
files are imported by nearly every M3 test, and keeping them apart is what stops
either from growing a dependency on the other.

Every builder fills in plausible defaults so a test names only the field it is
actually about. A test that has to specify eight irrelevant arguments to say
"a person owned by someone else" is a test whose point is buried.
"""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime

from app.core.context import SYSTEM_CONTEXT as SYSTEM
from app.core.enums import SessionChannel, SessionStatus, Speaker
from app.core.ids import uuid7
from app.core.permissions import Role
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.person import Person
from app.models.user import User

__all__ = [
    "SYSTEM",
    "make_message",
    "make_person",
    "make_session",
    "make_user",
]

#: A process-wide counter, so two builders in one test never produce the same
#: code or address. ``itertools.count`` rather than a module-level integer:
#: its increment is a single bytecode step and needs no ``global``.
_counter = itertools.count(1)


def _next() -> int:
    return next(_counter)


def make_user(*, role: Role = Role.RESEARCHER, is_active: bool = True) -> User:
    index = _next()
    user = User(
        email=f"user{index}@example.com",
        password_hash="not-a-real-hash",
        full_name=f"User {index}",
        role=role,
        is_active=is_active,
    )
    user.id = uuid7()
    user.created_at = datetime.now(UTC)
    user.updated_at = user.created_at
    return user


def make_person(
    *,
    owner: User | None = None,
    owner_id: uuid.UUID | None = None,
    code: str | None = None,
    description: str | None = None,
) -> Person:
    index = _next()
    person = Person(
        owner_id=owner.id if owner is not None else (owner_id or uuid7()),
        code=code or f"Person {index}",
        description=description,
        attributes={},
    )
    person.id = uuid7()
    person.created_at = datetime.now(UTC)
    person.updated_at = person.created_at
    person.deleted_at = None
    return person


def make_session(
    *,
    person: Person,
    created_by: User | None = None,
    title: str | None = None,
    status: SessionStatus = SessionStatus.ACTIVE,
    channel: SessionChannel = SessionChannel.CHAT,
    message_count: int = 0,
) -> ConversationSession:
    index = _next()
    session = ConversationSession(
        person_id=person.id,
        created_by=created_by.id if created_by is not None else person.owner_id,
        title=title or f"Session {index}",
        status=status,
        channel=channel,
        started_at=datetime.now(UTC),
        message_count=message_count,
    )
    session.id = uuid7()
    session.created_at = datetime.now(UTC)
    session.updated_at = session.created_at
    session.deleted_at = None
    # Set explicitly rather than left to the ORM: these objects are never
    # flushed, so the eager join that would populate it never runs.
    session.person = person
    return session


def make_message(
    *,
    session: ConversationSession,
    sequence_no: int,
    content: str = "I have not slept properly in three weeks.",
    speaker: Speaker = Speaker.SUBJECT,
    idempotency_key: str | None = None,
) -> Message:
    message = Message(
        session_id=session.id,
        sequence_no=sequence_no,
        speaker=speaker,
        content=content,
        sent_at=datetime.now(UTC),
        idempotency_key=idempotency_key,
    )
    message.id = uuid7()
    message.created_at = datetime.now(UTC)
    message.updated_at = message.created_at
    message.deleted_at = None
    return message
