"""The connection lifecycle hooks of ``core/db_events.py`` (ADR-042), against PostgreSQL.

Each claim the module makes is measured here rather than trusted:

* a connection idle past ``DB_PING_IDLE_SECONDS`` is probed, and a dead one is
  replaced without the request noticing — what ``pool_pre_ping`` used to give;
* a connection used more recently than that is *not* probed, which is the
  whole saving — and the price of that, a dead recent connection failing one
  request, is shown rather than hidden;
* a new connection introspects every custom type in one batch, and the
  statements after it introspect nothing;
* a warm-up that fails never stops the connection being used.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import get_settings
from app.core.db_events import install_idle_ping, install_type_warmup
from tests.integration import requires_database

pytestmark = [pytest.mark.integration, requires_database]


def build_engine(*, idle_seconds: float | None = None, warm: bool = False) -> AsyncEngine:
    settings = get_settings()
    engine = create_async_engine(
        settings.DATABASE_URL,
        pool_size=1,
        max_overflow=0,
        pool_pre_ping=False,
        connect_args=settings.engine_connect_args,
    )
    if idle_seconds is not None:
        install_idle_ping(engine, idle_seconds=idle_seconds)
    if warm:
        install_type_warmup(engine)
    return engine


@pytest.fixture
async def killer() -> AsyncIterator[AsyncEngine]:
    """A second engine, to terminate the first one's backend from outside it."""
    engine = build_engine()
    yield engine
    await engine.dispose()


async def backend_pid(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        return int((await connection.execute(text("SELECT pg_backend_pid()"))).scalar_one())


async def terminate(killer: AsyncEngine, pid: int) -> None:
    async with killer.connect() as connection:
        await connection.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})


class TestTheIdlePing:
    async def test_an_idle_dead_connection_is_replaced_without_the_caller_noticing(
        self, killer: AsyncEngine
    ) -> None:
        engine = build_engine(idle_seconds=0)
        try:
            first = await backend_pid(engine)
            await terminate(killer, first)

            second = await backend_pid(engine)

            assert second != first
        finally:
            await engine.dispose()

    async def test_a_recently_used_connection_is_not_probed(self) -> None:
        engine = build_engine(idle_seconds=3600)
        try:
            await backend_pid(engine)
            with patch.object(
                engine.sync_engine.dialect, "do_ping", wraps=engine.sync_engine.dialect.do_ping
            ) as ping:
                for _ in range(3):
                    await backend_pid(engine)
            assert ping.call_count == 0
        finally:
            await engine.dispose()

    async def test_a_connection_idle_past_the_threshold_is_probed_once_per_checkout(self) -> None:
        engine = build_engine(idle_seconds=0)
        try:
            await backend_pid(engine)
            with patch.object(
                engine.sync_engine.dialect, "do_ping", wraps=engine.sync_engine.dialect.do_ping
            ) as ping:
                for _ in range(3):
                    await backend_pid(engine)
            assert ping.call_count == 3
        finally:
            await engine.dispose()

    async def test_the_price_a_dead_recent_connection_fails_one_statement_then_heals(
        self, killer: AsyncEngine
    ) -> None:
        """The failure mode ADR-042 trades for 0.8 s a request, stated as a test.

        A connection killed within the idle window is handed out unprobed, so
        the statement on it fails; the pool is invalidated by that failure, and
        the next checkout is a fresh connection. On Neon this needs the compute
        to restart within seconds of a request — not auto-suspend, which waits
        five minutes of silence."""
        engine = build_engine(idle_seconds=3600)
        try:
            first = await backend_pid(engine)
            await terminate(killer, first)

            with pytest.raises(DBAPIError):
                await backend_pid(engine)
            assert await backend_pid(engine) != first
        finally:
            await engine.dispose()


class TestTheTypeWarmup:
    async def _introspections(self, engine: AsyncEngine) -> tuple[int, int]:
        """Introspection queries asyncpg ran while connecting, and afterwards."""
        calls: list[str] = []
        original = asyncpg.Connection._introspect_types

        async def counting(self: Any, *args: Any) -> Any:
            calls.append("introspect")
            return await original(self, *args)

        with patch.object(asyncpg.Connection, "_introspect_types", counting):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
                during_connect = len(calls)
                for statement in (
                    "SELECT role FROM users LIMIT 1",
                    "SELECT email FROM users LIMIT 1",
                    "SELECT speaker, idempotency_key FROM messages LIMIT 1",
                    "SELECT status, risk_level FROM predictions LIMIT 1",
                    "SELECT kind FROM model_versions LIMIT 1",
                    "SELECT name, color FROM tags LIMIT 1",
                ):
                    await connection.execute(text(statement))
                return during_connect, len(calls) - during_connect

    async def test_every_custom_type_is_learned_at_once_when_a_connection_opens(self) -> None:
        engine = build_engine(warm=True)
        try:
            during_connect, afterwards = await self._introspections(engine)
        finally:
            await engine.dispose()

        assert (during_connect, afterwards) == (1, 0)

    async def test_without_it_each_new_type_costs_its_own_introspection(self) -> None:
        """The cost the warm-up removes: six round trips per type, per connection."""
        engine = build_engine(warm=False)
        try:
            during_connect, afterwards = await self._introspections(engine)
        finally:
            await engine.dispose()

        assert during_connect == 0
        assert afterwards >= 5

    async def test_a_failed_warmup_never_refuses_the_connection(self) -> None:
        engine = build_engine(warm=True)

        async def broken(connection: Any) -> None:
            raise RuntimeError("catalogue unreadable")

        try:
            with patch("app.core.db_events._introspect_custom_types", broken):
                async with engine.connect() as connection:
                    value = (await connection.execute(text("SELECT 41 + 1"))).scalar_one()
        finally:
            await engine.dispose()

        assert value == 42
