"""Generic repository.

A repository owns *how data is fetched and written*. It does not own *whether it
should be* — no authorization, no business rules, no transaction management
(ADR-004, rules 3 and 6). Services compose repositories and decide.

Concrete repositories subclass this and add only the queries their aggregate
needs. When a query is more than a filtered select, it belongs in the concrete
subclass, not here: a base class that grows a query DSL becomes the thing every
future change has to fight.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Generic, TypeVar, cast
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from sqlalchemy import Executable
    from sqlalchemy.engine import CursorResult

from app.core.pagination import PageParams
from app.models.base import Base, SoftDeleteMixin

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """CRUD primitives shared by every aggregate."""

    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------- internals
    @property
    def _supports_soft_delete(self) -> bool:
        return issubclass(self.model, SoftDeleteMixin)

    def _base_query(self, *, include_deleted: bool = False) -> Select[tuple[ModelT]]:
        query = select(self.model)
        if self._supports_soft_delete and not include_deleted:
            query = query.where(self.model.deleted_at.is_(None))  # type: ignore[attr-defined]
        return query

    # ----------------------------------------------------------------- reads
    async def get(self, entity_id: UUID, *, include_deleted: bool = False) -> ModelT | None:
        """Return one entity by id, or ``None``.

        Returning ``None`` rather than raising is deliberate: only the service
        knows whether absence is an error (a fetch) or expected (an upsert probe).
        """
        query = self._base_query(include_deleted=include_deleted).where(
            self.model.id == entity_id  # type: ignore[attr-defined]
        )
        return (await self.session.execute(query)).scalar_one_or_none()

    async def paginate(
        self,
        *,
        params: PageParams,
        filters: list[Any] | None = None,
        order_by: Any | None = None,
        include_deleted: bool = False,
    ) -> tuple[list[ModelT], int]:
        """Return one page of entities together with the total match count.

        Named ``paginate`` rather than ``list`` deliberately: a method called
        ``list`` shadows the builtin inside the class body, which makes every
        ``list[...]`` annotation in the class resolve to the method instead of
        the type.
        """
        query = self._base_query(include_deleted=include_deleted)
        if filters:
            query = query.where(*filters)

        total = await self.count(filters=filters, include_deleted=include_deleted)

        query = query.order_by(order_by if order_by is not None else self.model.id.desc())  # type: ignore[attr-defined]
        query = query.offset(params.offset).limit(params.limit)

        rows = (await self.session.execute(query)).scalars().all()
        return list(rows), total

    async def count(
        self, *, filters: list[Any] | None = None, include_deleted: bool = False
    ) -> int:
        query = select(func.count()).select_from(self.model)
        if self._supports_soft_delete and not include_deleted:
            query = query.where(self.model.deleted_at.is_(None))  # type: ignore[attr-defined]
        if filters:
            query = query.where(*filters)
        return (await self.session.execute(query)).scalar_one()

    async def exists(self, *filters: Any) -> bool:
        query = select(func.count()).select_from(self.model).where(*filters).limit(1)
        return bool((await self.session.execute(query)).scalar_one())

    async def execute_dml(self, statement: Executable) -> int:
        """Run a bulk UPDATE or DELETE and return the affected row count.

        ``AsyncSession.execute`` is annotated as returning ``Result``, which has
        no ``rowcount``; a DML statement always yields a ``CursorResult`` at
        runtime. The cast states that once, here, rather than in every caller.
        """
        result = cast("CursorResult[Any]", await self.session.execute(statement))
        await self.session.flush()
        return int(result.rowcount or 0)

    # ---------------------------------------------------------------- writes
    async def add(self, entity: ModelT) -> ModelT:
        """Stage a new entity and flush so its server-side defaults are populated.

        Flush, never commit — the transaction belongs to the service.
        """
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def update(self, entity: ModelT, **changes: Any) -> ModelT:
        """Apply changes, flush, and reload what the database generated.

        The refresh is not optional, and the reason is easy to miss. ``updated_at``
        carries ``onupdate=func.now()``, so its new value is produced by
        PostgreSQL rather than by Python. After the UPDATE, SQLAlchemy marks that
        attribute *expired*: the in-memory value is known to be stale and the
        next read has to fetch it.

        Under an async session, that fetch is lazy IO on plain attribute access,
        which raises ``MissingGreenlet`` — and it raises it not here but wherever
        the entity is later serialised, which is a confusing place to debug it.
        Refreshing inside the await that caused the expiry keeps the returned
        entity fully loaded, so callers can hand it straight to a Pydantic model.

        Nothing before M3 reached this: M1's update paths return tokens rather
        than the row they touched, so no expired attribute was ever read back.
        """
        for field, value in changes.items():
            setattr(entity, field, value)
        await self.session.flush()
        await self.session.refresh(entity)
        return entity

    async def soft_delete(self, entity: ModelT) -> ModelT:
        if not self._supports_soft_delete:
            raise TypeError(f"{self.model.__name__} does not support soft deletion")
        entity.deleted_at = datetime.now(UTC)  # type: ignore[attr-defined]
        await self.session.flush()
        # Same reason as ``update``: the write fires ``onupdate`` and expires
        # ``updated_at``, and a caller that serialises the row afterwards would
        # trigger lazy IO outside the async context.
        await self.session.refresh(entity)
        return entity

    async def restore(self, entity: ModelT) -> ModelT:
        if not self._supports_soft_delete:
            raise TypeError(f"{self.model.__name__} does not support soft deletion")
        entity.deleted_at = None  # type: ignore[attr-defined]
        await self.session.flush()
        return entity

    async def hard_delete(self, entity: ModelT) -> None:
        """Irreversible removal. Reserved for the admin purge path (ADR-007)."""
        await self.session.delete(entity)
        await self.session.flush()
