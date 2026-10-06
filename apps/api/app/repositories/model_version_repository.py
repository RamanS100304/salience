"""Data access for ModelVersion."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.ids import uuid7
from app.models.model_version import ModelVersion
from app.repositories.base import BaseRepository
from app.repositories.protocols import ModelIdentity


class ModelVersionRepository(BaseRepository[ModelVersion]):
    model = ModelVersion

    async def find(self, identities: Sequence[ModelIdentity]) -> list[ModelVersion]:
        """The rows matching any of ``identities``, in one round trip."""
        if not identities:
            return []
        query = select(ModelVersion).where(or_(*(_matches(identity) for identity in identities)))
        return list((await self.session.execute(query)).scalars().all())

    async def insert_missing(self, identities: Sequence[ModelIdentity]) -> None:
        """Insert any identity that has no row yet; tolerate a concurrent insert.

        ``ON CONFLICT DO NOTHING`` on the natural key rather than check-then-insert:
        two first-ever analyses running at once would both see the row missing,
        and the loser would otherwise fail the request with a unique violation.
        """
        if not identities:
            return
        statement = (
            insert(ModelVersion)
            .values(
                [
                    {
                        "id": uuid7(),
                        "kind": identity.kind,
                        "provider": identity.provider,
                        "name": identity.name,
                        "version": identity.version,
                    }
                    for identity in identities
                ]
            )
            .on_conflict_do_nothing(index_elements=["kind", "provider", "name", "version"])
        )
        await self.execute_dml(statement)

    async def activate(self, entity: ModelVersion) -> ModelVersion:
        """Make ``entity`` the active row of its kind.

        Two statements, in this order, because the partial unique index on
        ``is_active`` is checked row by row: setting the new row first would
        collide with the old one before it was cleared.
        """
        await self.execute_dml(
            update(ModelVersion)
            .where(
                ModelVersion.kind == entity.kind,
                ModelVersion.is_active.is_(True),
                ModelVersion.id != entity.id,
            )
            .values(is_active=False)
        )
        return await self.update(entity, is_active=True)


def _matches(identity: ModelIdentity) -> ColumnElement[bool]:
    return and_(
        ModelVersion.kind == identity.kind,
        ModelVersion.provider == identity.provider,
        ModelVersion.name == identity.name,
        ModelVersion.version == identity.version,
    )
