"""The composition root.

Every dependency the interface layer injects is assembled here, and only here.
Routers ask for an abstraction; this module decides which implementation
satisfies it. That indirection is what makes the Semester-2 model swap a
configuration change (ADR-005).

Authentication and service-factory dependencies are added in M1 and M3 as their
layers land. Nothing is stubbed in advance.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.constants import (
    DEFAULT_CURSOR_LIMIT,
    DEFAULT_PAGE_SIZE,
    MAX_CURSOR_LIMIT,
    MAX_PAGE_SIZE,
)
from app.core.database import get_session
from app.core.pagination import CursorParams, PageParams

# --------------------------------------------------------------------- core --
DbSession = Annotated[AsyncSession, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]


# --------------------------------------------------------------- pagination --
def page_params(
    page: Annotated[int, Query(ge=1, description="1-based page number")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description="Items per page")
    ] = DEFAULT_PAGE_SIZE,
) -> PageParams:
    """Offset pagination for table views."""
    return PageParams(page=page, page_size=page_size)


def cursor_params(
    cursor: Annotated[
        str | None, Query(description="Opaque cursor from a previous response's meta.next_cursor")
    ] = None,
    limit: Annotated[
        int, Query(ge=1, le=MAX_CURSOR_LIMIT, description="Items per slice")
    ] = DEFAULT_CURSOR_LIMIT,
) -> CursorParams:
    """Cursor pagination for the append-only message timeline."""
    return CursorParams(cursor=cursor, limit=limit)


Pagination = Annotated[PageParams, Depends(page_params)]
CursorPagination = Annotated[CursorParams, Depends(cursor_params)]
