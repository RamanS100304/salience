"""Tags (M5a).

Every user — a Reviewer included — owns a tag vocabulary and tags turns with
it (ADR-045). ``GET/POST /tags`` are the caller's vocabulary;
``PUT /messages/{id}/tags`` sets the caller's own tags on a turn and leaves
everyone else's alone. The codes this module adds: ``TAG_NAME_TAKEN`` (409) and
``UNKNOWN_TAGS`` (422, each offending position named in ``errors``).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUserDep, Pagination, RequestCtx, TagServiceDep, require_permission
from app.core.permissions import Permission
from app.models.tag import MAX_TAG_NAME_LENGTH
from app.models.user import User
from app.schemas.annotation import MessageTags, MessageTagsUpdate, TagCreate, TagRead
from app.schemas.common import Page, ProblemDetail

#: The caller's vocabulary.
router = APIRouter(prefix="/tags", tags=["annotation"])

#: Tags on a turn.
message_router = APIRouter(prefix="/messages", tags=["annotation"])

RequireTagWrite = Annotated[User, Depends(require_permission(Permission.TAG_WRITE))]


@router.get(
    "",
    response_model=Page[TagRead],
    summary="Your tag vocabulary",
    description="The caller's own tags, alphabetically, optionally narrowed by name.",
)
async def list_tags(
    service: TagServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
    q: Annotated[
        str | None,
        Query(max_length=MAX_TAG_NAME_LENGTH, description="Part of a tag name, any case"),
    ] = None,
) -> Page[TagRead]:
    return await service.vocabulary(actor, params, search=q)


@router.post(
    "",
    response_model=TagRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ProblemDetail, "description": "TAG_NAME_TAKEN — names ignore case"}},
    summary="Add a tag to your vocabulary",
)
async def create_tag(
    data: TagCreate,
    service: TagServiceDep,
    context: RequestCtx,
    actor: RequireTagWrite,
) -> TagRead:
    return await service.create(data, actor, context)


@message_router.put(
    "/{message_id}/tags",
    response_model=MessageTags,
    responses={
        404: {"model": ProblemDetail, "description": "No such turn, or not yours to read"},
        422: {
            "model": ProblemDetail,
            "description": "UNKNOWN_TAGS — an id that is not one of your own tags",
        },
    },
    summary="Set your tags on a turn",
    description=(
        "Replaces the caller's own tags on this turn with exactly `tag_ids` — "
        "send an empty list to remove them all. Tags other people applied are "
        "left as they are. Answers with every tag on the turn, so a client can "
        "replace its copy. Allowed on a closed conversation."
    ),
)
async def replace_message_tags(
    message_id: uuid.UUID,
    data: MessageTagsUpdate,
    service: TagServiceDep,
    context: RequestCtx,
    actor: RequireTagWrite,
) -> MessageTags:
    return await service.replace_on_message(message_id, data, actor, context)
