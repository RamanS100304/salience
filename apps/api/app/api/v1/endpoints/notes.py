"""Reviewer notes (M5a).

Two prefixes, the way analysis has them: a turn's thread lives under the turn
(``/messages/{id}/notes``), and a note is addressable on its own
(``/notes/{id}``) so it can be edited or deleted without knowing its turn.

Every role may read and write notes on any turn it may read (ADR-044). Editing
and deleting are the author's, or an Admin's. The codes this module adds:
``NOTE_NOT_FOUND`` (404), ``NOT_NOTE_AUTHOR`` (403) and
``NOTE_REVISION_CONFLICT`` (409 — someone else edited it first; reload).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUserDep, NoteServiceDep, Pagination, RequestCtx, require_permission
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.annotation import (
    ReviewerNoteCreate,
    ReviewerNoteRead,
    ReviewerNoteRevisionRead,
    ReviewerNoteUpdate,
)
from app.schemas.common import Page, ProblemDetail

#: A turn's thread.
message_router = APIRouter(prefix="/messages", tags=["annotation"])

#: A note addressed directly.
router = APIRouter(prefix="/notes", tags=["annotation"])

RequireNoteWrite = Annotated[User, Depends(require_permission(Permission.NOTE_WRITE))]

_NOT_FOUND: dict[int | str, dict[str, object]] = {
    404: {"model": ProblemDetail, "description": "No such turn or note, or not yours to read"}
}
_CHANGE_ERRORS: dict[int | str, dict[str, object]] = {
    **_NOT_FOUND,
    403: {"model": ProblemDetail, "description": "NOT_NOTE_AUTHOR — the note is someone else's"},
}


@message_router.get(
    "/{message_id}/notes",
    response_model=Page[ReviewerNoteRead],
    responses=_NOT_FOUND,
    summary="Read a turn's notes",
    description="The reviewer notes on one turn, oldest first. Deleted notes are not listed.",
)
async def list_notes(
    message_id: uuid.UUID,
    service: NoteServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
) -> Page[ReviewerNoteRead]:
    return await service.list_for_message(message_id, actor, params)


@message_router.post(
    "/{message_id}/notes",
    response_model=ReviewerNoteRead,
    status_code=status.HTTP_201_CREATED,
    responses=_NOT_FOUND,
    summary="Add a note to a turn",
    description=(
        "Any role may annotate any turn it may read — a Reviewer included. "
        "Allowed on a closed conversation: a note records a judgement beside the "
        "transcript and changes nothing in it."
    ),
)
async def create_note(
    message_id: uuid.UUID,
    data: ReviewerNoteCreate,
    service: NoteServiceDep,
    context: RequestCtx,
    actor: RequireNoteWrite,
) -> ReviewerNoteRead:
    return await service.create(message_id, data, actor, context)


@router.patch(
    "/{note_id}",
    response_model=ReviewerNoteRead,
    responses={
        **_CHANGE_ERRORS,
        409: {
            "model": ProblemDetail,
            "description": "NOTE_REVISION_CONFLICT — edited by someone else since `revision`",
        },
    },
    summary="Edit a note",
    description=(
        "Replaces the body. Send the `revision` you last read: if the note has "
        "been edited since, the edit is refused with 409 rather than written over "
        "the other one. The replaced body is kept, and listed at "
        "GET /notes/{id}/revisions. Only the author, or an Admin, may edit."
    ),
)
async def update_note(
    note_id: uuid.UUID,
    data: ReviewerNoteUpdate,
    service: NoteServiceDep,
    context: RequestCtx,
    actor: RequireNoteWrite,
) -> ReviewerNoteRead:
    return await service.update(note_id, data, actor, context)


@router.delete(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_CHANGE_ERRORS,
    summary="Delete a note",
    description=(
        "Soft delete: the note leaves every thread and count, and its revisions "
        "are kept. Only the author, or an Admin, may delete."
    ),
)
async def delete_note(
    note_id: uuid.UUID,
    service: NoteServiceDep,
    context: RequestCtx,
    actor: RequireNoteWrite,
) -> None:
    await service.delete(note_id, actor, context)


@router.get(
    "/{note_id}/revisions",
    response_model=Page[ReviewerNoteRevisionRead],
    responses=_NOT_FOUND,
    summary="A note's earlier versions",
    description=(
        "Every body the note had before its current one, oldest first, with who "
        "wrote each and when it was replaced. Readable by whoever may read the note."
    ),
)
async def list_note_revisions(
    note_id: uuid.UUID,
    service: NoteServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
) -> Page[ReviewerNoteRevisionRead]:
    return await service.revisions(note_id, actor, params)
