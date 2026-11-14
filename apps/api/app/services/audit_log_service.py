"""The audit viewer's use cases (ADR-082). Read-only.

The reader finds; this layer decides what a read *is*:

* **Who.** One account, or one of the two kinds of entry no account made
  ("someone without an account", "Salience itself"), never both.
* **Which actions.** Any set of them, the web app's groups included. The
  automatic sign-in renewals (``auth.token_refreshed``, one every fifteen
  minutes of use) are left out unless asked for, or unless they are the only
  action asked for: otherwise they would bury everything a person did.
* **When.** Local days in the reader's zone, both inclusive (ADR-055).

Viewing the trail is not itself recorded: the module changes nothing about
what is recorded (Raman, 2026-11-13).

**Who may read it.** ``audit:read``, which only the Admin holds, and the
Admin reads every subject (``person:read_all``): an entry names people and
conversations without a scope check because no role that holds this
capability has a narrower one. Granting ``audit:read`` to another role must
add one.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from app.core.constants import AUDIT_ANONYMOUS_ACTION
from app.core.enums import AuditActionName, AuditNoAccount, AuditSubjectKind
from app.core.exceptions import ValidationFailedError
from app.core.pagination import PageMeta, PageParams
from app.models.user import User
from app.repositories.protocols import (
    AuditEntryCriteria,
    AuditEntryRow,
    AuditReaderProtocol,
)
from app.schemas.audit import (
    AppliedAuditFilters,
    AuditActor,
    AuditActors,
    AuditEntry,
    AuditEntryPage,
    AuditSubject,
)
from app.services.analytics_range import local_days_to_instants, resolve_zone

RENEWAL: AuditActionName = AuditActionName.AUTH_TOKEN_REFRESHED
_FALLBACK_ZONE = "UTC"


@dataclass(frozen=True, slots=True)
class AuditLogRequest:
    """What the Admin asked for. Every field may be empty."""

    actor: uuid.UUID | None = None
    no_account: AuditNoAccount | None = None
    actions: Sequence[AuditActionName] = field(default_factory=tuple)
    renewals: bool = False
    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None


def _zone(user: User) -> str:
    settings = getattr(user, "settings", None)
    return settings.timezone if settings is not None else _FALLBACK_ZONE


def _actions(request: AuditLogRequest) -> tuple[tuple[AuditActionName, ...], bool]:
    """The actions in the order of the vocabulary, once each, and whether renewals show."""
    asked = set(request.actions)
    actions = tuple(action for action in AuditActionName if action in asked)
    renewals = request.renewals or actions == (RENEWAL,)
    return actions, renewals


def _no_account(row: AuditEntryRow) -> AuditNoAccount | None:
    if row.actor_id is not None:
        return None
    if row.action == AUDIT_ANONYMOUS_ACTION:
        return AuditNoAccount.ANONYMOUS
    return AuditNoAccount.SYSTEM


def _text(changes: dict[str, object], key: str) -> str | None:
    value = changes.get(key)
    return value if isinstance(value, str) else None


def _uuid(changes: dict[str, object], key: str) -> uuid.UUID | None:
    value = _text(changes, key)
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _deleted(row: AuditEntryRow, *, levels: int) -> AuditSubjectKind | None:
    """The nearest deleted record on the chain: message (``levels=3``), conversation, person."""
    chain = (
        (AuditSubjectKind.MESSAGE, row.message_deleted),
        (AuditSubjectKind.CONVERSATION, row.session_deleted),
        (AuditSubjectKind.PERSON, row.person_deleted),
    )[3 - levels :]
    return next((kind for kind, deleted in chain if deleted), None)


def _message(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    """A message, or the message a note is on. Opened in its conversation."""
    found = row.message_id is not None
    message_id = row.message_id or (
        entity_id if row.entity_type == "message" else _uuid(row.changes, "message_id")
    )
    deleted = _deleted(row, levels=3) if found else None
    return AuditSubject(
        kind=AuditSubjectKind.MESSAGE,
        id=message_id or entity_id,
        name=None,
        exists=found and deleted is None,
        deleted=deleted,
        person_id=row.person_id,
        person_code=row.person_code,
        session_id=row.session_id or _uuid(row.changes, "session_id"),
        session_title=row.session_title,
        sequence_no=row.message_sequence_no,
    )


def _person(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    code = row.person_code or _text(row.changes, "code")
    return AuditSubject(
        kind=AuditSubjectKind.PERSON,
        id=entity_id,
        name=code,
        exists=row.person_id is not None and not row.person_deleted,
        deleted=AuditSubjectKind.PERSON if row.person_deleted else None,
        person_id=entity_id,
        person_code=code,
    )


def _conversation(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    title = row.session_title or _text(row.changes, "title")
    return AuditSubject(
        kind=AuditSubjectKind.CONVERSATION,
        id=entity_id,
        name=title,
        exists=row.session_id is not None and not row.session_deleted and not row.person_deleted,
        deleted=_deleted(row, levels=2) if row.session_id is not None else None,
        person_id=row.person_id,
        person_code=row.person_code,
        session_id=entity_id,
        session_title=title,
    )


def _report(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    """A report still there is named by what it was on; an erased one has no row (ADR-075)."""
    return AuditSubject(
        kind=AuditSubjectKind.REPORT,
        id=entity_id,
        name=None,
        exists=row.report_id is not None,
        deleted=None if row.report_id is not None else AuditSubjectKind.REPORT,
        person_code=row.report_person_code,
        session_title=row.report_session_title,
        report_scope=row.report_scope,
    )


def _account(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    return AuditSubject(
        kind=AuditSubjectKind.ACCOUNT, id=entity_id, name=row.account_name, exists=None
    )


def _tag(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    """Never named: a tag's name is a judgement about a person (backend invariant 14)."""
    return AuditSubject(kind=AuditSubjectKind.TAG, id=entity_id, name=None, exists=None)


def _sign_in(row: AuditEntryRow, entity_id: uuid.UUID) -> AuditSubject:
    """A signed-in device (a refresh-token family). It has no page."""
    return AuditSubject(kind=AuditSubjectKind.SIGN_IN, id=entity_id, name=None, exists=None)


#: How each recorded ``entity_type`` is named. An entry about anything else
#: (none is recorded today) has no subject; its raw columns still travel.
_SUBJECTS: Final[dict[str, Callable[[AuditEntryRow, uuid.UUID], AuditSubject]]] = {
    "person": _person,
    "conversation_session": _conversation,
    "message": _message,
    "reviewer_note": _message,
    "report": _report,
    "user": _account,
    "tag": _tag,
    "refresh_token": _sign_in,
}


def _subject(row: AuditEntryRow) -> AuditSubject | None:
    """What the entry was about, named as it reads now."""
    if row.entity_id is None or row.entity_type is None:
        return None
    build = _SUBJECTS.get(row.entity_type)
    return build(row, row.entity_id) if build is not None else None


def _entry(row: AuditEntryRow) -> AuditEntry:
    actor = (
        AuditActor(
            id=row.actor_id,
            full_name=row.actor_name or "",
            role=row.actor_role,
            email=row.actor_email or "",
        )
        if row.actor_id is not None and row.actor_role is not None
        else None
    )
    return AuditEntry(
        id=row.id,
        created_at=row.created_at,
        action=AuditActionName(row.action),
        actor=actor,
        no_account=_no_account(row),
        subject=_subject(row),
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        ip_address=row.ip_address,
        user_agent=row.user_agent,
        changes=row.changes,
    )


class AuditLogService:
    def __init__(self, reader: AuditReaderProtocol) -> None:
        self._reader = reader

    async def entries(
        self, request: AuditLogRequest, params: PageParams, viewer: User
    ) -> AuditEntryPage:
        if request.actor is not None and request.no_account is not None:
            raise ValidationFailedError(
                "Choose one account, or entries no account made, not both.",
                code="AUDIT_FILTER_CONFLICT",
                errors=[{"field": "query.no_account", "message": "Not with `actor`"}],
            )
        zone = resolve_zone(request.timezone, _zone(viewer))
        start, end = local_days_to_instants(request.start_date, request.end_date, zone)
        actions, renewals = _actions(request)
        criteria = AuditEntryCriteria(
            actor_id=request.actor,
            no_account=request.no_account,
            actions=tuple(actions),
            excluded=() if renewals else (RENEWAL,),
            start=start,
            end=end,
        )
        rows, total = await self._reader.entries(criteria, offset=params.offset, limit=params.limit)
        return AuditEntryPage(
            items=[_entry(row) for row in rows],
            meta=PageMeta.build(params=params, total_items=total),
            filters=AppliedAuditFilters(
                actor=request.actor,
                no_account=request.no_account,
                action=list(actions),
                renewals=renewals,
                start_date=request.start_date,
                end_date=request.end_date,
                timezone=zone,
            ),
        )

    async def actors(self) -> AuditActors:
        rows = await self._reader.actors()
        return AuditActors(
            accounts=[
                AuditActor(id=row.id, full_name=row.full_name, role=row.role, email=row.email)
                for row in rows.accounts
            ],
            anonymous=rows.anonymous,
            system=rows.system,
        )
