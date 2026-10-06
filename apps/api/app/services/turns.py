"""Resolving a turn addressed by its own id (M5a).

Analysis, notes and tags all address a turn directly — ``/messages/{id}/…`` —
and all authorize it through its conversation's subject. This is the one way
they do it: the turn, its conversation and its subject in one statement, then
the read check ``SessionService`` applies to every conversation.

**One 404 for both reasons.** A turn that does not exist and a turn on a subject
the caller may not read answer the same ``MESSAGE_NOT_FOUND``. Letting the
second surface as the conversation's ``SESSION_NOT_FOUND`` would tell a caller
that the identifier is real — the existence oracle ``NotFoundError.for_entity``
exists to prevent.
"""

from __future__ import annotations

import uuid

from app.core.exceptions import NotFoundError
from app.models.message import Message
from app.models.user import User
from app.repositories.protocols import MessageRepositoryProtocol
from app.services.session_service import SessionService


async def readable_turn(
    messages: MessageRepositoryProtocol,
    session_service: SessionService,
    message_id: uuid.UUID,
    actor: User,
    *,
    lock: bool = False,
) -> Message:
    """A live turn the caller may read, loaded with its conversation and subject."""
    message = await messages.get_with_session(message_id, lock=lock)
    if message is None:
        raise NotFoundError.for_entity("Message", message_id)
    try:
        session_service.check_readable(message.session, actor)
    except NotFoundError:
        raise NotFoundError.for_entity("Message", message_id) from None
    return message
