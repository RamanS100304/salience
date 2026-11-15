"""Exception handlers — the single translation point from domain to HTTP.

Every failure the client can see is produced here, in RFC 9457 Problem Details
form. Because this exists, no router and no service in the codebase contains a
``try/except`` whose only job is to build a response.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.constants import PROBLEM_TYPE_BASE, REQUEST_ID_HEADER
from app.core.exceptions import ConflictError, DatabaseUnavailableError, DomainError
from app.core.logging import get_logger
from app.schemas.common import ErrorDetail, ProblemDetail

logger = get_logger(__name__)

#: Below this, a failure is the caller's; at or above it, it is ours.
SERVER_ERROR_THRESHOLD = 500


def _problem_type(code: str) -> str:
    """Derive the stable ``type`` URI from a machine-readable error code."""
    return f"{PROBLEM_TYPE_BASE}/{code.lower().replace('_', '-')}"


def _render(
    request: Request,
    *,
    status_code: int,
    code: str,
    title: str,
    detail: str,
    errors: list[ErrorDetail] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    problem = ProblemDetail(
        type=_problem_type(code),
        title=title,
        status=status_code,
        detail=detail,
        code=code,
        request_id=request_id,
        errors=errors or [],
    )
    response_headers: dict[str, str] = dict(headers or {})
    if request_id:
        response_headers[REQUEST_ID_HEADER] = request_id

    return JSONResponse(
        status_code=status_code,
        content=problem.model_dump(mode="json"),
        headers=response_headers,
        media_type="application/problem+json",
    )


async def domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    if exc.status_code >= SERVER_ERROR_THRESHOLD:
        logger.error("domain_error", code=exc.code, detail=exc.detail, status=exc.status_code)
    return _render(
        request,
        status_code=exc.status_code,
        code=exc.code,
        title=exc.title,
        detail=exc.detail,
        errors=[ErrorDetail(**item) for item in exc.errors],
        headers=exc.headers,
    )


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    details: list[ErrorDetail] = []
    for error in exc.errors():
        location: tuple[Any, ...] = error.get("loc", ())
        details.append(
            ErrorDetail(
                field=".".join(str(part) for part in location),
                message=error.get("msg", "invalid value"),
                type=error.get("type"),
            )
        )
    return _render(
        request,
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        code="VALIDATION_FAILED",
        title="Validation failed",
        detail="The request body or parameters did not satisfy the schema.",
        errors=details,
    )


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = {
        401: "NOT_AUTHENTICATED",
        403: "PERMISSION_DENIED",
        404: "RESOURCE_NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        429: "RATE_LIMITED",
    }.get(exc.status_code, "HTTP_ERROR")

    return _render(
        request,
        status_code=exc.status_code,
        code=code,
        title=str(exc.detail) if exc.status_code < SERVER_ERROR_THRESHOLD else "Request failed",
        detail=str(exc.detail),
        headers=dict(exc.headers or {}),
    )


async def integrity_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """A unique or foreign-key violation that reached the database.

    The message is deliberately generic: constraint names describe the schema,
    and echoing them back is free reconnaissance for a caller.
    """
    assert isinstance(exc, IntegrityError)
    logger.warning("integrity_error", error=str(exc.orig))
    conflict = ConflictError("The request conflicts with existing data.")
    return _render(
        request,
        status_code=conflict.status_code,
        code=conflict.code,
        title=conflict.title,
        detail=conflict.detail,
    )


async def sqlalchemy_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, SQLAlchemyError)
    logger.exception("database_error")
    return _render(
        request,
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="DATABASE_ERROR",
        title="Database operation failed",
        detail="The database could not complete the request. Please retry shortly.",
    )


async def timeout_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """The database did not answer within its time limit (ADR-083).

    The driver raises the built-in ``TimeoutError`` both when a connection
    cannot be opened in time and when a statement runs too long, and SQLAlchemy
    does not wrap it, so without this it would reach the caller as a bare 500.
    Nothing else a request runs raises it: the report renderer's own time limit
    is handled inside the report service.
    """
    assert isinstance(exc, TimeoutError)
    return await domain_error_handler(
        request,
        DatabaseUnavailableError("The database did not answer in time. Please retry shortly."),
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Last resort. The detail is intentionally opaque; the log line is not."""
    logger.exception("unhandled_exception", error_type=type(exc).__name__)
    return _render(
        request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="INTERNAL_ERROR",
        title="Internal server error",
        detail="An unexpected error occurred. Quote the request id when reporting it.",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach every handler. Called once from ``create_app``."""
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)
    app.add_exception_handler(SQLAlchemyError, sqlalchemy_error_handler)
    app.add_exception_handler(TimeoutError, timeout_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
