"""The part of a message a search result shows, with what matched marked (M8).

PostgreSQL decides *which words* matched: ``ts_headline`` knows the stemming
that made "trapped" match "trap", which Python does not. It returns the whole
message with each matched word between two private-use characters
(``MATCH_OPEN``, ``MATCH_CLOSE``), and this module decides *how much* to show:
a window around the first match, cut at word boundaries, with an ellipsis
wherever the message goes on.

A search that matched only as part of a word (``ILIKE``, the trigram fallback,
ADR-076) has no marks from PostgreSQL; the fragment itself is marked here,
case-insensitively. A message found by its facets alone shows its opening.

The result is plain text in parts, never markup, so the browser renders it as
text and a message containing ``<b>`` stays a message containing ``<b>``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

#: Private-use code points: no keyboard types them, and the repository strips
#: them from the text before PostgreSQL marks it, so a mark is always ours.
MATCH_OPEN: Final[str] = ""
MATCH_CLOSE: Final[str] = ""

ELLIPSIS: Final[str] = "…"

#: How much of the window comes before the first match.
_LEAD_SHARE: Final[float] = 0.3


@dataclass(frozen=True, slots=True)
class SnippetSpan:
    text: str
    match: bool


def _marked_spans(marked: str) -> tuple[str, list[tuple[int, int]]]:
    """The text without marks, and where each marked run was in it."""
    plain: list[str] = []
    spans: list[tuple[int, int]] = []
    position = 0
    start: int | None = None
    for character in marked:
        if character == MATCH_OPEN:
            start = position
        elif character == MATCH_CLOSE:
            if start is not None and position > start:
                spans.append((start, position))
            start = None
        else:
            plain.append(character)
            position += 1
    return "".join(plain), spans


def _fragment_spans(text: str, fragment: str) -> list[tuple[int, int]]:
    if not fragment:
        return []
    return [match.span() for match in re.finditer(re.escape(fragment), text, re.IGNORECASE)]


def _window(text: str, first: int, width: int) -> tuple[int, int]:
    """A window of about ``width`` characters around ``first``, on word boundaries."""
    if len(text) <= width:
        return 0, len(text)
    start = max(0, first - int(width * _LEAD_SHARE))
    end = min(len(text), start + width)
    start = max(0, end - width)
    if start > 0:
        # Forward to the next word, so the snippet never opens mid-word.
        boundary = text.find(" ", start)
        start = boundary + 1 if 0 <= boundary < first else start
    if end < len(text):
        boundary = text.rfind(" ", start, end)
        end = boundary if boundary > first else end
    return start, end


def build_snippet(marked: str, *, fragment: str | None, width: int) -> list[SnippetSpan]:
    """The parts of ``marked`` to show, matched runs flagged.

    ``marked`` is the message as ``ts_headline`` returned it (or the plain
    message when nothing was searched for). ``fragment`` is the text searched
    for, used only when PostgreSQL marked nothing.
    """
    text, spans = _marked_spans(marked)
    if not spans and fragment:
        spans = _fragment_spans(text, fragment.strip())
    first = spans[0][0] if spans else 0
    start, end = _window(text, first, width)

    parts: list[SnippetSpan] = []

    def add(piece: str, match: bool) -> None:
        if not piece:
            return
        if parts and parts[-1].match == match:
            parts[-1] = SnippetSpan(parts[-1].text + piece, match)
        else:
            parts.append(SnippetSpan(piece, match))

    if start > 0:
        add(ELLIPSIS, False)
    cursor = start
    for span_start, span_end in spans:
        if span_end <= start or span_start >= end:
            continue
        left, right = max(span_start, start), min(span_end, end)
        add(text[cursor:left], False)
        add(text[left:right], True)
        cursor = right
    add(text[cursor:end], False)
    if end < len(text):
        add(ELLIPSIS, False)
    return parts
