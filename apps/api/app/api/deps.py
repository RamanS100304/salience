"""The composition root.

Every dependency the interface layer injects is assembled here, and only here.
Routers ask for an abstraction; this module decides which implementation
satisfies it. That indirection is what makes the Semester-2 model swap a
configuration change (ADR-005).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.pipeline import AnalysisPipeline
from app.ai.registry import UnknownProviderError, build_pipeline
from app.core.config import Settings, get_settings
from app.core.constants import (
    DEFAULT_CURSOR_LIMIT,
    DEFAULT_PAGE_SIZE,
    MAX_CURSOR_LIMIT,
    MAX_PAGE_SIZE,
)
from app.core.context import RequestContext
from app.core.database import get_session, get_sessionmaker
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ServiceUnavailableError,
)
from app.core.logging import get_logger
from app.core.pagination import CursorParams, PageParams
from app.core.permissions import Permission, Role, has_permission
from app.core.security import AccessTokenClaims, decode_access_token
from app.mail.contracts import Mailer
from app.mail.registry import get_mailer
from app.models.user import User
from app.reporting.renderer import ChromiumRenderer, PdfRenderer
from app.reporting.runner import ReportRunner
from app.repositories.analytics_repository import AnalyticsRepository
from app.repositories.annotation_repository import AnnotationRepository
from app.repositories.audit_reader import AuditReader
from app.repositories.audit_repository import AuditRepository
from app.repositories.auth_token_repository import (
    PasswordResetTokenRepository,
    RefreshTokenRepository,
)
from app.repositories.message_repository import MessageRepository
from app.repositories.model_version_repository import ModelVersionRepository
from app.repositories.note_repository import ReviewerNoteRepository
from app.repositories.person_repository import PersonRepository
from app.repositories.prediction_repository import PredictionRepository
from app.repositories.report_content_repository import ReportContentRepository
from app.repositories.report_repository import ReportRepository
from app.repositories.search_repository import SearchRepository
from app.repositories.session_repository import ConversationSessionRepository
from app.repositories.tag_repository import TagRepository
from app.repositories.unit_of_work import SqlAlchemySnapshot, SqlAlchemyUnitOfWork, UnitOfWork
from app.repositories.user_repository import UserRepository
from app.services.analysis_service import AnalysisService
from app.services.analytics_service import AnalyticsService
from app.services.audit_log_service import AuditLogService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.message_service import MessageService
from app.services.note_service import NoteService
from app.services.person_service import PersonService
from app.services.report_service import ReportGenerator, ReportMaintenance, ReportService
from app.services.search_service import SearchService
from app.services.session_service import SessionService
from app.services.tag_service import TagService
from app.services.user_service import UserService
from app.storage.contracts import StorageBackend
from app.storage.registry import UnknownStorageBackendError, build_storage

logger = get_logger(__name__)

# --------------------------------------------------------------------- core --
DbSession = Annotated[AsyncSession, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]


# --------------------------------------------------------------- pagination --
def page_params(
    page: Annotated[int, Query(ge=1, description="1-based page number")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description="Items per page")
    ] = DEFAULT_PAGE_SIZE,
) -> PageParams:
    """Offset pagination for table views."""
    return PageParams(page=page, page_size=page_size)


def cursor_params(
    cursor: Annotated[
        str | None, Query(description="Opaque cursor from a previous response's meta.next_cursor")
    ] = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_CURSOR_LIMIT, description="Items per slice")
    ] = DEFAULT_CURSOR_LIMIT,
) -> CursorParams:
    """Cursor pagination for the append-only message timeline."""
    return CursorParams(cursor=cursor, limit=limit)


Pagination = Annotated[PageParams, Depends(page_params)]
CursorPagination = Annotated[CursorParams, Depends(cursor_params)]


# ------------------------------------------------------------------ context --
def get_request_context(request: Request) -> RequestContext:
    """Extract the caller's origin for the audit trail.

    ``X-Forwarded-For`` is trusted because in every deployed environment this
    application sits behind exactly one proxy that sets it (Render in front of
    the API, Vercel in front of the BFF). Only the first hop is read — the rest
    of the header is client-controlled and worthless.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    ip = (
        forwarded.split(",")[0].strip()
        if forwarded
        else (request.client.host if request.client else None)
    )
    return RequestContext(ip_address=ip or None, user_agent=request.headers.get("User-Agent"))


RequestCtx = Annotated[RequestContext, Depends(get_request_context)]


# --------------------------------------------------------------- repositories
def get_user_repository(session: DbSession) -> UserRepository:
    return UserRepository(session)


def get_refresh_token_repository(session: DbSession) -> RefreshTokenRepository:
    return RefreshTokenRepository(session)


def get_reset_token_repository(session: DbSession) -> PasswordResetTokenRepository:
    return PasswordResetTokenRepository(session)


def get_unit_of_work(session: DbSession) -> UnitOfWork:
    return SqlAlchemyUnitOfWork(session)


def get_person_repository(session: DbSession) -> PersonRepository:
    return PersonRepository(session)


def get_session_repository(session: DbSession) -> ConversationSessionRepository:
    return ConversationSessionRepository(session)


def get_message_repository(session: DbSession) -> MessageRepository:
    return MessageRepository(session)


def get_prediction_repository(session: DbSession) -> PredictionRepository:
    return PredictionRepository(session)


def get_model_version_repository(session: DbSession) -> ModelVersionRepository:
    return ModelVersionRepository(session)


def get_note_repository(session: DbSession) -> ReviewerNoteRepository:
    return ReviewerNoteRepository(session)


def get_tag_repository(session: DbSession) -> TagRepository:
    return TagRepository(session)


def get_annotation_repository(session: DbSession) -> AnnotationRepository:
    return AnnotationRepository(session)


def get_analytics_repository(session: DbSession) -> AnalyticsRepository:
    return AnalyticsRepository(session)


def get_search_repository(session: DbSession) -> SearchRepository:
    return SearchRepository(session)


def get_audit_service(session: DbSession) -> AuditService:
    return AuditService(AuditRepository(session))


def get_audit_reader(session: DbSession) -> AuditReader:
    return AuditReader(session)


# ----------------------------------------------------------------------- ai --
def get_analysis_pipeline(request: Request) -> AnalysisPipeline:
    """The pipeline ``AI_PROVIDER`` selects, built once per application.

    Kept on ``app.state`` rather than in a module-level cache, so each
    application instance — and so each test that builds one with its own
    settings — gets the provider its own settings name. The lifespan builds it
    at startup, which is where a misconfigured ``AI_PROVIDER`` or a model that
    cannot load should fail; this lazy path covers an application driven
    without its lifespan, as the HTTP tests do.

    This is the whole of the composition root's knowledge of AI: one call to
    the registry. Which provider that returns is not this module's business.
    """
    state = request.app.state
    pipeline: AnalysisPipeline | None = getattr(state, "analysis_pipeline", None)
    if pipeline is None:
        try:
            pipeline = build_pipeline(state.settings)
        except UnknownProviderError as exc:
            raise ServiceUnavailableError(str(exc), code="AI_PROVIDER_UNAVAILABLE") from exc
        state.analysis_pipeline = pipeline
    return pipeline


AnalysisPipelineDep = Annotated[AnalysisPipeline, Depends(get_analysis_pipeline)]


# ------------------------------------------------------------------ reports --
# Storage, the renderer and the runner are process-wide, built once and kept on
# ``app.state`` (like the AI pipeline), so each application instance — and each
# test that builds one — has its own. The lifespan builds them at startup; the
# lazy paths below cover an application driven without its lifespan.
def storage_for(app: FastAPI) -> StorageBackend:
    state = app.state
    storage: StorageBackend | None = getattr(state, "storage", None)
    if storage is None:
        try:
            storage = build_storage(state.settings)
        except UnknownStorageBackendError as exc:
            raise ServiceUnavailableError(str(exc), code="STORAGE_UNAVAILABLE") from exc
        state.storage = storage
    return storage


def renderer_for(app: FastAPI) -> PdfRenderer:
    state = app.state
    renderer: PdfRenderer | None = getattr(state, "pdf_renderer", None)
    if renderer is None:
        renderer = ChromiumRenderer()
        state.pdf_renderer = renderer
    return renderer


def maintenance_for(app: FastAPI, session: AsyncSession) -> ReportMaintenance:
    settings: Settings = app.state.settings
    return ReportMaintenance(
        reports=ReportRepository(session),
        storage=storage_for(app),
        audit=AuditService(AuditRepository(session)),
        uow=SqlAlchemyUnitOfWork(session),
        timeout_seconds=settings.REPORT_TIMEOUT_SECONDS,
    )


def runner_for(app: FastAPI) -> ReportRunner:
    """The process's report runner, whose job composes a generator per report.

    A generation outlives the request that asked for it, so it cannot use the
    request's session: each opens its own, and closes it when done.
    """
    state = app.state
    runner: ReportRunner | None = getattr(state, "report_runner", None)
    if runner is not None:
        return runner
    settings: Settings = state.settings

    async def generate(report_id: uuid.UUID) -> None:
        async with get_sessionmaker()() as session:
            generator = ReportGenerator(
                reports=ReportRepository(session),
                accounts=UserRepository(session),
                analytics=AnalyticsService(
                    AnalyticsRepository(session), max_range_days=settings.ANALYTICS_MAX_RANGE_DAYS
                ),
                content=ReportContentRepository(session),
                snapshot=SqlAlchemySnapshot(session),
                renderer=renderer_for(app),
                storage=storage_for(app),
                audit=AuditService(AuditRepository(session)),
                uow=SqlAlchemyUnitOfWork(session),
                timeout_seconds=settings.REPORT_TIMEOUT_SECONDS,
            )
            await generator.generate(report_id)

    runner = ReportRunner(generate, concurrency=settings.REPORT_MAX_CONCURRENT)
    state.report_runner = runner
    return runner


async def remove_withdrawn_report_files(app: FastAPI) -> None:
    """After a deletion has withdrawn reports: remove their files (ADR-071).

    Run as a background task, after the response, in a session of its own.
    Never raises: a file left behind is removed by the next sweep, and is
    never served in between, because a withdrawn report is never downloadable.
    """
    try:
        async with get_sessionmaker()() as session:
            await maintenance_for(app, session).remove_withdrawn_files()
    except Exception:
        logger.exception("report_file_sweep_failed")


def get_storage(request: Request) -> StorageBackend:
    return storage_for(request.app)


def get_report_runner(request: Request) -> ReportRunner:
    return runner_for(request.app)


def get_report_repository(session: DbSession) -> ReportRepository:
    return ReportRepository(session)


ReportRunnerDep = Annotated[ReportRunner, Depends(get_report_runner)]


# ------------------------------------------------------------------ services
def get_auth_service(  # noqa: PLR0917 - FastAPI resolves these by name, never positionally
    users: Annotated[UserRepository, Depends(get_user_repository)],
    refresh_tokens: Annotated[RefreshTokenRepository, Depends(get_refresh_token_repository)],
    reset_tokens: Annotated[PasswordResetTokenRepository, Depends(get_reset_token_repository)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    mailer: MailerDep,
    settings: AppSettings,
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AuthService:
    return AuthService(
        users=users,
        refresh_tokens=refresh_tokens,
        reset_tokens=reset_tokens,
        audit=audit,
        mailer=mailer,
        settings=settings,
        uow=uow,
    )


def get_user_service(
    users: Annotated[UserRepository, Depends(get_user_repository)],
) -> UserService:
    return UserService(users)


def get_person_service(
    persons: Annotated[PersonRepository, Depends(get_person_repository)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> PersonService:
    return PersonService(persons=persons, audit=audit, uow=uow)


def get_session_service(
    sessions: Annotated[ConversationSessionRepository, Depends(get_session_repository)],
    persons: Annotated[PersonRepository, Depends(get_person_repository)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> SessionService:
    return SessionService(sessions=sessions, persons=persons, audit=audit, uow=uow)


def get_message_service(  # noqa: PLR0917 - FastAPI resolves these by name, never positionally
    messages: Annotated[MessageRepository, Depends(get_message_repository)],
    sessions: Annotated[ConversationSessionRepository, Depends(get_session_repository)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    predictions: Annotated[PredictionRepository, Depends(get_prediction_repository)],
    annotations: Annotated[AnnotationRepository, Depends(get_annotation_repository)],
) -> MessageService:
    return MessageService(
        messages=messages,
        sessions=sessions,
        session_service=session_service,
        audit=audit,
        uow=uow,
        predictions=predictions,
        annotations=annotations,
    )


def get_analysis_service(  # noqa: PLR0917 - FastAPI resolves these by name, never positionally
    messages: Annotated[MessageRepository, Depends(get_message_repository)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
    predictions: Annotated[PredictionRepository, Depends(get_prediction_repository)],
    model_versions: Annotated[ModelVersionRepository, Depends(get_model_version_repository)],
    pipeline: AnalysisPipelineDep,
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    settings: AppSettings,
) -> AnalysisService:
    return AnalysisService(
        messages=messages,
        session_service=session_service,
        predictions=predictions,
        model_versions=model_versions,
        pipeline=pipeline,
        audit=audit,
        uow=uow,
        batch_budget=timedelta(milliseconds=settings.ANALYSIS_BATCH_BUDGET_MS),
    )


def get_note_service(
    notes: Annotated[ReviewerNoteRepository, Depends(get_note_repository)],
    messages: Annotated[MessageRepository, Depends(get_message_repository)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> NoteService:
    return NoteService(
        notes=notes,
        messages=messages,
        session_service=session_service,
        audit=audit,
        uow=uow,
    )


def get_tag_service(  # noqa: PLR0917 - FastAPI resolves these by name, never positionally
    tags: Annotated[TagRepository, Depends(get_tag_repository)],
    messages: Annotated[MessageRepository, Depends(get_message_repository)],
    annotations: Annotated[AnnotationRepository, Depends(get_annotation_repository)],
    session_service: Annotated[SessionService, Depends(get_session_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> TagService:
    return TagService(
        tags=tags,
        messages=messages,
        annotations=annotations,
        session_service=session_service,
        audit=audit,
        uow=uow,
    )


def get_analytics_service(
    analytics: Annotated[AnalyticsRepository, Depends(get_analytics_repository)],
    settings: AppSettings,
) -> AnalyticsService:
    return AnalyticsService(analytics, max_range_days=settings.ANALYTICS_MAX_RANGE_DAYS)


def get_search_service(
    search: Annotated[SearchRepository, Depends(get_search_repository)],
) -> SearchService:
    return SearchService(search)


def get_audit_log_service(
    reader: Annotated[AuditReader, Depends(get_audit_reader)],
) -> AuditLogService:
    return AuditLogService(reader)


def get_report_service(
    reports: Annotated[ReportRepository, Depends(get_report_repository)],
    storage: Annotated[StorageBackend, Depends(get_storage)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    settings: AppSettings,
) -> ReportService:
    return ReportService(
        reports=reports,
        storage=storage,
        audit=audit,
        uow=uow,
        max_range_days=settings.ANALYTICS_MAX_RANGE_DAYS,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
AuditServiceDep = Annotated[AuditService, Depends(get_audit_service)]
PersonServiceDep = Annotated[PersonService, Depends(get_person_service)]
SessionServiceDep = Annotated[SessionService, Depends(get_session_service)]
MessageServiceDep = Annotated[MessageService, Depends(get_message_service)]
AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]
NoteServiceDep = Annotated[NoteService, Depends(get_note_service)]
TagServiceDep = Annotated[TagService, Depends(get_tag_service)]
AnalyticsServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]
SearchServiceDep = Annotated[SearchService, Depends(get_search_service)]
ReportServiceDep = Annotated[ReportService, Depends(get_report_service)]
AuditLogServiceDep = Annotated[AuditLogService, Depends(get_audit_log_service)]


# --------------------------------------------------------------------- auth --
_bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="AccessToken",
    description="Short-lived JWT issued by /auth/login. The browser never holds this "
    "directly — the Next.js BFF attaches it server-side (ADR-002).",
)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
    settings: AppSettings,
) -> User:
    """Resolve the authenticated user, or raise 401.

    Decoding raises ``TokenExpiredError`` specifically for an expired token, and
    that distinction matters: the BFF silently refreshes on ``TOKEN_EXPIRED`` and
    signs the user out on anything else.

    The user row is loaded on every request rather than trusted from the token.
    A JWT is a snapshot — deactivating an account or changing a role has to take
    effect immediately, not fifteen minutes later.
    """
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Authentication is required.", code="NOT_AUTHENTICATED")

    claims = decode_access_token(
        credentials.credentials,
        secret_key=settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    user = await users.get_with_settings(claims.sub)
    if user is None:
        raise AuthenticationError("This account no longer exists.", code="ACCOUNT_NOT_FOUND")
    if not user.is_active:
        raise AuthorizationError("This account has been deactivated.", code="ACCOUNT_DISABLED")

    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


async def get_access_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: AppSettings,
) -> AccessTokenClaims:
    """The decoded access token, without a database round trip.

    Used where the endpoint needs something the token knows but the user row does
    not — currently the session family, so the account screen can mark "this
    device". Re-verifying the signature costs microseconds; threading the claims
    through ``get_current_user`` would couple every consumer to a wider return
    type for the sake of one endpoint.
    """
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Authentication is required.", code="NOT_AUTHENTICATED")
    return decode_access_token(
        credentials.credentials,
        secret_key=settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


AccessClaimsDep = Annotated[AccessTokenClaims, Depends(get_access_claims)]


def require_roles(*roles: Role) -> Callable[[User], Awaitable[User]]:
    """Coarse route-level gating by role.

    This is only half of the enforcement. It answers "may this role call this
    endpoint"; it cannot answer "does this row belong to this user". Services
    still assert ownership. Route guards alone are how row-level leaks happen.
    """
    allowed = frozenset(roles)

    async def guard(user: CurrentUserDep) -> User:
        if user.role not in allowed:
            raise AuthorizationError(
                "Your role does not permit this action.", code="ROLE_NOT_PERMITTED"
            )
        return user

    return guard


def require_permission(permission: Permission) -> Callable[[User], Awaitable[User]]:
    """Gate on a capability rather than a role.

    Preferred over ``require_roles``: capabilities survive a role being split or
    renamed, and the endpoint then documents what it needs rather than who is
    currently allowed to do it.
    """

    async def guard(user: CurrentUserDep) -> User:
        if not has_permission(user.role, permission):
            raise AuthorizationError(
                "Your role does not permit this action.", code="PERMISSION_DENIED"
            )
        return user

    return guard


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
