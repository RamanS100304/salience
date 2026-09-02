"""Alembic environment.

Runs against ``DIRECT_DATABASE_URL`` — the non-pooled Neon endpoint — over the
synchronous psycopg driver (ADR-014). PgBouncer in transaction mode mishandles
DDL and session-level locks, so migrations must never go through the pooler.

The URL is read from application settings rather than alembic.ini so there is
exactly one place a connection string is configured.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings, is_loopback
from app.models import Base  # Base.metadata is what autogenerate compares against

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Return the migration URL, forcing TLS for any remote host.

    Neon rejects unencrypted connections. psycopg negotiates TLS by default, but
    stating it explicitly means a misconfigured proxy fails loudly instead of
    silently downgrading. A loopback database is exempt: TLS protects nothing
    there, and demanding it makes a local PostgreSQL unreachable.
    """
    url = get_settings().DIRECT_DATABASE_URL
    if is_loopback(url) or "sslmode=" in url:
        return url
    return url + ("&sslmode=require" if "?" in url else "?sslmode=require")


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting — used for reviewing a migration."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
        include_schemas=False,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Apply migrations against the direct endpoint."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _database_url()

    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
            include_schemas=False,
            # Deterministic constraint names come from the naming convention on
            # Base.metadata; rendering them keeps downgrades reversible.
            render_as_batch=False,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
