"""The audit trail, read-only, for the Admin (ADR-082).

Two reads, each one statement after the caller is loaded:

* ``GET /audit-logs`` — entries newest first, a page at a time, filtered by
  who, which actions and which local days, each with the names of who made it
  and what it was about.
* ``GET /audit-logs/actors`` — whom the "who" filter offers.

Gated on ``audit:read``, which only the Admin holds. Viewing is not recorded,
and nothing here writes: the trail is append-only and its writer is
``AuditService``.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import AuditLogServiceDep, Pagination, require_permission
from app.core.enums import AuditActionName, AuditNoAccount
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.audit import AuditActors, AuditEntryPage
from app.schemas.common import ProblemDetail
from app.services.audit_log_service import AuditLogRequest

router = APIRouter(prefix="/audit-logs", tags=["audit"])

RequireAuditRead = Annotated[User, Depends(require_permission(Permission.AUDIT_READ))]


def audit_log_request(
    actor: Annotated[
        uuid.UUID | None, Query(description="Only entries made by this account")
    ] = None,
    no_account: Annotated[
        AuditNoAccount | None,
        Query(
            description="Only entries no account made: `anonymous`, sign-in attempts with an "
            "address that has no account; `system`, Salience's own. Not with `actor`"
        ),
    ] = None,
    action: Annotated[
        list[AuditActionName] | None,
        Query(description="Only these actions; repeat for several. Default: every action"),
    ] = None,
    renewals: Annotated[
        bool,
        Query(
            description="List the automatic sign-in renewals (`auth.token_refreshed`), left out "
            "by default. Implied when they are the only action asked for"
        ),
    ] = False,
    start_date: Annotated[
        date | None, Query(alias="from", description="First local day, inclusive")
    ] = None,
    end_date: Annotated[
        date | None, Query(alias="to", description="Last local day, inclusive")
    ] = None,
    tz: Annotated[
        str | None,
        Query(
            max_length=64,
            description="IANA zone the days are drawn in. Default: the caller's settings",
            examples=["Asia/Kolkata"],
        ),
    ] = None,
) -> AuditLogRequest:
    return AuditLogRequest(
        actor=actor,
        no_account=no_account,
        actions=tuple(action or ()),
        renewals=renewals,
        start_date=start_date,
        end_date=end_date,
        timezone=tz,
    )


AuditRequest = Annotated[AuditLogRequest, Depends(audit_log_request)]


@router.get(
    "",
    response_model=AuditEntryPage,
    responses={
        403: {"model": ProblemDetail, "description": "PERMISSION_DENIED: not an Admin"},
        422: {
            "model": ProblemDetail,
            "description": "AUDIT_FILTER_CONFLICT, INVALID_TIMEZONE or INVALID_DATE_RANGE",
        },
    },
    summary="Audit trail",
    description=(
        "Entries newest first, with who made each one and what it was about, named as it "
        "reads now and whether it can still be opened. Administrators only."
    ),
)
async def list_audit_entries(
    service: AuditLogServiceDep,
    viewer: RequireAuditRead,
    params: Pagination,
    request: AuditRequest,
) -> AuditEntryPage:
    return await service.entries(request, params, viewer)


@router.get(
    "/actors",
    response_model=AuditActors,
    responses={403: {"model": ProblemDetail, "description": "PERMISSION_DENIED: not an Admin"}},
    summary="Who appears in the audit trail",
    description=(
        "Every account that has made an entry, by name, and whether there are entries no "
        "account made. Administrators only."
    ),
)
async def list_audit_actors(service: AuditLogServiceDep, _viewer: RequireAuditRead) -> AuditActors:
    return await service.actors()
