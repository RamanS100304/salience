"""Liveness and readiness probes.

The distinction matters to the platform: a failing *liveness* probe means the
process should be restarted; a failing *readiness* probe means it should be
taken out of rotation but left alone. Conflating them causes restart loops
whenever a dependency has a bad minute.

Readiness also verifies that the applied migration matches the code's head
revision. A replica serving requests against a schema it was not written for is
a class of outage that is otherwise invisible until a query fails.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Final, Literal

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.api.deps import AppSettings, DbSession
from app.core.logging import get_logger
from app.schemas.common import HealthResponse, ReadinessCheck, ReadinessResponse

logger = get_logger(__name__)
router = APIRouter(tags=["health"])

API_ROOT: Final[Path] = Path(__file__).resolve().parents[4]


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness probe",
    description="Returns 200 whenever the process is running. Touches no dependency.",
)
async def health(settings: AppSettings) -> HealthResponse:
    return HealthResponse(environment=settings.ENVIRONMENT)


async def _check_database(session: DbSession) -> ReadinessCheck:
    started = time.perf_counter()
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        return ReadinessCheck(
            name="database",
            status="failed",
            detail=f"{type(exc).__name__}: {exc}",
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
    return ReadinessCheck(
        name="database",
        status="ok",
        detail="connection established",
        duration_ms=round((time.perf_counter() - started) * 1000, 2),
    )


async def _check_migrations(session: DbSession) -> ReadinessCheck:
    started = time.perf_counter()

    def elapsed() -> float:
        return round((time.perf_counter() - started) * 1000, 2)

    try:
        config = AlembicConfig(str(API_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(API_ROOT / "alembic"))
        head = ScriptDirectory.from_config(config).get_current_head()
    except Exception as exc:
        return ReadinessCheck(
            name="migrations",
            status="degraded",
            detail=f"could not read migration history: {exc}",
            duration_ms=elapsed(),
        )

    try:
        result = await session.execute(text("SELECT version_num FROM alembic_version"))
        applied = result.scalar_one_or_none()
    except Exception:
        applied = None

    if applied is None:
        return ReadinessCheck(
            name="migrations",
            status="failed",
            detail="no migrations applied — run: alembic upgrade head",
            duration_ms=elapsed(),
        )
    if applied != head:
        return ReadinessCheck(
            name="migrations",
            status="failed",
            detail=f"database at {applied}, code expects {head} — run: alembic upgrade head",
            duration_ms=elapsed(),
        )
    return ReadinessCheck(
        name="migrations", status="ok", detail=f"at head {head}", duration_ms=elapsed()
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    description=(
        "Verifies that the database is reachable and that the applied migration "
        "matches the revision this build expects. Returns 503 when either fails."
    ),
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def readiness(
    session: DbSession, settings: AppSettings, response: Response
) -> ReadinessResponse:
    database = await _check_database(session)
    checks = [database]

    # A migration probe against an unreachable database tells you nothing new.
    checks.append(
        await _check_migrations(session)
        if database.status == "ok"
        else ReadinessCheck(
            name="migrations",
            status="failed",
            detail="skipped — database unreachable",
            duration_ms=0.0,
        )
    )

    overall: Literal["ok", "degraded", "failed"]
    if any(check.status == "failed" for check in checks):
        overall = "failed"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif any(check.status == "degraded" for check in checks):
        overall = "degraded"
    else:
        overall = "ok"

    return ReadinessResponse(
        status=overall,
        environment=settings.ENVIRONMENT,
        checks=checks,
    )
