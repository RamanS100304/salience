"""One-statement offset pagination.

``BaseRepository.paginate`` issues a ``COUNT(*)`` and then the page: two round
trips, about 0.8 s on Neon. The annotation reads (M5a) fold the total into the
page itself with ``count(*) OVER ()``, which PostgreSQL computes over every
matching row before ``LIMIT`` applies. The only page that cannot carry its own
total is an empty one past the end, and only that page pays for a second query.
"""

from __future__ import annotations

from typing import Any, TypeVar

from sqlalchemy import Select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams

RowT = TypeVar("RowT")


async def fetch_rows(
    session: AsyncSession,
    query: Select[Any],
    *,
    params: PageParams,
    count: Select[tuple[int]],
) -> tuple[list[tuple[Any, ...]], int]:
    """One page of ``query``'s rows, each without the total, and the total.

    ``query`` must be fully ordered; ``count`` is the equivalent
    ``SELECT count(*)``, run only when the page comes back empty beyond the
    first. M8 moved M3's person and conversation lists here (they counted,
    then paged: two statements).
    """
    windowed = (
        query.add_columns(func.count().over().label("total"))
        .offset(params.offset)
        .limit(params.limit)
    )
    rows: list[Any] = list((await session.execute(windowed)).all())
    if rows:
        return [tuple(row[:-1]) for row in rows], int(rows[0][-1])
    if params.offset == 0:
        return [], 0
    return [], int((await session.execute(count)).scalar_one())


async def fetch_page(
    session: AsyncSession,
    query: Select[tuple[RowT]],
    *,
    params: PageParams,
    count: Select[tuple[int]],
) -> tuple[list[RowT], int]:
    """One page of ``query``'s single entity, and the total ``count`` would give."""
    rows, total = await fetch_rows(session, query, params=params, count=count)
    return [row[0] for row in rows], total
