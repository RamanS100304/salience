"""Connection lifecycle hooks for the async engine (ADR-042).

Two things every request used to pay for on a distant database, measured in M5a
against a link with Neon's 195 ms round trip (``architecture/07-…`` §3):

**1. A liveness probe on every checkout.** ``pool_pre_ping=True`` makes the
asyncpg dialect run ``BEGIN; SELECT; ROLLBACK`` before handing out a pooled
connection — four round trips, about 0.8 s on Neon, *every* time a request
touches the database, and twice for an analysis, which commits between its two
transactions. The probe exists because Neon suspends idle compute and a
connection that has sat in the pool may be dead. But a connection that was
returned to the pool seconds ago cannot have been suspended for inactivity, so
probing it buys nothing. ``install_idle_ping`` probes only a connection that
has been idle for longer than ``DB_PING_IDLE_SECONDS`` and, exactly as
``pool_pre_ping`` does, replaces it transparently if the probe fails.

**2. Type introspection, per connection, per type.** asyncpg learns the codec
for every type it has not seen — each native enum, and ``citext`` — by
introspecting it the first time a statement uses it. With the statement cache
disabled (ADR-014 rule 2) each introspection costs six round trips, and it is
paid again on every new connection, which ``pool_recycle`` creates every five
minutes. That is most of why the first analysis after a restart took 10 s.
``install_type_warmup`` asks the database which custom types exist and has
asyncpg introspect all of them in **one** batch when the connection opens.

Neither hook changes what a request does or sees; both change only how much
waiting a connection costs. Both are measured by ``tests/integration/test_db_events.py``.
"""

from __future__ import annotations

import time
from typing import Any, Final

from sqlalchemy import event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import ConnectionPoolEntry, PoolProxiedConnection

from app.core.logging import get_logger

logger = get_logger(__name__)

#: Key under which a connection remembers when it was last returned to the pool.
#: Kept in ``ConnectionPoolEntry.info``, which SQLAlchemy discards with the DBAPI
#: connection — so a brand-new connection carries no stamp and is never probed.
_IDLE_SINCE: Final[str] = "salience_idle_since"

#: The custom types of the application schema: every native enum, and
#: ``citext``. Read from the catalogue rather than from the models, so this
#: module needs no import from the model layer and so a type a migration has
#: not created yet is simply not asked for.
CUSTOM_TYPES_SQL: Final[str] = """
SELECT format('%I.%I', n.nspname, t.typname)
FROM pg_type AS t
JOIN pg_namespace AS n ON n.oid = t.typnamespace
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\\_%'
  AND (t.typtype = 'e' OR t.typname = 'citext')
ORDER BY 1
"""


def install_idle_ping(engine: AsyncEngine, *, idle_seconds: float) -> None:
    """Probe a pooled connection on checkout only if it has been idle that long.

    A failed probe raises ``DisconnectionError``, which the pool answers by
    discarding the connection and checking out another — the same transparent
    recovery ``pool_pre_ping`` gives, without its price on every request.
    """
    sync_engine = engine.sync_engine
    dialect = sync_engine.dialect

    @event.listens_for(sync_engine, "checkin")
    def _remember_when_idle(
        dbapi_connection: DBAPIConnection | None, record: ConnectionPoolEntry
    ) -> None:
        record.info[_IDLE_SINCE] = time.monotonic()

    @event.listens_for(sync_engine, "checkout")
    def _probe_if_idle(
        dbapi_connection: DBAPIConnection,
        record: ConnectionPoolEntry,
        proxy: PoolProxiedConnection,
    ) -> None:
        idle_since: float | None = record.info.get(_IDLE_SINCE)
        if idle_since is None or time.monotonic() - idle_since < idle_seconds:
            return
        try:
            dialect.do_ping(dbapi_connection)
        except Exception as exc:
            logger.info("database_connection_replaced", reason=type(exc).__name__)
            raise DisconnectionError("pooled connection failed its liveness probe") from exc


def install_type_warmup(engine: AsyncEngine) -> None:
    """Introspect every custom type once, in one batch, when a connection opens.

    Best effort by design: a failure here is logged and the connection is used
    anyway, falling back to asyncpg's own per-type introspection. A warm-up that
    could refuse a connection would turn a missing migration — a new enum the
    code expects but the database does not have yet — into an outage of every
    endpoint rather than of the one that uses it.
    """

    @event.listens_for(engine.sync_engine, "connect")
    def _warm_types(dbapi_connection: Any, record: ConnectionPoolEntry) -> None:
        try:
            dbapi_connection.run_async(_introspect_custom_types)
        except Exception as exc:
            logger.warning("database_type_warmup_failed", error=type(exc).__name__)


async def _introspect_custom_types(connection: Any) -> None:
    """Run on the raw asyncpg connection, outside any transaction.

    Two statements: the catalogue query that names the types, then a
    ``SELECT NULL::a, NULL::b, …`` whose result columns are exactly those types,
    which makes asyncpg introspect all of them together and cache their codecs
    for the lifetime of the connection.
    """
    names = [row[0] for row in await connection.fetch(CUSTOM_TYPES_SQL)]
    if names:
        await connection.fetch("SELECT " + ", ".join(f"NULL::{name}" for name in names))
