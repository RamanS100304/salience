"""The audit viewer's reads (ADR-082): one statement per read, never a write.

``AuditRepository`` stays the writer and only adds rows; nothing here can
change one. The table is append-only by design (``app/models/audit_log.py``).

**What an entry was about** is resolved in the same statement, for the page's
rows only: a person by its code, a conversation by its title and person, a
message (or a note on it — the note's message comes from the entry's
``changes``) by its number, conversation and person, a report by what it was
on, an account by its name. Every record on that chain is soft-deleted
(ADR-007) except a report, which is erased whole (ADR-075), so a deleted
person or conversation is still named, and a report that no longer exists
simply has no row.

**Who** is a ``WHERE`` fragment written in or left out, as in
``search_repository`` (backend invariant 21): "someone without an account"
and "Salience itself" are rows with no actor, told apart by the action.

**Composed from constant fragments only**; every value a caller supplies
travels as a bound parameter.

**One statement.** The entries are counted and the page taken from the same
CTE, so the total and the page cannot disagree, and a page past the end still
knows the total. Newest first, the id breaking ties, through
``ix_audit_logs_created_at``.
"""

from __future__ import annotations

import json
from typing import Any, Final

from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AUDIT_ANONYMOUS_ACTION as ANONYMOUS_ACTION
from app.core.enums import AuditNoAccount
from app.repositories.protocols import (
    AuditActorRow,
    AuditActorRows,
    AuditEntryCriteria,
    AuditEntryRow,
)

_ENTRIES_ADAPTER = TypeAdapter(tuple[AuditEntryRow, ...])
_ACTORS_ADAPTER = TypeAdapter(tuple[AuditActorRow, ...])

_ACTOR: Final[str] = " AND a.actor_id = :actor_id"
_ANONYMOUS: Final[str] = " AND a.actor_id IS NULL AND a.action = :anonymous_action"
_SYSTEM: Final[str] = " AND a.actor_id IS NULL AND a.action <> :anonymous_action"
_ACTIONS: Final[str] = " AND a.action = ANY(CAST(:actions AS text[]))"
_EXCLUDED: Final[str] = " AND a.action <> ALL(CAST(:excluded AS text[]))"
_FROM: Final[str] = " AND a.created_at >= :start"
_UNTIL: Final[str] = " AND a.created_at < :end"

#: A note's entry names its message in ``changes``. Written by the service as
#: ``str(uuid)``; anything else is not followed, rather than failing the page.
_UUID_TEXT: Final[str] = (
    "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

_ENTRIES: Final[str] = """
WITH entries AS (
    SELECT a.id, a.created_at
    FROM audit_logs AS a
    WHERE TRUE__WHERE__
),
page AS (
    SELECT e.id, row_number() OVER (ORDER BY e.created_at DESC, e.id DESC) AS position
    FROM entries AS e
    ORDER BY e.created_at DESC, e.id DESC
    LIMIT CAST(:limit AS integer) OFFSET CAST(:offset AS integer)
),
page_rows AS (
    SELECT pg.position, a.id, a.created_at, a.action,
           u.id AS actor_id, u.full_name AS actor_name, u.role::text AS actor_role,
           u.email::text AS actor_email,
           a.entity_type, a.entity_id, host(a.ip_address) AS ip_address, a.user_agent,
           a.changes,
           m.id AS message_id, m.sequence_no AS message_sequence_no,
           (m.deleted_at IS NOT NULL) AS message_deleted,
           cs.id AS session_id, cs.title AS session_title,
           (cs.deleted_at IS NOT NULL) AS session_deleted,
           p.id AS person_id, p.code AS person_code,
           (p.deleted_at IS NOT NULL) AS person_deleted,
           r.id AS report_id, r.scope::text AS report_scope,
           r.person_code AS report_person_code, r.session_title AS report_session_title,
           su.id AS account_id, su.full_name AS account_name
    FROM page AS pg
    JOIN audit_logs AS a ON a.id = pg.id
    LEFT JOIN users AS u ON u.id = a.actor_id
    LEFT JOIN messages AS m ON m.id = CASE
        WHEN a.entity_type = 'message' THEN a.entity_id
        WHEN a.entity_type = 'reviewer_note' AND a.changes->>'message_id' ~ :uuid_text
            THEN CAST(a.changes->>'message_id' AS uuid)
    END
    LEFT JOIN conversation_sessions AS cs ON cs.id = CASE
        WHEN a.entity_type = 'conversation_session' THEN a.entity_id ELSE m.session_id END
    LEFT JOIN persons AS p ON p.id = CASE
        WHEN a.entity_type = 'person' THEN a.entity_id ELSE cs.person_id END
    LEFT JOIN reports AS r ON a.entity_type = 'report' AND r.id = a.entity_id
    LEFT JOIN users AS su ON a.entity_type = 'user' AND su.id = a.entity_id
)
SELECT
    (SELECT count(*) FROM entries) AS total,
    (SELECT coalesce(json_agg(row_to_json(x) ORDER BY x.position), '[]'::json)
     FROM page_rows AS x) AS items"""

#: Everyone who appears in the trail, by name, and whether entries no account
#: made exist. Driven from the users, who are few, through ``ix_audit_logs_actor_id``.
_ACTORS: Final[str] = """
SELECT
    (SELECT coalesce(json_agg(json_build_object(
                'id', u.id, 'full_name', u.full_name, 'role', u.role, 'email', u.email)
            ORDER BY lower(u.full_name), u.id), '[]'::json)
     FROM users AS u
     WHERE EXISTS (SELECT 1 FROM audit_logs AS a WHERE a.actor_id = u.id)) AS accounts,
    EXISTS (SELECT 1 FROM audit_logs AS a
            WHERE a.actor_id IS NULL AND a.action = :anonymous_action) AS anonymous,
    EXISTS (SELECT 1 FROM audit_logs AS a
            WHERE a.actor_id IS NULL AND a.action <> :anonymous_action) AS system"""


def _document(value: Any) -> Any:
    """asyncpg hands ``json`` back as text; anything else is already a value."""
    return json.loads(value) if isinstance(value, str) else value


def _where(criteria: AuditEntryCriteria) -> str:
    """The constant fragments this read needs, in a fixed order."""
    where = ""
    if criteria.actor_id is not None:
        where += _ACTOR
    elif criteria.no_account is AuditNoAccount.ANONYMOUS:
        where += _ANONYMOUS
    elif criteria.no_account is AuditNoAccount.SYSTEM:
        where += _SYSTEM
    if criteria.actions:
        where += _ACTIONS
    if criteria.excluded:
        where += _EXCLUDED
    if criteria.start is not None:
        where += _FROM
    if criteria.end is not None:
        where += _UNTIL
    return where


def _parameters(criteria: AuditEntryCriteria, *, offset: int, limit: int) -> dict[str, Any]:
    """Every parameter the fragments name; unused ones are left out of the statement."""
    parameters: dict[str, Any] = {"offset": offset, "limit": limit, "uuid_text": _UUID_TEXT}
    if criteria.actor_id is not None:
        parameters["actor_id"] = criteria.actor_id
    elif criteria.no_account is not None:
        parameters["anonymous_action"] = ANONYMOUS_ACTION
    if criteria.actions:
        parameters["actions"] = list(criteria.actions)
    if criteria.excluded:
        parameters["excluded"] = list(criteria.excluded)
    if criteria.start is not None:
        parameters["start"] = criteria.start
    if criteria.end is not None:
        parameters["end"] = criteria.end
    return parameters


class AuditReader:
    """Read-only. Every method is one statement."""

    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def entries(
        self, criteria: AuditEntryCriteria, *, offset: int, limit: int
    ) -> tuple[list[AuditEntryRow], int]:
        statement = text(_ENTRIES.replace("__WHERE__", _where(criteria)))
        row = (
            await self._db.execute(statement, _parameters(criteria, offset=offset, limit=limit))
        ).one()
        return list(_ENTRIES_ADAPTER.validate_python(_document(row.items))), int(row.total)

    async def actors(self) -> AuditActorRows:
        row = (await self._db.execute(text(_ACTORS), {"anonymous_action": ANONYMOUS_ACTION})).one()
        return AuditActorRows(
            accounts=_ACTORS_ADAPTER.validate_python(_document(row.accounts)),
            anonymous=bool(row.anonymous),
            system=bool(row.system),
        )
