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
