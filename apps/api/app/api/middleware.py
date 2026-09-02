"""HTTP middleware.

Two layers, not three. Request identity and request timing are merged into a
single ``RequestContextMiddleware`` because every additional Starlette
``BaseHTTPMiddleware`` wraps the whole call stack in another coroutine chain, and
these two always run together and share the same clock read.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Final

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from app.core.constants import REQUEST_ID_HEADER
from app.core.ids import uuid7
from app.core.logging import get_logger, request_id_var

logger = get_logger(__name__)

#: Paths excluded from access logging — they are polled continuously by the
#: platform and would otherwise dominate the log volume.
_QUIET_PATHS: Final[frozenset[str]] = frozenset(
    {"/health", "/api/v1/health", "/api/v1/health/ready"}
)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign a request id, time the request, and emit one structured access log.

    An inbound ``X-Request-ID`` is honoured so that a trace started by the
    Next.js BFF stays a single trace end to end. That is the whole point: a log
    line in FastAPI is only useful if you can tie it back to the page render that
    caused it.
    """

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid7())
        token = request_id_var.set(request_id)
        request.state.request_id = request_id

        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - started) * 1000
            logger.exception(
                "request_failed",
                method=request.method,
                path=request.url.path,
                duration_ms=round(duration_ms, 2),
            )
            raise
        finally:
            request_id_var.reset(token)

        duration_ms = (time.perf_counter() - started) * 1000
        response.headers[REQUEST_ID_HEADER] = request_id
        response.headers["Server-Timing"] = f"app;dur={duration_ms:.2f}"

        if request.url.path not in _QUIET_PATHS:
            logger.info(
                "request_completed",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=round(duration_ms, 2),
            )
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply defence-in-depth response headers.

    The API serves JSON to a server-side caller, so its CSP can be maximally
    restrictive — nothing it returns is ever rendered as a document. The
    interactive docs are the one exception and are excluded, because Swagger UI
    legitimately loads its own assets.
    """

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        super().__init__(app)
        self.hsts = hsts

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )

        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            response.headers.setdefault(
                "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
            )

        if self.hsts:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )

        return response
