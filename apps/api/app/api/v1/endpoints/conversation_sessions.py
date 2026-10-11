"""Conversations.

Mounted at ``/sessions``. The name in code is ``conversation_sessions``
throughout, because ``session`` already means a SQLAlchemy session and an
authentication session elsewhere in this codebase.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status

from app.api.deps import (
    CurrentUserDep,
    Pagination,
    RequestCtx,
    SessionServiceDep,
    remove_withdrawn_report_files,
    require_permission,
)
from app.core.enums import SessionChannel, SessionSort, SessionStatus, SortDirection
from app.core.pagination import Page
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.conversation_session import (
    ConversationSessionCreate,
    ConversationSessionRead,
    ConversationSessionUpdate,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])

RequireSessionWrite = Annotated[User, Depends(require_permission(Permission.SESSION_WRITE))]


@router.get(
    "",
    response_model=Page[ConversationSessionRead],
    summary="List conversations",
    description=(
        "Across every subject the caller may read, newest first by default. "
        "Filterable by subject, status and channel."
    ),
)
async def list_sessions(
    service: SessionServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
    person_id: uuid.UUID | None = None,
    status_filter: Annotated[SessionStatus | None, Query(alias="status")] = None,
    channel: SessionChannel | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    sort: SessionSort = SessionSort.STARTED_AT,
    direction: SortDirection = SortDirection.DESC,
) -> Page[ConversationSessionRead]:
    return await service.list_sessions(
        params=params,
        actor=actor,
        person_id=person_id,
        status=status_filter,
        channel=channel,
        search=search,
        sort=sort,
        direction=direction,
    )


@router.post(
    "",
    response_model=ConversationSessionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a conversation",
    description=(
        "``started_at`` defaults to now but should carry the real time of the "
        "conversation when one is being imported — every analytics bucket reads "
        "it rather than the row's creation time."
    ),
)
async def create_session(
    data: ConversationSessionCreate,
    service: SessionServiceDep,
    context: RequestCtx,
    actor: RequireSessionWrite,
) -> ConversationSessionRead:
    return await service.create(data, actor, context)


@router.get(
    "/{session_id}",
    response_model=ConversationSessionRead,
    summary="Retrieve a conversation",
)
async def get_session(
    session_id: uuid.UUID, service: SessionServiceDep, actor: CurrentUserDep
) -> ConversationSessionRead:
    return await service.get(session_id, actor)


@router.patch(
    "/{session_id}",
    response_model=ConversationSessionRead,
    summary="Update a conversation",
    description=(
        "Partial. Setting the status to CLOSED stamps ``ended_at`` if the "
        "session is still open, so a closed conversation always has a duration."
    ),
)
async def update_session(
    session_id: uuid.UUID,
    data: ConversationSessionUpdate,
    service: SessionServiceDep,
    context: RequestCtx,
    actor: RequireSessionWrite,
) -> ConversationSessionRead:
    return await service.update(session_id, data, actor, context)


@router.delete(
    "/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a conversation",
    description="Soft delete (ADR-007). Its messages are retained and become unreachable.",
)
async def delete_session(
    session_id: uuid.UUID,
    service: SessionServiceDep,
    context: RequestCtx,
    actor: RequireSessionWrite,
    request: Request,
    background: BackgroundTasks,
) -> None:
    await service.delete(session_id, actor, context)
    # The delete withdrew this conversation's reports in the same transaction
    # (a trigger, ADR-071); their files go after the response (M7).
    background.add_task(remove_withdrawn_report_files, request.app)
