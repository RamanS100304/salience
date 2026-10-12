"""The ``reports`` table (M7, ADR-067).

**Every lifecycle move is one conditional statement.** A claim is
``UPDATE … WHERE status = 'PENDING' RETURNING``, a completion
``… WHERE status = 'GENERATING'``. Two processes that both try to claim a report
cannot both succeed, and a generator whose report was withdrawn mid-render finds
nothing to complete and knows to discard its file. No row is ever read, decided
about in Python, and then written: that gap is where a race lives.

**The per-user queue limit is exact.** ``locate_source`` takes a transaction-level
advisory lock on the requester in the same statement that finds the source, so
two requests from one user serialise from there to their commit, and
``add_if_room`` counts the in-flight reports with a fresh snapshot. Without the
lock, two requests racing would each count two and both insert a third.

The trigger in migration ``0008`` refuses any move this module does not make,
so a bug here is a database error, not a corrupted history.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, case, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ReportScope, ReportStatus
from app.core.pagination import PageParams
from app.models.conversation_session import ConversationSession
from app.models.person import Person
from app.models.report import Report
from app.models.user import User
from app.repositories.protocols import DeletedReportRow, ReportListRow, ReportSourceRow

_ACTIVE = (ReportStatus.PENDING, ReportStatus.GENERATING)

#: The columns a request supplies; everything else has a database default.
_REQUEST_COLUMNS = (
    "id",
    "requested_by",
    "scope",
    "person_id",
    "session_id",
    "person_code",
    "session_title",
    "timezone",
    "range_start",
    "range_end",
    "granularity",
    "idempotency_key",
)

#: Namespaces the advisory lock, so it cannot collide with any other.
_LOCK_NAMESPACE = "salience.report:"


class ReportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------- requests --
    async def locate_source(
        self,
        *,
        scope: ReportScope,
        subject_id: uuid.UUID,
        owner_id: uuid.UUID | None,
        requester_id: uuid.UUID,
    ) -> ReportSourceRow | None:
        """The live person (and conversation) a request names, under the caller's scope.

        Absent and unreadable are the same ``None``, so the service answers both
        with the same 404 (``ConversationAccessPolicy.assert_readable``'s rule).
        The requester's lock is taken here, only when the source is found.
        """
        # Serialises this user's report requests until their transaction ends.
        lock = func.pg_advisory_xact_lock(
            func.hashtextextended(literal(f"{_LOCK_NAMESPACE}{requester_id}"), 0)
        )
        query: Select[tuple[uuid.UUID, str, uuid.UUID, str]]
        if scope is ReportScope.SESSION:
            query = (
                select(Person.id, Person.code, ConversationSession.id, ConversationSession.title)
                .select_from(ConversationSession)
                .join(Person, Person.id == ConversationSession.person_id)
                .where(
                    ConversationSession.id == subject_id,
                    ConversationSession.deleted_at.is_(None),
                    Person.deleted_at.is_(None),
                )
            )
        else:
            query = select(
                Person.id,
                Person.code,
                literal(None, type_=ConversationSession.id.type),
                literal(None, type_=ConversationSession.title.type),
            ).where(Person.id == subject_id, Person.deleted_at.is_(None))
        if owner_id is not None:
            query = query.where(Person.owner_id == owner_id)
        locked = query.add_columns(lock).limit(1)

        row = (await self.session.execute(locked)).first()
        if row is None:
            return None
        return ReportSourceRow(
            person_id=row[0], person_code=row[1], session_id=row[2], session_title=row[3]
        )

    async def add_if_room(self, report: Report, *, limit: int) -> Report | None:
        """Insert ``report`` if its requester has fewer than ``limit`` in flight.

        ``None`` means it was not inserted: either the queue is full, or the
        idempotency key was already spent. The caller tells the two apart with
        ``get_by_idempotency_key``.
        """
        in_flight = (
            select(func.count())
            .select_from(Report)
            .where(Report.requested_by == report.requested_by, Report.status.in_(_ACTIVE))
            .scalar_subquery()
        )
        columns = [Report.__table__.c[name] for name in _REQUEST_COLUMNS]
        values = select(
            *[
                literal(getattr(report, name), type_=column.type)
                for name, column in zip(_REQUEST_COLUMNS, columns, strict=True)
            ]
        ).where(in_flight < limit)
        statement = (
            pg_insert(Report)
            .from_select(columns, values)
            .on_conflict_do_nothing(
                index_elements=["requested_by", "idempotency_key"],
                index_where=Report.idempotency_key.is_not(None),
            )
            .returning(Report)
            .execution_options(populate_existing=True)
        )
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def get_by_idempotency_key(self, requester_id: uuid.UUID, key: str) -> Report | None:
        query = select(Report).where(
            Report.requested_by == requester_id, Report.idempotency_key == key
        )
        return (await self.session.execute(query)).scalar_one_or_none()

    # ---------------------------------------------------------------- reads --
    async def get(self, report_id: uuid.UUID) -> Report | None:
        query = (
            select(Report).where(Report.id == report_id).execution_options(populate_existing=True)
        )
        return (await self.session.execute(query)).scalar_one_or_none()

    async def get_listed(self, report_id: uuid.UUID) -> ReportListRow | None:
        query = _listed().where(Report.id == report_id)
        row = (await self.session.execute(query)).first()
        return None if row is None else ReportListRow(report=row[0], requested_by_name=row[1])

    async def page(
        self, *, requested_by: uuid.UUID | None, params: PageParams
    ) -> tuple[list[ReportListRow], int]:
        """One page of history, newest first, with its total in the same statement.

        ``count(*) OVER ()`` carries the total on every row (``windowed.py``'s
        technique); only an empty page past the end pays for a second count.
        """
        query = _listed()
        if requested_by is not None:
            query = query.where(Report.requested_by == requested_by)
        windowed = (
            query.add_columns(func.count().over().label("total"))
            .order_by(Report.created_at.desc(), Report.id.desc())
            .offset(params.offset)
            .limit(params.limit)
        )
        rows = (await self.session.execute(windowed)).all()
        if rows:
            listed = [ReportListRow(report=row[0], requested_by_name=row[1]) for row in rows]
            return listed, int(rows[0][2])
        if params.offset == 0:
            return [], 0
        count = select(func.count()).select_from(Report)
        if requested_by is not None:
            count = count.where(Report.requested_by == requested_by)
        return [], int((await self.session.execute(count)).scalar_one())

    # ------------------------------------------------------------ lifecycle --
    async def claim(self, report_id: uuid.UUID) -> Report | None:
        """PENDING → GENERATING, or ``None`` if someone else got there first."""
        return await self._move(
            report_id,
            Report.status == ReportStatus.PENDING,
            status=ReportStatus.GENERATING,
            started_at=func.now(),
            attempts=Report.attempts + 1,
        )

    async def complete(
        self, report_id: uuid.UUID, *, storage_key: str, file_size_bytes: int, page_count: int
    ) -> Report | None:
        """GENERATING → READY, or ``None`` if it was withdrawn while it was being made."""
        return await self._move(
            report_id,
            Report.status == ReportStatus.GENERATING,
            status=ReportStatus.READY,
            storage_key=storage_key,
            file_size_bytes=file_size_bytes,
            page_count=page_count,
            generated_at=func.now(),
        )

    async def fail(self, report_id: uuid.UUID, *, error_code: str) -> Report | None:
        return await self._move(
            report_id,
            Report.status.in_(_ACTIVE),
            status=ReportStatus.FAILED,
            error_code=error_code,
            failed_at=func.now(),
        )

    async def requeue(self, report_id: uuid.UUID) -> Report | None:
        """GENERATING → PENDING: a generation stopped by a shutdown, to be retried."""
        return await self._move(
            report_id, Report.status == ReportStatus.GENERATING, status=ReportStatus.PENDING
        )

    async def recover(
        self, *, stale_before: datetime, max_attempts: int
    ) -> tuple[list[uuid.UUID], int]:
        """After a restart: requeue or give up stale generations; list what is pending.

        A report that has been GENERATING since before ``stale_before`` belongs
        to a process that stopped without saying so — no live generation lasts
        longer than ``REPORT_TIMEOUT_SECONDS``. It goes back to PENDING, unless
        it has had ``max_attempts`` already, in which case it is FAILED with
        ``REPORT_INTERRUPTED`` rather than retried forever.

        Returns the ids now PENDING, oldest first, and how many were given up.
        """
        give_up = Report.attempts >= max_attempts
        stale = (
            update(Report)
            .where(Report.status == ReportStatus.GENERATING, Report.started_at < stale_before)
            .values(
                status=case(
                    (give_up, literal(ReportStatus.FAILED, Report.status.type)),
                    else_=literal(ReportStatus.PENDING, Report.status.type),
                ),
                error_code=case((give_up, "REPORT_INTERRUPTED"), else_=None),
                failed_at=case((give_up, func.now()), else_=None),
            )
            .returning(Report.status)
            .execution_options(synchronize_session=False)
        )
        moved = (await self.session.execute(stale)).scalars().all()
        pending = (
            select(Report.id)
            .where(Report.status == ReportStatus.PENDING)
            .order_by(Report.created_at, Report.id)
        )
        ids = list((await self.session.execute(pending)).scalars().all())
        return ids, sum(1 for status in moved if status == ReportStatus.FAILED)

    # ---------------------------------------------------------- withdrawals --
    async def withdrawn_files(self, *, limit: int) -> list[tuple[uuid.UUID, str]]:
        query = (
            select(Report.id, Report.storage_key)
            .where(Report.status == ReportStatus.WITHDRAWN, Report.storage_key.is_not(None))
            .order_by(Report.withdrawn_at)
            .limit(limit)
        )
        rows = (await self.session.execute(query)).all()
        return [(row[0], str(row[1])) for row in rows]

    async def forget_file(self, report_id: uuid.UUID) -> None:
        await self.session.execute(
            update(Report)
            .where(Report.id == report_id, Report.status == ReportStatus.WITHDRAWN)
            .values(storage_key=None)
            .execution_options(synchronize_session=False)
        )

    # ------------------------------------------------------------- deletion --
    async def delete(
        self, report_id: uuid.UUID, *, requested_by: uuid.UUID | None
    ) -> DeletedReportRow | None:
        """Erase one report's row, in any status, and say what it was (ADR-075).

        ``requested_by`` scopes it to the caller's own; ``None`` is the Admin's
        reach. One statement, so a report another request is making at that
        moment is either erased here or completed there, never both: a
        generator whose row is gone finds nothing to complete and discards its
        file. The lifecycle trigger guards updates only; a delete is the one
        move it leaves to the service.
        """
        statement = delete(Report).where(Report.id == report_id)
        if requested_by is not None:
            statement = statement.where(Report.requested_by == requested_by)
        row = (await self.session.execute(statement.returning(*_DELETED))).one_or_none()
        return None if row is None else _deleted(row)

    async def delete_all_of(self, requested_by: uuid.UUID) -> list[DeletedReportRow]:
        """Erase every report ``requested_by`` asked for, in one statement."""
        statement = delete(Report).where(Report.requested_by == requested_by).returning(*_DELETED)
        return [_deleted(row) for row in (await self.session.execute(statement)).all()]

    # ------------------------------------------------------------ internals --
    async def _move(
        self, report_id: uuid.UUID, condition: ColumnElement[bool], **values: object
    ) -> Report | None:
        statement = (
            update(Report)
            .where(and_(Report.id == report_id, condition))
            .values(**values)
            .returning(Report)
            .execution_options(populate_existing=True, synchronize_session=False)
        )
        return (await self.session.execute(statement)).scalar_one_or_none()


#: What a deletion returns: enough to remove the file and write the audit entry.
_DELETED = (Report.id, Report.requested_by, Report.status, Report.storage_key)


def _deleted(row: Any) -> DeletedReportRow:
    return DeletedReportRow(
        id=row[0], requested_by=row[1], status=ReportStatus(row[2]), storage_key=row[3]
    )


def _listed() -> Select[tuple[Report, str]]:
    return select(Report, User.full_name).join(User, User.id == Report.requested_by)
