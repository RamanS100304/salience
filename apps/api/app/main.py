"""Application factory.

``create_app`` is a function rather than a module-level ``app`` object so that
tests, the schema exporter, and future workers can each build an isolated
instance with its own settings. ``app`` at the bottom is the ASGI entrypoint
uvicorn imports.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.registry import build_pipeline
from app.api.errors import register_exception_handlers
from app.api.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.constants import (
    API_V1_PREFIX,
    APP_DESCRIPTION,
    APP_NAME,
    APP_VERSION,
    DECISION_SUPPORT_DISCLAIMER,
    REQUEST_ID_HEADER,
)
from app.core.database import dispose_engine, open_first_connection
from app.core.logging import configure_logging, get_logger
from app.schemas.common import ProblemDetail

logger = get_logger(__name__)

#: Attached to every v1 route so the error contract is part of the published
#: schema rather than tribal knowledge. Without this, ProblemDetail never reaches
#: packages/contracts and the frontend has to guess at the error shape.
PROBLEM_RESPONSES: dict[int | str, dict[str, object]] = {
    422: {"model": ProblemDetail, "description": "Validation failed"},
    500: {"model": ProblemDetail, "description": "Internal server error"},
    503: {"model": ProblemDetail, "description": "A dependency is unavailable"},
}

OPENAPI_TAGS = [
    {"name": "health", "description": "Liveness and readiness probes."},
    {"name": "meta", "description": "Platform metadata and frozen prediction vocabularies."},
    {
        "name": "analysis",
        "description": "Running the AI models over SUBJECT turns, and reading what they said. "
        "Every prediction is immutable and bound to the model versions that made it.",
    },
    {
        "name": "annotation",
        "description": "Reviewer notes and tags — what people thought about a turn. Any role "
        "may annotate any turn it may read; notes keep their edit history.",
    },
    {
        "name": "analytics",
        "description": "Figures over analysed turns: the dashboard, one subject over time, and "
        "one conversation. Each read is one statement over the caller's read scope.",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start-up and shut-down.

    Migrations are deliberately NOT run here. Startup migrations race across
    replicas; they belong in a pre-deploy step (§12).
    """
    settings: Settings = app.state.settings
    configure_logging(settings)

    if settings.STORAGE_BACKEND == "local":
        settings.storage_local_root.mkdir(parents=True, exist_ok=True)

    # Build the AI pipeline now, not on the first request (M4). An AI_PROVIDER
    # nobody registered, or a model that cannot load, should stop the process
    # here with its reason — not answer the first analysis with a 503.
    pipeline = build_pipeline(settings)
    app.state.analysis_pipeline = pipeline

    logger.info(
        "application_started",
        service="salience-api",
        version=APP_VERSION,
        environment=settings.ENVIRONMENT,
        ai_provider=settings.AI_PROVIDER,
        ai_models={
            "distress": f"{pipeline.identity.distress.name}@{pipeline.identity.distress.version}",
            "emotion": f"{pipeline.identity.emotion.name}@{pipeline.identity.emotion.version}",
            "explainability": (
                f"{pipeline.identity.explainability.name}"
                f"@{pipeline.identity.explainability.version}"
            ),
        },
        storage_backend=settings.STORAGE_BACKEND,
    )

    # Pay for the first connection here rather than in the first request
    # (M5a, ADR-042). Logged, never fatal: readiness reports a missing database.
    if not await open_first_connection():
        logger.warning("database_unreachable_at_startup")
    try:
        yield
    finally:
        await dispose_engine()
        logger.info("application_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and wire the application."""
    settings = settings or get_settings()

    app = FastAPI(
        title=APP_NAME,
        description=f"{APP_DESCRIPTION}\n\n> {DECISION_SUPPORT_DISCLAIMER}",
        version=APP_VERSION,
        openapi_tags=OPENAPI_TAGS,
        docs_url=settings.docs_url,
        redoc_url=None,
        openapi_url=settings.openapi_url,
        lifespan=lifespan,
        contact={"name": "Salience", "url": "https://github.com/"},
        license_info={"name": "MIT"},
    )
    app.state.settings = settings

    # Middleware is applied outermost-first, which is the reverse of the order
    # it is registered in. CORS therefore goes last so that even an error
    # response carries the headers a browser needs to read it.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=not settings.is_local)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER, "Server-Timing"],
        max_age=600,
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=API_V1_PREFIX, responses=PROBLEM_RESPONSES)

    @app.get("/", include_in_schema=False)
    async def root() -> JSONResponse:
        return JSONResponse(
            {
                "service": APP_NAME,
                "version": APP_VERSION,
                "docs": settings.docs_url,
                "api": API_V1_PREFIX,
                "disclaimer": DECISION_SUPPORT_DISCLAIMER,
            }
        )

    return app


app = create_app()
