"""Pagination primitives."""

from __future__ import annotations

import pytest

from app.core.exceptions import ValidationFailedError
from app.core.pagination import CursorParams, Page, PageMeta, PageParams


def test_offset_is_derived_from_page_and_size() -> None:
    assert PageParams(page=1, page_size=25).offset == 0
    assert PageParams(page=3, page_size=25).offset == 50


@pytest.mark.parametrize(("page", "page_size"), [(0, 25), (-1, 25), (1, 0), (1, 1000)])
def test_invalid_parameters_are_rejected(page: int, page_size: int) -> None:
    with pytest.raises(ValidationFailedError):
        PageParams(page=page, page_size=page_size)


def test_page_meta_arithmetic() -> None:
    meta = PageMeta.build(params=PageParams(page=2, page_size=10), total_items=25)
    assert meta.total_pages == 3
    assert meta.has_next is True
    assert meta.has_previous is True


def test_page_meta_on_an_empty_result() -> None:
    meta = PageMeta.build(params=PageParams(page=1, page_size=10), total_items=0)
    assert meta.total_pages == 0
    assert meta.has_next is False
    assert meta.has_previous is False


def test_page_envelope_builds_from_items() -> None:
    page: Page[int] = Page.build(items=[1, 2, 3], params=PageParams(), total_items=3)
    assert page.items == [1, 2, 3]
    assert page.meta.total_items == 3


def test_cursor_round_trips() -> None:
    encoded = CursorParams.encode({"sent_at": "2026-09-01T00:00:00Z", "id": "018f"})
    decoded = CursorParams(cursor=encoded).decode()
    assert decoded == {"sent_at": "2026-09-01T00:00:00Z", "id": "018f"}


def test_absent_cursor_decodes_to_none() -> None:
    assert CursorParams().decode() is None


def test_malformed_cursor_is_rejected() -> None:
    with pytest.raises(ValidationFailedError, match="malformed"):
        CursorParams(cursor="!!!not-base64!!!").decode()
