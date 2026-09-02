"""Pagination primitives.

Two strategies, chosen per endpoint rather than globally, because they solve
different problems:

* **Offset** (``?page=&page_size=``) for tables the user navigates by page
  number. Requires a total count, which is fine over an indexed, filtered set.
* **Cursor** (``?cursor=&limit=``) for the message timeline, which is append-only
  and can be long. Offset pagination over an append-only feed silently skips or
  repeats rows when new messages arrive mid-scroll; a cursor cannot.

The cursor is an opaque base64 token so that its composition stays an
implementation detail and can change without breaking clients.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from typing import Any, Generic, Self, TypeVar

from pydantic import BaseModel, Field

from app.core.constants import (
    DEFAULT_CURSOR_LIMIT,
    DEFAULT_PAGE_SIZE,
    MAX_CURSOR_LIMIT,
    MAX_PAGE_SIZE,
)
from app.core.exceptions import ValidationFailedError

ItemT = TypeVar("ItemT")


@dataclass(frozen=True, slots=True)
class PageParams:
    """Offset pagination request parameters."""

    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE

    def __post_init__(self) -> None:
        if self.page < 1:
            raise ValidationFailedError("page must be 1 or greater")
        if not 1 <= self.page_size <= MAX_PAGE_SIZE:
            raise ValidationFailedError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


@dataclass(frozen=True, slots=True)
class CursorParams:
    """Cursor pagination request parameters."""

    cursor: str | None = None
    limit: int = DEFAULT_CURSOR_LIMIT

    def __post_init__(self) -> None:
        if not 1 <= self.limit <= MAX_CURSOR_LIMIT:
            raise ValidationFailedError(f"limit must be between 1 and {MAX_CURSOR_LIMIT}")

    def decode(self) -> dict[str, Any] | None:
        """Decode the opaque cursor into its keyset payload."""
        if self.cursor is None:
            return None
        try:
            padded = self.cursor + "=" * (-len(self.cursor) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded))
        except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationFailedError("cursor is malformed") from exc
        if not isinstance(payload, dict):
            raise ValidationFailedError("cursor is malformed")
        return payload

    @staticmethod
    def encode(payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, separators=(",", ":"), default=str).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class PageMeta(BaseModel):
    """Offset pagination response metadata."""

    page: int = Field(ge=1, description="Current 1-based page number")
    page_size: int = Field(ge=1, description="Items requested per page")
    total_items: int = Field(ge=0, description="Total items matching the query")
    total_pages: int = Field(ge=0, description="Total pages available")
    has_next: bool
    has_previous: bool

    @classmethod
    def build(cls, *, params: PageParams, total_items: int) -> PageMeta:
        total_pages = (total_items + params.page_size - 1) // params.page_size
        return cls(
            page=params.page,
            page_size=params.page_size,
            total_items=total_items,
            total_pages=total_pages,
            has_next=params.page < total_pages,
            has_previous=params.page > 1,
        )


class CursorMeta(BaseModel):
    """Cursor pagination response metadata."""

    limit: int = Field(ge=1)
    next_cursor: str | None = Field(
        default=None, description="Pass back as ?cursor= to fetch the following slice"
    )
    has_more: bool


class Page(BaseModel, Generic[ItemT]):
    """Offset-paginated response envelope."""

    items: list[ItemT]
    meta: PageMeta

    @classmethod
    def build(cls, *, items: list[ItemT], params: PageParams, total_items: int) -> Self:
        return cls(items=items, meta=PageMeta.build(params=params, total_items=total_items))


class CursorPage(BaseModel, Generic[ItemT]):
    """Cursor-paginated response envelope."""

    items: list[ItemT]
    meta: CursorMeta

    @classmethod
    def build(cls, *, items: list[ItemT], limit: int, next_cursor: str | None) -> Self:
        return cls(
            items=items,
            meta=CursorMeta(limit=limit, next_cursor=next_cursor, has_more=next_cursor is not None),
        )
