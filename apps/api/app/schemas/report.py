"""Wire schemas for reports (M7, architecture §10).

A request names one thing to report on. The two shapes are a discriminated
union on ``scope``, so the generated TypeScript has one type per kind of report
and a conversation request cannot carry a date range by mistake:

* ``SESSION`` — one conversation, whole. Only the zone applies.
* ``PERSON`` — one person over local dates, exactly as the analytics pages take
  them (ADR-055): ``start_date`` and ``end_date`` inclusive, ``timezone``, and
  the trend's ``granularity``. Missing values default the way the analytics
  reads default them, and the server freezes what it resolved on the report.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Final, Literal

from pydantic import BaseModel, Field

from app.core.enums import Granularity, ReportScope, ReportStatus

#: What a failure means, in a sentence a reader can act on.
FAILURE_MESSAGES: Final = {
    "REPORT_RENDER_FAILED": "The PDF could not be made. Try again; if it fails again, tell an "
    "administrator.",
    "REPORT_TIMEOUT": "It took too long to make. Try a shorter date range.",
    "REPORT_SOURCE_UNAVAILABLE": "The person or conversation could no longer be read when the "
    "report was being made.",
    "REPORT_INTERRUPTED": "The server stopped while making it. Try again.",
}

_ZONE = Field(
    default=None,
    max_length=64,
    description="IANA zone every time is drawn in. Default: the caller's settings",
    examples=["Asia/Kolkata"],
)


class ConversationReportRequest(BaseModel):
    scope: Literal[ReportScope.SESSION]
    session_id: uuid.UUID
    timezone: str | None = _ZONE


class PersonReportRequest(BaseModel):
    scope: Literal[ReportScope.PERSON]
    person_id: uuid.UUID
    start_date: date | None = Field(
        default=None, description="First local day, inclusive. Default: 29 days before the end"
    )
    end_date: date | None = Field(
        default=None, description="Last local day, inclusive. Default: today in `timezone`"
    )
    timezone: str | None = _ZONE
    granularity: Granularity | None = Field(
        default=None,
        description="The trend's buckets. Default: day up to 31 days, week up to 183, else month",
    )


ReportRequest = Annotated[
    ConversationReportRequest | PersonReportRequest, Field(discriminator="scope")
]


class ReportRead(BaseModel):
    """A report: what it is about, where it is in its lifecycle, and its file."""

    id: uuid.UUID
    scope: ReportScope
    status: ReportStatus
    person_id: uuid.UUID
    person_code: str = Field(description="The person's code when the report was requested")
    session_id: uuid.UUID | None
    session_title: str | None = Field(
        description="The conversation's title when the report was requested"
    )
    timezone: str = Field(description="The zone every time in the report is drawn in")
    range_start: date | None = Field(description="A person report's first local day")
    range_end: date | None = Field(description="A person report's last local day")
    granularity: Granularity | None
    requested_by: uuid.UUID
    requested_by_name: str
    created_at: datetime
    started_at: datetime | None
    generated_at: datetime | None
    failed_at: datetime | None
    withdrawn_at: datetime | None
    file_size_bytes: int | None
    page_count: int | None
    error_code: str | None = Field(
        description="REPORT_RENDER_FAILED, REPORT_TIMEOUT, REPORT_SOURCE_UNAVAILABLE or "
        "REPORT_INTERRUPTED"
    )
    failure: str | None = Field(description="What a failure means, in a sentence")
    downloadable: bool = Field(description="READY: the file can be downloaded now")
    filename: str = Field(description="The name the download is offered under")


class ReportsCleared(BaseModel):
    """What ``POST /reports:clear`` erased."""

    deleted: int = Field(ge=0, description="How many of the caller's reports were erased")
