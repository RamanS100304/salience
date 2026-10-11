"""Transaction boundary.

ADR-004 rule 6 puts transactions in the service layer, not the repositories — a
repository that commits cannot be composed, because two of them in one use case
produce two transactions and a half-applied change.

But a service that imports ``AsyncSession`` to call ``commit()`` has imported
SQLAlchemy into the domain. This protocol is the seam between those two facts:
services depend on ``UnitOfWork``, the composition root supplies the SQLAlchemy
implementation, and unit tests supply a fake that records whether a commit
happened — which turns "did this use case actually persist?" into an assertion.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Protocol, runtime_checkable

from sqlalchemy.ext.asyncio import AsyncSession


@runtime_checkable
class UnitOfWork(Protocol):
    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


class SqlAlchemyUnitOfWork:
    """The session, exposed as a transaction boundary and nothing more."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()


@runtime_checkable
class Snapshot(Protocol):
    """A read-only transaction in which every statement sees the same moment.

    PostgreSQL's default isolation, READ COMMITTED, takes a new snapshot per
    statement, so two reads in one transaction can disagree about an analysis
    that committed between them. A report makes its figures and its message log
    in separate statements, and they must agree (M7, ADR-068): inside
    ``snapshot()`` they run under REPEATABLE READ, and see the database as it
    was at the first one.
    """

    def snapshot(self) -> AbstractAsyncContextManager[None]: ...


class SqlAlchemySnapshot:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @asynccontextmanager
    async def snapshot(self) -> AsyncIterator[None]:
        # Must open the transaction: an isolation level cannot change inside one.
        if self._session.in_transaction():
            await self._session.rollback()
        await self._session.connection(
            execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
        )
        try:
            yield
        finally:
            await self._session.rollback()
