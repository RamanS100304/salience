"""Subjects of analysis.

Thin by design: validate, delegate, serialise. The ownership decision is not
here — it is in ``ConversationAccessPolicy``, called by the service. The guards
on these routes answer only "may this role do this kind of thing at all", which
is half of the two-layer rule in architecture §6.3.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status

from app.api.deps import (
    CurrentUserDep,
    Pagination,
    PersonServiceDep,
    RequestCtx,
    SessionServiceDep,
    remove_withdrawn_report_files,
    require_permission,
)
from app.core.enums import PersonSort, SessionSort, SessionStatus, SortDirection
from app.core.pagination import Page
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.conversation_session import ConversationSessionRead
from app.schemas.person import PersonCreate, PersonRead, PersonUpdate

router = APIRouter(prefix="/persons", tags=["persons"])

RequirePersonWrite = Annotated[User, Depends(require_permission(Permission.PERSON_WRITE))]
RequirePersonDelete = Annotated[User, Depends(require_permission(Permission.PERSON_DELETE))]

SearchQuery = Annotated[
    str | None,
    Query(max_length=200, description="Matches the code or the description, case-insensitively"),
]


@router.get(
    "",
    response_model=Page[PersonRead],
    summary="List subjects",
    description=(
        "Scoped to what the caller may read: a Researcher sees the subjects they "
        "own, an Admin and a Reviewer see all of them. Each row carries its "
        "session and message totals, computed in the same query."
    ),
)
async def list_persons(
    service: PersonServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
    search: SearchQuery = None,
    sort: PersonSort = PersonSort.CREATED_AT,
    direction: SortDirection = SortDirection.DESC,
) -> Page[PersonRead]:
    return await service.list_persons(
        params=params, actor=actor, search=search, sort=sort, direction=direction
    )


@router.post(
    "",
    response_model=PersonRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a subject",
    description=(
        "The owner is the authenticated user and is never read from the request "
        "body. Codes are unique within one researcher's own subjects, so two "
        "researchers may each have a 'Person A'."
    ),
)
async def create_person(
    data: PersonCreate,
    service: PersonServiceDep,
    context: RequestCtx,
    actor: RequirePersonWrite,
) -> PersonRead:
    return await service.create(data, actor, context)


@router.get(
    "/{person_id}",
    response_model=PersonRead,
    summary="Retrieve a subject",
    description=(
        "Answers 404 both for a subject that does not exist and for one the "
        "caller may not read — distinguishing them would confirm that an "
        "identifier is real."
    ),
)
async def get_person(
    person_id: uuid.UUID, service: PersonServiceDep, actor: CurrentUserDep
) -> PersonRead:
    return await service.get(person_id, actor)


@router.patch(
    "/{person_id}",
    response_model=PersonRead,
    summary="Update a subject",
    description="Partial. Omitted fields are left untouched.",
)
async def update_person(
    person_id: uuid.UUID,
    data: PersonUpdate,
    service: PersonServiceDep,
    context: RequestCtx,
    actor: RequirePersonWrite,
) -> PersonRead:
    return await service.update(person_id, data, actor, context)


@router.get(
    "/{person_id}/sessions",
    response_model=Page[ConversationSessionRead],
    tags=["sessions"],
    summary="List a subject's conversations",
    description=(
        "The subject is authorized first, so asking for one the caller may not "
        "read answers 404 rather than an empty page — an empty page would let a "
        "caller probe for which identifiers exist."
    ),
)
async def list_person_sessions(
    person_id: uuid.UUID,
    service: SessionServiceDep,
    params: Pagination,
    actor: CurrentUserDep,
    status_filter: Annotated[SessionStatus | None, Query(alias="status")] = None,
    sort: SessionSort = SessionSort.STARTED_AT,
    direction: SortDirection = SortDirection.DESC,
) -> Page[ConversationSessionRead]:
    return await service.list_sessions(
        params=params,
        actor=actor,
        person_id=person_id,
        status=status_filter,
        sort=sort,
        direction=direction,
    )


@router.delete(
    "/{person_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a subject",
    description=(
        "Soft delete (ADR-007). The subject's sessions and messages are retained "
        "and become unreachable, so restoring the subject restores the whole "
        "conversation history rather than an empty shell."
    ),
)
async def delete_person(
    person_id: uuid.UUID,
    service: PersonServiceDep,
    context: RequestCtx,
    actor: RequirePersonDelete,
    request: Request,
    background: BackgroundTasks,
) -> None:
    await service.delete(person_id, actor, context)
    # The delete withdrew this person's reports in the same transaction (a
    # trigger, ADR-071); their files go after the response (M7).
    background.add_task(remove_withdrawn_report_files, request.app)
