"""Reports: asking for one, making it, and handing it over (M7, architecture §10).

Three use cases, three classes, because they run in three different places:

* ``ReportService`` — inside a request. Asks for a report (checks the source
  is readable and the range valid, then records it ``PENDING``), lists the
  history, and serves the file.
* ``ReportGenerator`` — after the request, in the runner (ADR-067). Claims a
  report, reads its figures and messages in one snapshot, renders the PDF,
  stores it, and marks it ``READY`` — or ``FAILED`` with a reason.
* ``ReportMaintenance`` — at startup and after a deletion. Requeues
  generations a stopped process left behind, and removes the files of
  withdrawn reports (ADR-071).

**Who may see a report** (ADR-072). A report is its requester's. Anyone may ask
for one about a person or conversation they can read (``report:generate`` is
baseline, and the read scope is ``ConversationAccessPolicy``'s), and anyone
sees and downloads their own. ``report:read_all`` — the Admin's — sees everyone's.
Another user's report answers the same 404 as one that does not exist.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from app.core.constants import (
    REPORT_CONTEXT_MESSAGES,
    REPORT_MAX_ACTIVE_PER_USER,
    REPORT_MAX_ATTEMPTS,
    REPORT_PERSON_SUMMARY_LIMIT,
)
from app.core.context import SYSTEM_CONTEXT, RequestContext
from app.core.enums import Granularity, ReportScope, ReportStatus
from app.core.exceptions import ConflictError, NotFoundError, RateLimitedError, StorageError
from app.core.ids import uuid7
from app.core.logging import get_logger
from app.core.pagination import PageParams
from app.core.permissions import Permission, has_permission
from app.models.audit_log import AuditAction
from app.models.report import Report
from app.models.user import User
from app.reporting.document import (
    ConversationReport,
    PersonReport,
    Provenance,
    Reader,
    conversation_report,
    person_report,
)
from app.reporting.html import render_footer, render_header, render_report
from app.reporting.renderer import PdfRenderer, RenderedPdf, RenderError
from app.repositories.protocols import (
    AccountReaderProtocol,
    DeletedReportRow,
    ReportContentReaderProtocol,
    ReportListRow,
    ReportRepositoryProtocol,
)
from app.repositories.unit_of_work import Snapshot, UnitOfWork
from app.schemas.report import (
    FAILURE_MESSAGES,
    ConversationReportRequest,
    PersonReportRequest,
    ReportRead,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.analytics_range import RangeRequest, resolve_range, resolve_zone
from app.services.analytics_service import AnalyticsService
from app.services.audit_service import AuditService
from app.storage.contracts import StorageBackend, StorageObjectMissingError

logger = get_logger(__name__)

_FALLBACK_ZONE: Final = "UTC"
_SLUG: Final = re.compile(r"[^a-z0-9]+")
_SLUG_LENGTH: Final = 40

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _zone_of(user: User) -> str:
    settings = getattr(user, "settings", None)
    return settings.timezone if settings is not None else _FALLBACK_ZONE


def _slug(value: str) -> str:
    ascii_only = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return _SLUG.sub("-", ascii_only.lower()).strip("-")[:_SLUG_LENGTH].strip("-") or "untitled"


def filename_of(report: Report) -> str:
    """``salience-conversation-demo-b-late-night-call-2026-10-11.pdf``.

    ASCII only, so the download's name survives every browser and filesystem.
    The date is the day it was requested, in the report's own zone.
    """
    day = report.created_at.astimezone(ZoneInfo(report.timezone)).date().isoformat()
    if report.scope is ReportScope.SESSION:
        what = f"conversation-{_slug(report.person_code)}-{_slug(report.session_title or '')}"
    else:
        what = f"person-{_slug(report.person_code)}-{report.range_start}-to-{report.range_end}"
    return f"salience-{what}-{day}.pdf"


def to_read(row: ReportListRow) -> ReportRead:
    report = row.report
    return ReportRead(
        id=report.id,
        scope=report.scope,
        status=report.status,
        person_id=report.person_id,
        person_code=report.person_code,
        session_id=report.session_id,
        session_title=report.session_title,
        timezone=report.timezone,
        range_start=report.range_start,
        range_end=report.range_end,
        granularity=report.granularity,
        requested_by=report.requested_by,
        requested_by_name=row.requested_by_name,
        created_at=report.created_at,
        started_at=report.started_at,
        generated_at=report.generated_at,
        failed_at=report.failed_at,
        withdrawn_at=report.withdrawn_at,
        file_size_bytes=report.file_size_bytes,
        page_count=report.page_count,
        error_code=report.error_code,
        failure=FAILURE_MESSAGES.get(report.error_code) if report.error_code else None,
        downloadable=report.status is ReportStatus.READY,
        filename=filename_of(report),
    )


def _asks_for(report: Report) -> tuple[object, ...]:
    """Everything a report was asked for: what a replayed key must match exactly.

    The dates are the resolved ones, so a retry that sends the same body is the
    same request; the same person over another range, or in another zone, is a
    different report, and reusing a key for it is a 409 (ADR-072).
    """
    return (
        report.scope,
        report.person_id,
        report.session_id,
        report.range_start,
        report.range_end,
        report.granularity,
        report.timezone,
    )


def _visible_to(report: Report, actor: User) -> bool:
    return report.requested_by == actor.id or has_permission(actor.role, Permission.REPORT_READ_ALL)


@dataclass(frozen=True, slots=True)
class Download:
    data: bytes
    filename: str


# ============================================================ in a request ==
class ReportService:
    def __init__(
        self,
        *,
        reports: ReportRepositoryProtocol,
        storage: StorageBackend,
        audit: AuditService,
        uow: UnitOfWork,
        max_range_days: int,
        clock: Clock = _utc_now,
    ) -> None:
        self._reports = reports
        self._storage = storage
        self._audit = audit
        self._uow = uow
        self._max_range_days = max_range_days
        self._clock = clock

    async def request(
        self,
        data: ConversationReportRequest | PersonReportRequest,
        actor: User,
        context: RequestContext,
        *,
        idempotency_key: str | None,
    ) -> tuple[ReportListRow, bool]:
        """Record a report as PENDING, or return the one this key already made.

        Returns the report and whether it was created now (201) rather than
        replayed (200). Raises 404 for a source the caller cannot read, 422 for
        a range the analytics would refuse, 409 for a key spent on a different
        request, and 429 while the caller already has
        ``REPORT_MAX_ACTIVE_PER_USER`` reports waiting or being made.
        """
        fallback = _zone_of(actor)
        if isinstance(data, PersonReportRequest):
            window = resolve_range(
                RangeRequest(
                    start_date=data.start_date,
                    end_date=data.end_date,
                    timezone=data.timezone,
                    granularity=data.granularity,
                ),
                fallback_zone=fallback,
                now=self._clock(),
                max_days=self._max_range_days,
            )
            zone, scope, subject = window.timezone, ReportScope.PERSON, data.person_id
        else:
            window = None
            zone = resolve_zone(data.timezone, fallback)
            scope, subject = ReportScope.SESSION, data.session_id

        source = await self._reports.locate_source(
            scope=scope,
            subject_id=subject,
            owner_id=ConversationAccessPolicy.read_scope(actor),
            requester_id=actor.id,
        )
        if source is None:
            raise NotFoundError.for_entity(
                "Session" if scope is ReportScope.SESSION else "Person", subject
            )

        candidate = Report(
            id=uuid7(),
            requested_by=actor.id,
            scope=scope,
            person_id=source.person_id,
            session_id=source.session_id,
            person_code=source.person_code,
            session_title=source.session_title,
            timezone=zone,
            range_start=window.start_date if window else None,
            range_end=window.end_date if window else None,
            granularity=window.granularity if window else None,
            idempotency_key=idempotency_key,
        )
        created = await self._reports.add_if_room(candidate, limit=REPORT_MAX_ACTIVE_PER_USER)
        if created is None:
            existing = (
                await self._reports.get_by_idempotency_key(actor.id, idempotency_key)
                if idempotency_key
                else None
            )
            if existing is None:
                raise RateLimitedError(
                    f"You already have {REPORT_MAX_ACTIVE_PER_USER} reports being made. "
                    "Wait for one to finish, then ask again.",
                    code="REPORT_QUEUE_FULL",
                )
            if _asks_for(existing) != _asks_for(candidate):
                raise ConflictError(
                    "This Idempotency-Key was already used for a different report.",
                    code="IDEMPOTENCY_KEY_REUSED",
                )
            # Nothing was written; ending the transaction releases the requester's
            # lock. A commit, not a rollback: a rollback expires ``existing``.
            await self._uow.commit()
            return ReportListRow(report=existing, requested_by_name=actor.full_name), False

        await self._audit.record(
            action=AuditAction.REPORT_REQUESTED,
            context=context,
            actor_id=actor.id,
            entity_type="report",
            entity_id=created.id,
            changes={
                "scope": created.scope.value,
                "person_id": str(created.person_id),
                "session_id": str(created.session_id) if created.session_id else None,
                "days": window.days if window else None,
            },
        )
        await self._uow.commit()
        return ReportListRow(report=created, requested_by_name=actor.full_name), True

    async def get(self, report_id: uuid.UUID, actor: User) -> ReportListRow:
        row = await self._reports.get_listed(report_id)
        if row is None or not _visible_to(row.report, actor):
            raise NotFoundError.for_entity("Report", report_id)
        return row

    async def list(
        self, actor: User, params: PageParams, *, everyone: bool
    ) -> tuple[list[ReportListRow], int]:
        """The caller's history, newest first; everyone's for ``report:read_all`` who asks."""
        sees_all = everyone and has_permission(actor.role, Permission.REPORT_READ_ALL)
        return await self._reports.page(requested_by=None if sees_all else actor.id, params=params)

    async def download(
        self, report_id: uuid.UUID, actor: User, context: RequestContext
    ) -> Download:
        report = (await self.get(report_id, actor)).report
        if report.status is ReportStatus.WITHDRAWN:
            raise ConflictError(
                "This report was withdrawn because the person or conversation it describes "
                "was deleted.",
                code="REPORT_WITHDRAWN",
            )
        if report.status is not ReportStatus.READY or report.storage_key is None:
            raise ConflictError("This report is not ready yet.", code="REPORT_NOT_READY")
        try:
            data = await self._storage.get(report.storage_key)
        except StorageObjectMissingError as exc:
            logger.error("report_file_missing", report_id=str(report.id))
            raise StorageError(
                "The report's file is missing. Ask for the report again.",
                code="REPORT_FILE_MISSING",
            ) from exc

        await self._audit.record(
            action=AuditAction.REPORT_DOWNLOADED,
            context=context,
            actor_id=actor.id,
            entity_type="report",
            entity_id=report.id,
            changes={"bytes": len(data), "own": report.requested_by == actor.id},
        )
        await self._uow.commit()
        return Download(data=data, filename=filename_of(report))

    async def delete(self, report_id: uuid.UUID, actor: User, context: RequestContext) -> None:
        """Erase one report, row and file, whatever its status (ADR-075).

        The caller's own, or anyone's for ``report:delete_all`` (the Admin);
        another user's report is the same 404 as one that does not exist. A
        report still being made is erased too: its generator finds nothing to
        complete and discards the file it made.
        """
        reach = None if has_permission(actor.role, Permission.REPORT_DELETE_ALL) else actor.id
        deleted = await self._reports.delete(report_id, requested_by=reach)
        if deleted is None:
            raise NotFoundError.for_entity("Report", report_id)
        files = await self._erase([deleted])
        await self._audit.record(
            action=AuditAction.REPORT_DELETED,
            context=context,
            actor_id=actor.id,
            entity_type="report",
            entity_id=deleted.id,
            changes={
                "status": deleted.status.value,
                "own": deleted.requested_by == actor.id,
                "file": files == 1,
            },
        )
        await self._uow.commit()

    async def clear(self, actor: User, context: RequestContext) -> int:
        """Erase every report the caller asked for, and return how many (ADR-075).

        The caller's own only, the Admin's included: clearing is "a clean page
        of my reports", never a sweep through other people's history.
        """
        deleted = await self._reports.delete_all_of(actor.id)
        files = await self._erase(deleted)
        await self._audit.record(
            action=AuditAction.REPORT_CLEARED,
            context=context,
            actor_id=actor.id,
            entity_type="user",
            entity_id=actor.id,
            changes={"reports": len(deleted), "files": files},
        )
        await self._uow.commit()
        return len(deleted)

    async def _erase(self, deleted: Sequence[DeletedReportRow]) -> int:
        """Remove the files of rows deleted in the open transaction; return how many.

        Before the commit, so a file that cannot be removed undoes the deletion
        rather than leave a PDF no row points at. Removing a file already gone
        succeeds (a withdrawn report's may have been swept). If a later file
        fails after earlier ones went, those rows survive the rollback without
        their files, and a download says the file is missing — the honest
        answer, and the rarest of the outcomes.
        """
        removed = 0
        for row in deleted:
            if row.storage_key is None:
                continue
            try:
                await self._storage.delete(row.storage_key)
            except Exception as exc:
                logger.error("report_file_erase_failed", report_id=str(row.id))
                await self._uow.rollback()
                raise StorageError(
                    "A report's file could not be erased, so nothing was deleted. Try again.",
                    code="REPORT_FILE_NOT_ERASED",
                ) from exc
            removed += 1
        return removed


# ====================================================== after the request ==
@dataclass(frozen=True, slots=True)
class _Claimed:
    """The claimed report, as plain values.

    Copied out of the ORM row at once: the snapshot that follows begins with a
    rollback, and a rollback expires every loaded instance, so reading the row
    afterwards would need IO an async session cannot do lazily.
    """

    id: uuid.UUID
    scope: ReportScope
    requested_by: uuid.UUID
    person_id: uuid.UUID
    session_id: uuid.UUID | None
    timezone: str
    range_start: date | None
    range_end: date | None
    granularity: Granularity | None

    @classmethod
    def of(cls, report: Report) -> _Claimed:
        return cls(
            id=report.id,
            scope=report.scope,
            requested_by=report.requested_by,
            person_id=report.person_id,
            session_id=report.session_id,
            timezone=report.timezone,
            range_start=report.range_start,
            range_end=report.range_end,
            granularity=report.granularity,
        )


def _failure_code(report_id: uuid.UUID, exc: Exception) -> str:
    """What a failed generation records, from what stopped it."""
    if isinstance(exc, TimeoutError):
        return "REPORT_TIMEOUT"
    if isinstance(exc, NotFoundError):
        return "REPORT_SOURCE_UNAVAILABLE"
    if isinstance(exc, RenderError):
        logger.error("report_render_failed", report_id=str(report_id), error=str(exc))
    else:
        logger.exception("report_generation_failed", report_id=str(report_id))
    return "REPORT_RENDER_FAILED"


class ReportGenerator:
    """Makes one report, from claim to READY or FAILED (ADR-067, ADR-068)."""

    def __init__(
        self,
        *,
        reports: ReportRepositoryProtocol,
        accounts: AccountReaderProtocol,
        analytics: AnalyticsService,
        content: ReportContentReaderProtocol,
        snapshot: Snapshot,
        renderer: PdfRenderer,
        storage: StorageBackend,
        audit: AuditService,
        uow: UnitOfWork,
        timeout_seconds: float,
        clock: Clock = _utc_now,
    ) -> None:
        self._reports = reports
        self._accounts = accounts
        self._analytics = analytics
        self._content = content
        self._snapshot = snapshot
        self._renderer = renderer
        self._storage = storage
        self._audit = audit
        self._uow = uow
        self._timeout = timeout_seconds
        self._clock = clock

    async def generate(self, report_id: uuid.UUID) -> ReportStatus | None:
        """Make ``report_id``. ``None`` when it was not this process's to make."""
        claimed = await self._reports.claim(report_id)
        await self._uow.commit()
        if claimed is None:
            return None
        report = _Claimed.of(claimed)

        try:
            async with asyncio.timeout(self._timeout):
                key, rendered = await self._make(report)
        except asyncio.CancelledError:
            # Stopped by a shutdown: hand it back rather than leave it to go stale.
            await asyncio.shield(self._requeue(report.id))
            raise
        except Exception as exc:
            return await self._fail(report, _failure_code(report.id, exc))

        completed = await self._reports.complete(
            report.id,
            storage_key=key,
            file_size_bytes=len(rendered.data),
            page_count=rendered.page_count,
        )
        if completed is None:
            # Withdrawn (ADR-071) or deleted (ADR-075) while it was being made:
            # the file must not outlive it.
            await self._uow.rollback()
            await self._storage.delete(key)
            logger.info("report_withdrawn_while_generating", report_id=str(report.id))
            return ReportStatus.WITHDRAWN

        await self._audit.record(
            action=AuditAction.REPORT_GENERATED,
            context=SYSTEM_CONTEXT,
            actor_id=report.requested_by,
            entity_type="report",
            entity_id=report.id,
            changes={
                "scope": report.scope.value,
                "pages": rendered.page_count,
                "bytes": len(rendered.data),
                "attempt": completed.attempts,
            },
        )
        await self._uow.commit()
        return ReportStatus.READY

    async def _make(self, report: _Claimed) -> tuple[str, RenderedPdf]:
        document = await self._document(report)
        rendered = await self._renderer.render(
            render_report(document),
            header=render_header(document),
            footer=render_footer(document),
            title=f"{document.cover.kind_label}: {document.cover.title}",
        )
        made = self._clock()
        key = f"reports/{made:%Y}/{made:%m}/{report.id.hex}.pdf"
        await self._storage.put(key, rendered.data, content_type="application/pdf")
        return key, rendered

    async def _document(self, report: _Claimed) -> ConversationReport | PersonReport:
        """Who it is for, every figure and every message, read in one snapshot (ADR-068).

        The document is finished before the snapshot ends: ending it rolls back,
        which expires every ORM instance read inside it.
        """
        generated = self._clock()
        async with self._snapshot.snapshot():
            actor = await self._accounts.get_with_settings(report.requested_by)
            if actor is None or not actor.is_active:
                raise NotFoundError.for_entity("User", report.requested_by)
            if report.scope is ReportScope.SESSION:
                return await self._conversation(report, actor, generated)
            return await self._person(report, actor, generated)

    async def _conversation(
        self, report: _Claimed, actor: User, generated: datetime
    ) -> ConversationReport:
        assert report.session_id is not None
        figures = await self._analytics.session(report.session_id, actor)
        log = await self._content.conversation(
            report.session_id, owner_id=ConversationAccessPolicy.read_scope(actor)
        )
        return conversation_report(
            figures,
            log.messages,
            reader=Reader(
                name=actor.full_name,
                zone=report.timezone,
                threshold=figures.kpis.high_risk_threshold,
            ),
            provenance=Provenance(report.id, generated, log.models),
        )

    async def _person(self, report: _Claimed, actor: User, generated: datetime) -> PersonReport:
        assert report.range_start is not None and report.range_end is not None
        person = await self._analytics.person(
            report.person_id,
            RangeRequest(
                start_date=report.range_start,
                end_date=report.range_end,
                timezone=report.timezone,
                granularity=report.granularity,
            ),
            actor,
        )
        newest_first = sorted(person.sessions, key=lambda row: row.started_at, reverse=True)
        summaries = {
            row.session_id: (await self._analytics.session(row.session_id, actor)).summary
            for row in newest_first[:REPORT_PERSON_SUMMARY_LIMIT]
        }
        zone = ZoneInfo(report.timezone)
        content = await self._content.person(
            report.person_id,
            owner_id=ConversationAccessPolicy.read_scope(actor),
            message_ids=[item.message_id for item in person.flagged],
            start=datetime.combine(report.range_start, time.min, tzinfo=zone),
            end=datetime.combine(report.range_end + timedelta(days=1), time.min, tzinfo=zone),
            context=REPORT_CONTEXT_MESSAGES,
        )
        return person_report(
            person,
            [(item.before, item.message, item.after) for item in content.flagged],
            summaries,
            reader=Reader(
                name=actor.full_name,
                zone=report.timezone,
                threshold=person.kpis.high_risk_threshold,
            ),
            provenance=Provenance(report.id, generated, content.models),
        )

    async def _fail(self, report: _Claimed, code: str) -> ReportStatus | None:
        await self._uow.rollback()
        failed = await self._reports.fail(report.id, error_code=code)
        if failed is None:
            # Withdrawn meanwhile; there is nothing to record against it.
            await self._uow.rollback()
            return ReportStatus.WITHDRAWN
        await self._audit.record(
            action=AuditAction.REPORT_FAILED,
            context=SYSTEM_CONTEXT,
            actor_id=report.requested_by,
            entity_type="report",
            entity_id=report.id,
            changes={"error_code": code, "attempt": failed.attempts},
        )
        await self._uow.commit()
        return ReportStatus.FAILED

    async def _requeue(self, report_id: uuid.UUID) -> None:
        try:
            await self._uow.rollback()
            await self._reports.requeue(report_id)
            await self._uow.commit()
        except Exception:
            logger.exception("report_requeue_failed", report_id=str(report_id))


# =========================================================== housekeeping ==
class ReportMaintenance:
    """Recovery after a restart, and removing withdrawn reports' files (ADR-067, ADR-071)."""

    #: Withdrawn files removed per sweep; a deletion withdraws a handful at most.
    SWEEP_LIMIT: Final = 200

    def __init__(
        self,
        *,
        reports: ReportRepositoryProtocol,
        storage: StorageBackend,
        audit: AuditService,
        uow: UnitOfWork,
        timeout_seconds: float,
        clock: Clock = _utc_now,
    ) -> None:
        self._reports = reports
        self._storage = storage
        self._audit = audit
        self._uow = uow
        self._timeout = timeout_seconds
        self._clock = clock

    async def recover(self) -> list[uuid.UUID]:
        """Requeue or give up generations a stopped process left; return what to run.

        A generation can be GENERATING for at most its timeout. One older than
        that, with a margin, belongs to a process that is gone.
        """
        stale_before = self._clock() - timedelta(seconds=self._timeout + 30)
        pending, given_up = await self._reports.recover(
            stale_before=stale_before, max_attempts=REPORT_MAX_ATTEMPTS
        )
        await self._uow.commit()
        if pending or given_up:
            logger.info("reports_recovered", pending=len(pending), given_up=given_up)
        return pending

    async def remove_withdrawn_files(self) -> int:
        removed = 0
        for report_id, key in await self._reports.withdrawn_files(limit=self.SWEEP_LIMIT):
            try:
                await self._storage.delete(key)
            except Exception:
                logger.exception("report_file_remove_failed", report_id=str(report_id))
                continue
            await self._reports.forget_file(report_id)
            await self._audit.record(
                action=AuditAction.REPORT_FILE_REMOVED,
                context=SYSTEM_CONTEXT,
                entity_type="report",
                entity_id=report_id,
                changes={"reason": "withdrawn"},
            )
            removed += 1
        await self._uow.commit()
        return removed
