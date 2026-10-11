"""Reports (M7, architecture §10).

* ``POST /reports`` — ask for a report on a conversation or on a person over a
  date range. Answers **202** with the report ``PENDING``; the PDF is made after
  the response (ADR-067), and ``GET /reports/{id}`` follows it to ``READY``. A
  repeated ``Idempotency-Key`` answers **200** with the report the first request
  made.
* ``GET /reports`` — the caller's history, newest first. An Admin may ask for
  everyone's with ``everyone=true`` (``report:read_all``).
* ``GET /reports/{id}`` — one report: its status, and why it failed.
* ``GET /reports/{id}/download`` — the PDF, as an attachment.

Every role may ask for a report on anything it can read (``report:generate`` is
baseline; the read scope is ``ConversationAccessPolicy``'s). A source outside
the scope, and another user's report, answer the same 404 as one that does not
exist. Codes this module adds: 409 ``REPORT_NOT_READY``, ``REPORT_WITHDRAWN``,
``IDEMPOTENCY_KEY_REUSED``; 429 ``REPORT_QUEUE_FULL``; 500 ``REPORT_FILE_MISSING``.
"""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Header, Query, Response, status

from app.api.deps import (
    Pagination,
    ReportRunnerDep,
    ReportServiceDep,
    RequestCtx,
    require_permission,
)
from app.core.constants import REPORT_CONTENT_TYPE
from app.core.enums import ReportStatus
from app.core.pagination import Page
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.common import ProblemDetail
from app.schemas.report import ReportRead, ReportRequest
from app.services.report_service import to_read

router = APIRouter(prefix="/reports", tags=["reports"])

RequireReports = Annotated[User, Depends(require_permission(Permission.REPORT_GENERATE))]

ReportIdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        max_length=128,
        description=(
            "Optional retry token, unique per user. Repeating a request with the same "
            "key returns the report the first request made, with status 200 instead of "
            "202, rather than making a second. Reusing a key for a different report is "
            "refused with 409 IDEMPOTENCY_KEY_REUSED. Mint one per click, once."
        ),
    ),
]

_NOT_FOUND: dict[int | str, dict[str, object]] = {
    404: {"model": ProblemDetail, "description": "No such report, or not yours"}
}


@router.post(
    "",
    response_model=ReportRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"model": ReportRead, "description": "Replayed: this key already made a report"},
        404: {
            "model": ProblemDetail,
            "description": "No such person or conversation, or not one the caller may read",
        },
        409: {"model": ProblemDetail, "description": "IDEMPOTENCY_KEY_REUSED"},
        422: {
            "model": ProblemDetail,
            "description": "INVALID_TIMEZONE, INVALID_DATE_RANGE or DATE_RANGE_TOO_LONG",
        },
        429: {"model": ProblemDetail, "description": "REPORT_QUEUE_FULL"},
    },
    summary="Ask for a report",
    description=(
        "Records the report as PENDING and answers at once; the PDF is made after the "
        "response. Follow it with GET /reports/{id}."
    ),
)
async def request_report(
    data: Annotated[ReportRequest, Body()],
    response: Response,
    service: ReportServiceDep,
    runner: ReportRunnerDep,
    context: RequestCtx,
    actor: RequireReports,
    idempotency_key: ReportIdempotencyKey = None,
) -> ReportRead:
    row, created = await service.request(data, actor, context, idempotency_key=idempotency_key)
    if not created:
        response.status_code = status.HTTP_200_OK
    if row.report.status is ReportStatus.PENDING:
        # After the commit: the runner's claim must find the row. Submitting a
        # replayed PENDING report again is harmless — a claim succeeds once.
        runner.submit(row.report.id)
    return to_read(row)


@router.get(
    "",
    response_model=Page[ReportRead],
    summary="Report history",
    description="Newest first. The caller's own, or everyone's for `report:read_all`.",
)
async def list_reports(
    service: ReportServiceDep,
    pagination: Pagination,
    actor: RequireReports,
    everyone: Annotated[
        bool,
        Query(
            description="Everyone's reports, for a holder of `report:read_all`; ignored otherwise"
        ),
    ] = False,
) -> Page[ReportRead]:
    rows, total = await service.list(actor, pagination, everyone=everyone)
    return Page[ReportRead].build(
        items=[to_read(row) for row in rows], params=pagination, total_items=total
    )


@router.get(
    "/{report_id}",
    response_model=ReportRead,
    responses=_NOT_FOUND,
    summary="One report",
)
async def get_report(
    report_id: uuid.UUID, service: ReportServiceDep, actor: RequireReports
) -> ReportRead:
    return to_read(await service.get(report_id, actor))


@router.get(
    "/{report_id}/download",
    response_class=Response,
    responses={
        200: {"content": {REPORT_CONTENT_TYPE: {}}, "description": "The PDF"},
        **_NOT_FOUND,
        409: {"model": ProblemDetail, "description": "REPORT_NOT_READY or REPORT_WITHDRAWN"},
        500: {"model": ProblemDetail, "description": "REPORT_FILE_MISSING"},
    },
    summary="Download a report",
    description="The PDF, as an attachment. Every download is recorded in the audit log.",
)
async def download_report(
    report_id: uuid.UUID,
    service: ReportServiceDep,
    context: RequestCtx,
    actor: RequireReports,
) -> Response:
    download = await service.download(report_id, actor, context)
    return Response(
        content=download.data,
        media_type=REPORT_CONTENT_TYPE,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{download.filename}"; '
                f"filename*=UTF-8''{quote(download.filename)}"
            ),
            # Clinical-adjacent data: never cached by a browser or a proxy.
            "Cache-Control": "no-store, private",
            "X-Content-Type-Options": "nosniff",
        },
    )
