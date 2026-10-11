"""Fixtures for tests that need a real PostgreSQL.

Skipped entirely unless ``SALIENCE_RUN_INTEGRATION=1``, so a developer without a
database still gets a green suite. CI sets it, points ``DATABASE_URL`` at a
service container, and applies the migrations first — which means these tests
exercise the schema the migrations actually produce, not one assembled by
``metadata.create_all``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_engine, get_sessionmaker
from app.main import create_app

#: Order matters — children before parents, so foreign keys never block the wipe.
TABLES = (
    "reports",
    "message_tags",
    "tags",
    "reviewer_note_revisions",
    "reviewer_notes",
    "explanation_tokens",
    "predictions",
    "model_versions",
    "messages",
    "conversation_sessions",
    "persons",
    "audit_logs",
    "password_reset_tokens",
    "refresh_tokens",
    "user_settings",
    "users",
)


@pytest.fixture(autouse=True)
async def database_per_test() -> AsyncIterator[None]:
    """Give each test a connection pool bound to its own event loop, and a clean slate.

    Two problems solved at once.

    The engine is an ``lru_cache`` singleton, so its pool binds to whichever
    event loop created it. pytest-asyncio runs each test in a fresh loop, so the
    second test inherits connections belonging to a loop that no longer exists
    and asyncpg raises "attached to a different loop". Clearing the cache and
    disposing around every test is what keeps the singleton — which is correct
    for a server process — from being wrong in a test process.

    Truncating rather than wrapping in a transaction is deliberate: the
    application commits its own transactions, so an outer one would not contain
    it. A shared database also makes tests order-dependent, and an
    order-dependent suite is one that passes locally and fails in CI.
    """
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()

    engine = get_engine()
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))

    try:
        yield
    finally:
        await engine.dispose()
        get_engine.cache_clear()
        get_sessionmaker.cache_clear()


@pytest.fixture
async def api() -> AsyncIterator[AsyncClient]:
    """An HTTP client bound to the real application, over the real database."""
    app = create_app(get_settings())
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver/api/v1") as client:
        yield client


@pytest.fixture
async def db_session() -> AsyncIterator[object]:
    """A session for assertions that go behind the API."""
    async with get_sessionmaker()() as session:
        yield session
