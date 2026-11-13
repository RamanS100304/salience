"""Shared test fixtures.

Environment defaults are installed *before* the application is imported so the
suite never reads a developer's real ``.env``. Real environment variables take
precedence over the dotenv file in pydantic-settings, so ``setdefault`` here is
enough to make every unit test hermetic — and a stray connection to a real Neon
branch during a unit test becomes impossible rather than merely unlikely.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator

os.environ.setdefault("ENVIRONMENT", "local")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/salience_test")
os.environ.setdefault(
    "DIRECT_DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/salience_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-value-not-used-in-any-real-environment")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")
# The mock's simulated latency is for watching loading states in a browser. In
# the suite it would only add a third of a second to every analysis; the tests
# that verify the setting set it explicitly and measure it.
os.environ.setdefault("AI_MOCK_LATENCY_MS", "0")
# The suite is written against the deterministic mock. A developer whose .env
# selects the trained models (AI_PROVIDER=bert, ADR-078) must not have every
# test load 900 MB of weights and get non-mock answers; the tests that run the
# real models opt in through SALIENCE_TEST_BERT_MODELS instead.
os.environ.setdefault("AI_PROVIDER", "mock")
# Reports (M7) write PDFs. The suite writes them under a directory of its own,
# never into a developer's ``var/storage``.
os.environ.setdefault(
    "STORAGE_LOCAL_PATH",
    os.path.join(tempfile.gettempdir(), f"salience-test-storage-{os.getpid()}"),
)

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTP client bound directly to the ASGI app — no network, no server."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client
