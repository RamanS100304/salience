"""The interfaces the service layer depends on.

Services import these, never the concrete repositories. That is the dependency
inversion in ADR-004, and it has a very practical consequence: every service test
in ``tests/unit`` runs against in-memory fakes that satisfy these protocols, so
the business rules are tested without a database, in milliseconds, deterministically.

Add a method here only when a service actually needs it. A protocol that mirrors
every method of its implementation is not an abstraction, it is a duplicate.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Protocol

from app.core.enums import (
    PersonSort,
    SessionChannel,
    SessionSort,
    SessionStatus,
    SortDirection,
)
from app.core.pagination import CursorParams, PageParams
from app.models.audit_log import AuditLog
from app.models.auth_token import PasswordResetToken, RefreshToken
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.person import Person
from app.models.user import User
from app.repositories.person_repository import PersonWithCounts


class UserRepositoryProtocol(Protocol):
    async def get(self, entity_id: uuid.UUID, *, include_deleted: bool = False) -> User | None: ...

    async def get_by_email(self, email: str) -> User | None: ...

    async def email_exists(self, email: str) -> bool: ...

    async def add(self, entity: User) -> User: ...

    async def paginate(
        self,
        *,
        params: PageParams,
        filters: list[object] | None = None,
        order_by: object | None = None,
        include_deleted: bool = False,
    ) -> tuple[list[User], int]: ...


class RefreshTokenRepositoryProtocol(Protocol):
    async def get_by_hash(self, token_hash: str) -> RefreshToken | None: ...

    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> RefreshToken | None: ...

    async def add(self, entity: RefreshToken) -> RefreshToken: ...

    async def list_active_for_user(self, user_id: uuid.UUID) -> list[RefreshToken]: ...

    async def revoke(self, token: RefreshToken, *, reason: str) -> None: ...

    async def revoke_family(self, family_id: uuid.UUID, *, reason: str) -> int: ...

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, reason: str) -> int: ...


class PasswordResetTokenRepositoryProtocol(Protocol):
    async def get_by_hash(self, token_hash: str) -> PasswordResetToken | None: ...

    async def add(self, entity: PasswordResetToken) -> PasswordResetToken: ...

    async def invalidate_outstanding(self, user_id: uuid.UUID) -> int: ...


class AuditRepositoryProtocol(Protocol):
    async def add(self, entity: AuditLog) -> AuditLog: ...


# --------------------------------------------------------------- M3 aggregates
class PersonRepositoryProtocol(Protocol):
    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> Person | None: ...

    async def add(self, entity: Person) -> Person: ...

    async def update(self, entity: Person, **changes: object) -> Person: ...

    async def soft_delete(self, entity: Person) -> Person: ...

    async def code_is_taken(
        self, *, owner_id: uuid.UUID, code: str, excluding: uuid.UUID | None = None
    ) -> bool: ...

    async def counts_for(self, person_id: uuid.UUID) -> tuple[int, int]: ...

    async def paginate_with_counts(
        self,
        *,
        params: PageParams,
        owner_id: uuid.UUID | None,
        search: str | None = None,
        sort: PersonSort = PersonSort.CREATED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> tuple[list[PersonWithCounts], int]: ...


class ConversationSessionRepositoryProtocol(Protocol):
    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> ConversationSession | None: ...

    async def add(self, entity: ConversationSession) -> ConversationSession: ...

    async def update(
        self, entity: ConversationSession, **changes: object
    ) -> ConversationSession: ...

    async def soft_delete(self, entity: ConversationSession) -> ConversationSession: ...

    async def lock(self, session_id: uuid.UUID) -> bool: ...

    async def adjust_message_count(self, session_id: uuid.UUID, delta: int) -> None: ...

    async def recount_messages(self, session_id: uuid.UUID, live_messages: int) -> None: ...

    async def paginate_sessions(
        self,
        *,
        params: PageParams,
        owner_id: uuid.UUID | None,
        person_id: uuid.UUID | None = None,
        status: SessionStatus | None = None,
        channel: SessionChannel | None = None,
        search: str | None = None,
        sort: SessionSort = SessionSort.STARTED_AT,
        direction: SortDirection = SortDirection.DESC,
    ) -> tuple[list[ConversationSession], int]: ...


class MessageRepositoryProtocol(Protocol):
    async def get(
        self, entity_id: uuid.UUID, *, include_deleted: bool = False
    ) -> Message | None: ...

    async def add(self, entity: Message) -> Message: ...

    async def add_all(self, messages: Sequence[Message]) -> list[Message]: ...

    async def update(self, entity: Message, **changes: object) -> Message: ...

    async def soft_delete(self, entity: Message) -> Message: ...

    async def max_sequence_no(self, session_id: uuid.UUID) -> int: ...

    async def count_live(self, session_id: uuid.UUID) -> int: ...

    async def get_by_idempotency_key(
        self, *, session_id: uuid.UUID, key: str
    ) -> Message | None: ...

    async def page_transcript(
        self, *, session_id: uuid.UUID, params: CursorParams
    ) -> tuple[list[Message], str | None]: ...
