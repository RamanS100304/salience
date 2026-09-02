"""Database engines and session management (ADR-014).

Two engines exist for two jobs:

* the **async** engine, used by every request, pointed at Neon's pooled endpoint;
* the **sync** engine, used only by Alembic, pointed at the direct endpoint.

Only the async engine is created here. Alembic builds its own from
``DIRECT_DATABASE_URL`` in ``alembic/env.py``.

The declarative ``Base`` lives in ``app.models.base`` so that this module has no
dependency on the model layer and can be imported by anything.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.sql import text

from app.core.config import get_settings
from app.core.exceptions import DatabaseUnavailableError
from app.core.logging import get_logger

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    """Return the process-wide async engine.

    Created lazily rather than at import time so that tooling which merely
    imports the application — schema export, unit tests with fake repositories —
    never opens a socket.

    ``pool_pre_ping`` matters more here than on a self-hosted database: Neon
    suspends idle compute, so a connection that has been sitting in the pool may
    be dead. Pre-ping converts that into a transparent reconnect instead of an
    intermittent 500 that only appears after a quiet period.
    """
    settings = get_settings()
    return create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DB_ECHO,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,
        pool_recycle=settings.DB_POOL_RECYCLE_SECONDS,
        connect_args=settings.engine_connect_args,
    )


@lru_cache(maxsize=1)
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide session factory.

    ``expire_on_commit=False`` is required: without it, attribute access on an
    entity after the service commits triggers a lazy refresh, which in async
    SQLAlchemy raises ``MissingGreenlet`` at response-serialisation time.
    """
    return async_sessionmaker(
        bind=get_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield a request-scoped session.

    The transaction boundary belongs to the service layer (ADR-004, rule 6), so
    this does not commit. It guarantees only that the session is rolled back on
    an unhandled error and always closed.
    """
    session = get_sessionmaker()()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def check_connection() -> None:
    """Raise ``DatabaseUnavailableError`` if the database is unreachable.

    Used by ``/health/ready``. On Neon this doubles as a wake signal for a
    suspended compute endpoint.
    """
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.error("database_unreachable", error=str(exc))
        raise DatabaseUnavailableError("Could not reach the database") from exc


async def dispose_engine() -> None:
    """Close every pooled connection. Called from the application lifespan."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
