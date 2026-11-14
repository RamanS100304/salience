"""The audit viewer's wire shapes (ADR-082).

An entry carries facts, not sentences: who, which action, what it was about
and whether that can still be opened. The web app words them for a clinician
reader; the raw columns travel too, for the entry's folded Technical details.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import AuditActionName, AuditNoAccount, AuditSubjectKind, ReportScope
from app.core.pagination import PageMeta
from app.core.permissions import Role


class AuditActor(BaseModel):
    """The account that made an entry, or whose account an attempt named."""

    id: uuid.UUID
    full_name: str
    role: Role
    email: str


class AuditSubject(BaseModel):
    """What an entry was about, named as it reads now.

    ``name`` is a person's code, a conversation's title, or an account's name;
    null for a message (named by its number and conversation), a report (by
    what it was on), a tag (never named) and a signed-in device. The ``person_*``
    and ``session_*`` fields say whose and where. ``exists`` is whether it can
    still be opened: false once deleted; null for kinds that have no page.
    ``deleted`` says which record on its chain was deleted, the nearest first:
    a message, the conversation it is in, or the person; a report once erased.
    """

    kind: AuditSubjectKind
    id: uuid.UUID
    name: str | None
    exists: bool | None
    deleted: AuditSubjectKind | None = Field(
        default=None,
        description="Which record was deleted, so this one cannot be opened: the record "
        "itself, or the conversation or person it belongs to. Null when nothing was",
    )
    person_id: uuid.UUID | None = None
    person_code: str | None = None
    session_id: uuid.UUID | None = None
    session_title: str | None = None
    sequence_no: int | None = Field(
        default=None, description="A message's number in its conversation"
    )
    report_scope: ReportScope | None = None


class AuditEntry(BaseModel):
    """One entry in the audit trail."""

    id: uuid.UUID
    created_at: datetime
    action: AuditActionName
    actor: AuditActor | None = Field(description="Null when no account made it: see `no_account`")
    no_account: AuditNoAccount | None = Field(
        description="Set when `actor` is null: someone without an account, or Salience itself"
    )
    subject: AuditSubject | None = Field(description="Null when the entry is about nothing stored")
    entity_type: str | None = Field(description="As recorded, for Technical details")
    entity_id: uuid.UUID | None = Field(description="As recorded, for Technical details")
    ip_address: str | None
    user_agent: str | None
    changes: dict[str, Any] = Field(
        description="As recorded: ids, counts and reasons; never a credential, a note's text "
        "or a message's text"
    )


class AppliedAuditFilters(BaseModel):
    """The filters as the server read them."""

    actor: uuid.UUID | None
    no_account: AuditNoAccount | None
    action: list[AuditActionName]
    renewals: bool = Field(
        description="Whether automatic sign-in renewals are listed. True when asked for, "
        "or when renewals are the only action asked for"
    )
    start_date: date | None
    end_date: date | None
    timezone: str = Field(description="The zone the dates are days in (ADR-055)")


class AuditEntryPage(BaseModel):
    """A page of entries, newest first."""

    items: list[AuditEntry]
    meta: PageMeta
    filters: AppliedAuditFilters


class AuditActors(BaseModel):
    """Who the "who" filter offers: the accounts in the trail, by name."""

    accounts: list[AuditActor]
    anonymous: bool = Field(description="Whether there are sign-in attempts with no account")
    system: bool = Field(description="Whether Salience has made entries of its own")
