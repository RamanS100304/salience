"""Settings validation.

Configuration mistakes are the most common cause of a broken environment, so the
rules that catch them are worth testing directly.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

BASE = {
    "DATABASE_URL": "postgresql+asyncpg://u:p@host/db",
    "DIRECT_DATABASE_URL": "postgresql+psycopg://u:p@host/db",
    "JWT_SECRET_KEY": "a" * 48,
}


def make(**overrides: object) -> Settings:
    return Settings(**{**BASE, **overrides})  # type: ignore[arg-type]


def test_sync_driver_in_database_url_is_rejected() -> None:
    with pytest.raises(ValidationError, match="async driver"):
        make(DATABASE_URL="postgresql://u:p@host/db")


def test_async_driver_in_direct_url_is_rejected() -> None:
    with pytest.raises(ValidationError, match="sync psycopg driver"):
        make(DIRECT_DATABASE_URL="postgresql+asyncpg://u:p@host/db")


def test_cors_origins_accepts_a_comma_separated_string() -> None:
    settings = make(CORS_ORIGINS="https://a.dev, https://b.dev")
    assert settings.CORS_ORIGINS == ["https://a.dev", "https://b.dev"]


def test_production_rejects_a_placeholder_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        make(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="replace-me-with-a-generated-secret",
            CORS_ORIGINS="https://app.example.com",
        )


def test_production_rejects_plaintext_cors_origins() -> None:
    with pytest.raises(ValidationError, match="HTTPS-only"):
        make(ENVIRONMENT="production", CORS_ORIGINS="http://localhost:3000")


def test_s3_backend_requires_a_bucket() -> None:
    with pytest.raises(ValidationError, match="STORAGE_S3_BUCKET"):
        make(STORAGE_BACKEND="s3")


#: The minimum a production configuration must now satisfy.
PRODUCTION = {
    "ENVIRONMENT": "production",
    "CORS_ORIGINS": "https://app.example.com",
    "MAILER": "smtp",
    "SMTP_HOST": "smtp.example.com",
}


def test_docs_are_disabled_in_production() -> None:
    settings = make(**PRODUCTION)
    assert settings.docs_url is None
    assert settings.openapi_url is None
    assert settings.is_production is True


def test_production_rejects_the_console_mailer() -> None:
    """Otherwise every password-reset email is silently discarded."""
    with pytest.raises(ValidationError, match="MAILER=console"):
        make(**{**PRODUCTION, "MAILER": "console"})


def test_smtp_mailer_requires_a_host() -> None:
    with pytest.raises(ValidationError, match="SMTP_HOST"):
        make(MAILER="smtp")


def test_tls_is_required_for_a_remote_database() -> None:
    settings = make(DATABASE_URL="postgresql+asyncpg://u:p@db.neon.tech/salience")
    assert settings.database_requires_tls is True
    assert settings.engine_connect_args["ssl"] == "require"


def test_tls_is_not_demanded_of_a_loopback_database() -> None:
    """A local PostgreSQL — the CI integration database — has no TLS to offer."""
    settings = make(DATABASE_URL="postgresql+asyncpg://u:p@127.0.0.1:5432/salience")
    assert settings.database_requires_tls is False
    assert "ssl" not in settings.engine_connect_args


def test_docs_are_enabled_locally() -> None:
    assert make().docs_url == "/docs"


def test_pooler_connect_args_disable_prepared_statements() -> None:
    """Non-negotiable for PgBouncer transaction pooling (ADR-014, rule 2)."""
    args = make(
        DATABASE_URL="postgresql+asyncpg://u:p@ep-x-pooler.neon.tech/db"
    ).engine_connect_args
    assert args["statement_cache_size"] == 0
    assert args["prepared_statement_cache_size"] == 0
    assert args["ssl"] == "require"


def test_the_driver_gives_up_on_a_silent_database() -> None:
    """Without these an unreachable database held every request (ADR-083)."""
    args = make().engine_connect_args
    assert args["timeout"] == 8.0
    assert args["command_timeout"] == 12.0
    assert "statement_timeout" not in args["server_settings"]


def test_the_database_time_limits_can_be_tuned() -> None:
    args = make(DB_CONNECT_TIMEOUT_SECONDS=3, DB_STATEMENT_TIMEOUT_SECONDS=20).engine_connect_args
    assert (args["timeout"], args["command_timeout"]) == (3, 20)
    with pytest.raises(ValidationError, match="DB_STATEMENT_TIMEOUT_SECONDS"):
        make(DB_STATEMENT_TIMEOUT_SECONDS=0)
