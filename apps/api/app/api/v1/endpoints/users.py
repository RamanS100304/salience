"""User administration.

M1 ships the read side, which is what proves the RBAC chain end to end: a
Researcher calling this gets 403 from ``require_permission`` before any query
runs. M9 adds role changes, deactivation, and the management UI on top.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import Pagination, UserServiceDep, require_permission
from app.core.pagination import Page
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.user import UserPublic

router = APIRouter(prefix="/users", tags=["users"])

#: Gate on the capability, not the role name. If ADMIN is ever split into
#: separate administrative roles, this endpoint keeps working unchanged.
RequireUserManagement = Annotated[User, Depends(require_permission(Permission.USER_MANAGE))]


@router.get(
    "",
    response_model=Page[UserPublic],
    summary="List accounts",
    description="Administrators only. Gated on the USER_MANAGE capability.",
)
async def list_users(
    service: UserServiceDep,
    params: Pagination,
    _admin: RequireUserManagement,
) -> Page[UserPublic]:
    return await service.list_users(params)
