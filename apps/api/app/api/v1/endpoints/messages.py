"""Transcripts.

Two routers, because messages live under two prefixes. The transcript is a
sub-resource of a conversation (``/sessions/{id}/messages``), while an individual
turn is addressable on its own (``/messages/{id}``) so that a note, a tag or a
prediction in a later module can link to it without knowing its session.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status

from app.api.deps import (
    CurrentUserDep,
    CursorPagination,
    MessageServiceDep,
    RequestCtx,
    require_permission,
)
from app.core.pagination import CursorPage
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.analysis import TranscriptMessage
from app.schemas.common import ProblemDetail
from app.schemas.message import (
    MessageBulkCreate,
    MessageBulkResult,
    MessageCreate,
    MessageRead,
    MessageUpdate,
)

#: Turns under a conversation.
transcript_router = APIRouter(prefix="/sessions", tags=["messages"])

#: A turn addressed directly.
router = APIRouter(prefix="/messages", tags=["messages"])

RequireMessageWrite = Annotated[User, Depends(require_permission(Permission.MESSAGE_WRITE))]

IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        max_length=128,
        description=(
            "Optional retry token, unique within the conversation. Repeating a "
            "request with the same key returns the message the first request "
            "created, with status 200 instead of 201, rather than appending a "
            "duplicate turn."
        ),
    ),
]


BulkIdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        max_length=128,
        description=(
            "Optional retry token for this import, unique within the conversation. "
            "Repeating the same import with the same key returns the range the first "
            "request created, with status 200 instead of 201, rather than importing it "
            "twice. Reusing a key for a different import is refused with 409 "
            "IDEMPOTENCY_KEY_REUSED. Mint one per chunk, once, before the first attempt."
        ),
    ),
]


@transcript_router.get(
    "/{session_id}/messages",
    response_model=CursorPage[TranscriptMessage],
    summary="Read a transcript",
    description=(
        "Cursor-paginated in reading order, each turn with its most recent "
        "analysis. Cursors rather than page numbers because a conversation is "
        "append-only: offset pagination over a feed that grows while it is being "
        "read silently repeats or skips turns."
    ),
)
async def list_messages(
    session_id: uuid.UUID,
    service: MessageServiceDep,
    params: CursorPagination,
    actor: CurrentUserDep,
) -> CursorPage[TranscriptMessage]:
    return await service.list_transcript(session_id, actor, params)


@transcript_router.post(
    "/{session_id}/messages",
    response_model=MessageRead,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": MessageRead, "description": "The key was replayed"}},
    summary="Append a message",
    description=(
        "Appends one turn and allocates its sequence number under a row lock on "
        "the conversation. Refused with 409 if the conversation is closed."
    ),
)
async def append_message(
    session_id: uuid.UUID,
    data: MessageCreate,
    service: MessageServiceDep,
    context: RequestCtx,
    response: Response,
    actor: RequireMessageWrite,
    idempotency_key: IdempotencyKey = None,
) -> MessageRead:
    result = await service.append(session_id, data, actor, context, idempotency_key=idempotency_key)
    if result.replayed:
        # 200, not 201: nothing was created by *this* request, and a client
        # rendering an optimistic list needs to know not to add a second row.
        response.status_code = status.HTTP_200_OK
    return result.message


@transcript_router.post(
    "/{session_id}/messages:bulk",
    response_model=MessageBulkResult,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"model": MessageBulkResult, "description": "The key was replayed"},
        409: {
            "model": ProblemDetail,
            "description": "SESSION_CLOSED, or IDEMPOTENCY_KEY_REUSED for a different import",
        },
    },
    summary="Import a transcript",
    description=(
        "Writes a whole conversation in one transaction — all of it or none of "
        "it. Parsing CSV, JSON or pasted text into this shape is the client's "
        "job; the API takes one well-defined structure rather than three. "
        "Accepts an Idempotency-Key, so a chunk whose response was lost can be "
        "retried safely."
    ),
)
async def import_messages(
    session_id: uuid.UUID,
    data: MessageBulkCreate,
    service: MessageServiceDep,
    context: RequestCtx,
    response: Response,
    actor: RequireMessageWrite,
    idempotency_key: BulkIdempotencyKey = None,
) -> MessageBulkResult:
    outcome = await service.bulk_append(
        session_id, data, actor, context, idempotency_key=idempotency_key
    )
    if outcome.replayed:
        # 200, not 201: this request created nothing. The importer reads the
        # range from the body either way.
        response.status_code = status.HTTP_200_OK
    return outcome.result


@router.get(
    "/{message_id}",
    response_model=MessageRead,
    summary="Retrieve a message",
)
async def get_message(
    message_id: uuid.UUID, service: MessageServiceDep, actor: CurrentUserDep
) -> MessageRead:
    return await service.get(message_id, actor)


@router.patch(
    "/{message_id}",
    response_model=MessageRead,
    summary="Edit a message",
    description=(
        "Content, speaker and time only. A message's position in the transcript "
        "is immutable: reordering would invalidate every prediction, note and "
        "report that refers to a position."
    ),
)
async def update_message(
    message_id: uuid.UUID,
    data: MessageUpdate,
    service: MessageServiceDep,
    context: RequestCtx,
    actor: RequireMessageWrite,
) -> MessageRead:
    return await service.update(message_id, data, actor, context)


@router.delete(
    "/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a message",
    description=(
        "Soft delete. The turn keeps its sequence number, so an earlier report "
        "and a later one never disagree about what 'message 12' was."
    ),
)
async def delete_message(
    message_id: uuid.UUID,
    service: MessageServiceDep,
    context: RequestCtx,
    actor: RequireMessageWrite,
) -> None:
    await service.delete(message_id, actor, context)
