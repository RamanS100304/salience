"""Data access for tag vocabularies and applied tags (M5a)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import Select, delete, func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.enums import TagColor
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.models.tag import MessageTag, Tag
from app.repositories.base import BaseRepository
from app.repositories.protocols import TagReplacement
from app.repositories.windowed import fetch_page


class TagRepository(BaseRepository[Tag]):
    model = Tag

    async def page_for_owner(
        self, owner_id: uuid.UUID, params: PageParams, *, search: str | None = None
    ) -> tuple[list[Tag], int]:
        """One page of a vocabulary, alphabetically, optionally narrowed by name."""
        filters = [Tag.owner_id == owner_id]
        if search:
            pattern = f"%{_escape_like(search)}%"
            filters.append(Tag.name.ilike(pattern, escape="\\"))
        query: Select[tuple[Tag]] = select(Tag).where(*filters).order_by(Tag.name, Tag.id)
        count = select(func.count()).select_from(Tag).where(*filters)
        return await fetch_page(self.session, query, params=params, count=count)

    async def try_add(self, *, owner_id: uuid.UUID, name: str, color: TagColor) -> Tag | None:
        """Add a tag to a vocabulary, or return ``None`` if the name is taken there.

        ``ON CONFLICT DO NOTHING`` against ``uq_tags_owner_name`` rather than
        check-then-insert, for the reason ``PredictionRepository.try_add_pending``
        gives: two concurrent creations of one name both pass any earlier check,
        and only the index can choose. ``name`` is ``CITEXT``, so the index —
        and therefore this — is case-insensitive.
        """
        tag_id = uuid7()
        stamped = (
            await self.session.execute(
                pg_insert(Tag)
                .values(id=tag_id, owner_id=owner_id, name=name, color=color)
                .on_conflict_do_nothing(index_elements=[Tag.owner_id, Tag.name])
                .returning(Tag.created_at, Tag.updated_at)
            )
        ).one_or_none()
        if stamped is None:
            return None
        created_at, updated_at = stamped
        return Tag(
            id=tag_id,
            owner_id=owner_id,
            name=name,
            color=color,
            created_at=created_at,
            updated_at=updated_at,
        )

    async def replace_on_message(
        self, *, message_id: uuid.UUID, owner_id: uuid.UUID, tag_ids: Sequence[uuid.UUID]
    ) -> TagReplacement:
        """Make ``owner_id``'s tags on a turn exactly ``tag_ids``, in one statement.

        Three common table expressions run as one statement on one snapshot:

        * ``wanted`` — those of ``tag_ids`` that ``owner_id`` actually owns;
        * ``removed`` — deletes the owner's tags on the turn that are not wanted;
        * ``added`` — inserts the wanted ones the turn does not carry yet.

        Other owners' tags are never touched. The answer says how many of the
        requested tags were the owner's, so the caller can refuse — and roll
        back — a request naming a tag that is not, and lists what changed for
        the audit trail. The caller must hold the turn's row lock
        (``MessageRepository.get_with_session(lock=True)``): without it, two
        replacements by one person could each delete only what the other had
        not yet inserted, and the turn would end with neither requested set.
        """
        wanted = (
            select(Tag.id).where(Tag.owner_id == owner_id, Tag.id.in_(list(tag_ids))).cte("wanted")
        )
        removed = (
            delete(MessageTag)
            .where(
                MessageTag.message_id == message_id,
                MessageTag.tagged_by == owner_id,
                MessageTag.tag_id.not_in(select(wanted.c.id)),
            )
            .returning(MessageTag.tag_id)
            .cte("removed")
        )
        added = (
            pg_insert(MessageTag)
            .from_select(
                ["message_id", "tag_id", "tagged_by"],
                select(literal(message_id), wanted.c.id, literal(owner_id)),
            )
            .on_conflict_do_nothing(index_elements=[MessageTag.message_id, MessageTag.tag_id])
            .returning(MessageTag.tag_id)
            .cte("added")
        )
        statement = select(
            select(func.array_agg(wanted.c.id)).scalar_subquery(),
            select(func.array_agg(removed.c.tag_id)).scalar_subquery(),
            select(func.array_agg(added.c.tag_id)).scalar_subquery(),
        )
        owned, gone, new = (await self.session.execute(statement)).one()
        return TagReplacement(
            owned=frozenset(owned or ()),
            removed=tuple(sorted(gone or (), key=str)),
            added=tuple(sorted(new or (), key=str)),
        )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
