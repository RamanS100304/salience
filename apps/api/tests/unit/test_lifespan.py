"""Startup and shutdown.

The rest of the HTTP suite drives the app through ``ASGITransport``, which does
**not** run the lifespan. That is fast and hermetic, but it means a failure that
only happens during startup — a logging misconfiguration, a bad storage path —
passes the whole suite and then dies on the first ``uvicorn`` run.

``TestClient`` used as a context manager runs the real lifespan, so these tests
cover exactly that gap. Since M5a the lifespan opens the first pooled
connection, best effort (ADR-042); these tests need no database, because an
unreachable one must never stop the process starting — which the last test here
asserts.
"""

from __future__ import annotations

import io
import sys
from unittest.mock import patch

import pytest
import structlog
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.constants import API_V1_PREFIX
from app.core.database import get_engine, get_sessionmaker
from app.core.logging import configure_logging, get_logger, inject_request_id, request_id_var
from app.main import create_app


def test_application_completes_startup_and_shutdown(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get(f"{API_V1_PREFIX}/health").status_code == 200


def test_logging_pipeline_accepts_a_real_log_call(settings: Settings) -> None:
    """Guards the processor chain against the logger factory it is paired with.

    ``structlog.stdlib`` processors reach for attributes only a
    ``logging.Logger`` exposes; the configured factory is ``PrintLoggerFactory``.
    Mixing the two raises at the first log call — which, for a line emitted in
    the lifespan, means the process never finishes starting.
    """
    configure_logging(settings)
    logger = get_logger(__name__)

    logger.info("pipeline_smoke_test", key="value")
    logger.warning("pipeline_smoke_test")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logger.exception("pipeline_smoke_test_exception")


def test_a_character_the_console_cannot_write_does_not_break_logging(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows the API's piped output is cp1252. A logged arrow used to raise
    UnicodeEncodeError inside the log call, so the error handler failed too."""
    buffer = io.BytesIO()
    console = io.TextIOWrapper(buffer, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    configure_logging(settings)
    try:
        get_logger(__name__).error("database_unreachable", error="timed out \u2192 host")
        console.flush()
    finally:
        structlog.reset_defaults()
    assert b"timed out ? host" in buffer.getvalue()


def test_logger_name_is_bound_as_an_event_key(settings: Settings) -> None:
    configure_logging(settings)
    assert structlog.get_context(get_logger("app.example")) == {"logger": "app.example"}


def test_anonymous_logger_binds_nothing(settings: Settings) -> None:
    configure_logging(settings)
    assert structlog.get_context(get_logger()) == {}


def test_request_id_processor_injects_the_current_value() -> None:
    """Correlation across the BFF and the API is the point of the whole setup."""
    token = request_id_var.set("trace-123")
    try:
        assert inject_request_id(None, "info", {})["request_id"] == "trace-123"
    finally:
        request_id_var.reset(token)


def test_request_id_processor_is_a_no_op_outside_a_request() -> None:
    assert "request_id" not in inject_request_id(None, "info", {})


def test_an_unreachable_database_does_not_stop_startup(settings: Settings) -> None:
    """The first connection is opened at startup to spare the first request its
    cost (M5a). A database that is down must still leave a running process whose
    readiness endpoint can say so — never a process that refuses to start."""
    unreachable = settings.model_copy(
        update={"DATABASE_URL": "postgresql+asyncpg://u:p@127.0.0.1:1/none"}
    )
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    try:
        with (
            patch("app.core.database.get_settings", return_value=unreachable),
            TestClient(create_app(unreachable)) as client,
        ):
            assert client.get(f"{API_V1_PREFIX}/health").status_code == 200
    finally:
        get_engine.cache_clear()
        get_sessionmaker.cache_clear()
