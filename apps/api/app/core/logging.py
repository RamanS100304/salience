"""Structured logging.

JSON in every deployed environment so logs are queryable; a human-readable
console renderer locally so development is bearable. Both carry the request id,
which is what makes a log line in the API correlatable with a request that
originated in the Next.js BFF.

Note on processor choice: the renderer is fed by ``PrintLoggerFactory``, which
is deliberately *not* a stdlib logger. Everything in ``structlog.stdlib``
therefore stays out of the pipeline — those processors reach for attributes only
a ``logging.Logger`` has. The logger name is bound explicitly in ``get_logger``
instead, which is both cheaper and independent of structlog's stdlib bridge.
"""

from __future__ import annotations

import io
import logging
import sys
from contextvars import ContextVar
from typing import Any

import structlog
from structlog.typing import EventDict, FilteringBoundLogger, Processor

from app.core.config import Settings

#: Set by RequestContextMiddleware, read by the processor below.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def inject_request_id(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    """Attach the current request id to every log line, when one is set.

    Public because it is part of this module's contract and is asserted
    directly in the tests — correlation across the BFF and the API is the
    whole reason the logging setup exists.
    """
    request_id = request_id_var.get()
    if request_id is not None:
        event_dict["request_id"] = request_id
    return event_dict


def configure_logging(settings: Settings) -> None:
    """Configure structlog and route stdlib logging through it.

    Called once from the application lifespan. Uvicorn's own loggers are left
    alone deliberately — its access log is useful during development and is
    disabled in production by the start command instead.
    """
    _tolerate_unencodable_output()
    level = getattr(logging, settings.LOG_LEVEL)

    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        inject_request_id,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    renderer: Processor = (
        structlog.dev.ConsoleRenderer(colors=True)
        if settings.is_local
        else structlog.processors.JSONRenderer()
    )

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    for noisy in ("sqlalchemy.engine", "asyncio", "multipart"):
        logging.getLogger(noisy).setLevel(max(level, logging.WARNING))


def _tolerate_unencodable_output() -> None:
    """Write a character the output cannot encode as ``?`` instead of raising.

    On Windows, when ``dev.ps1`` pipes the API's output to its log, Python
    writes in the console's code page (cp1252). A logged value holding any
    character outside it (an arrow, a non-Latin name) then made the log call
    itself raise ``UnicodeEncodeError``, so an error handler failed while
    reporting an error and the caller got a bare 500. Elsewhere the output is
    UTF-8 and nothing changes.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")


def get_logger(name: str | None = None) -> FilteringBoundLogger:
    """Return a bound logger. Prefer ``get_logger(__name__)`` at module scope.

    The module name is bound as a normal event key rather than derived by a
    stdlib processor, so it survives regardless of which logger factory is
    configured.
    """
    logger: FilteringBoundLogger = structlog.get_logger()
    return logger.bind(logger=name) if name else logger
