"""SQLAlchemy declarative base and the mixins every entity shares."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.ids import uuid7

#: Deterministic constraint names. Without this, Alembic autogenerate emits
#: migrations that try to drop constraints PostgreSQL named itself, and the
#: downgrade path silently stops working.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for every ORM model in Salience."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    def __repr__(self) -> str:  # pragma: no cover - debugging affordance
        identifier = getattr(self, "id", None)
        return f"<{type(self).__name__} id={identifier}>"


# The mixins below declare their columns directly rather than through
# ``declared_attr``. SQLAlchemy 2.0 copies plain ``mapped_column`` attributes to
# each subclass, and ``declared_attr`` is only required where a column must be
# constructed per class — a ForeignKey or a relationship. Using it here would
# also cost real type safety: mypy resolves a ``declared_attr`` through its
# descriptor and leaves instance attributes typed ``Mapped[UUID]`` instead of
# ``UUID``, so every ``user.id`` passed to a plain function becomes an error.


class UUIDPkMixin:
    """Time-ordered UUID primary key (ADR-006)."""

    id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True),
        primary_key=True,
        default=uuid7,
        sort_order=-100,
    )


class TimestampMixin:
    """Creation and modification instants, both maintained by the database.

    ``server_default``/``onupdate`` rather than Python defaults so that a row
    written by a migration, a bulk import, or psql carries the same timestamps as
    one written by the API.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        sort_order=100,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        sort_order=101,
    )


class SoftDeleteMixin:
    """Reversible deletion (ADR-007).

    Rows are never removed by the application. Every read path must filter on
    ``deleted_at IS NULL``; the partial indexes in the architecture exist so that
    filter is free.
    """

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        index=True,
        sort_order=102,
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None
