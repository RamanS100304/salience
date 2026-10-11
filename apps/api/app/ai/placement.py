"""Where an explanation's words sit in the message they explain.

The contract returns an explanation as a list of words in reading order, not as
character offsets (``AnalysisResult``). Three readers need to find those words
in the text, and they must agree exactly:

* the pipeline, which refuses a result whose words cannot all be placed
  (``_validate_explanation`` in ``pipeline.py``);
* the web app's highlighter (``apps/web/src/features/analysis/highlight.ts``),
  which is tested against positions this rule produced
  (``highlight.fixtures.ts``);
* the PDF report (M7), which highlights the same words on paper.

This module is the rule, once, for the two Python readers. Before M7 it lived
inside ``pipeline.py`` as a private function; the report would otherwise have
needed a third copy, and a third copy is the one that drifts.

**The rule.** Keep a cursor, starting at 0. For each word, in the order given,
search for it as a whole word, case-insensitively, from the cursor on, and move
the cursor to the end of the match. A word that repeats is attributed to the
occurrence its token was listed against, not to every occurrence. A word that
cannot be found is reported as ``None`` and the scan carries on from the same
cursor, so one miss does not cost the rest.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Span:
    """A placed word: ``text[start:end]`` is the occurrence it was matched to."""

    start: int
    end: int


def whole_word(word: str) -> re.Pattern[str]:
    """A case-insensitive pattern for ``word`` not embedded in a longer word.

    Lookarounds rather than ``\\b``: a merged token such as ``self-harm`` or
    ``can't`` contains non-word characters, and ``\\b`` would place boundaries
    inside it. ``\\w`` is Unicode-aware in Python, which the web app matches
    with ``[\\p{L}\\p{N}_]`` and the ``u`` flag.
    """
    return re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)


def place(text: str, words: Sequence[str]) -> list[Span | None]:
    """Each word's occurrence in ``text``, by the reading-order rule, or ``None``."""
    cursor = 0
    spans: list[Span | None] = []
    for word in words:
        match = whole_word(word).search(text, cursor)
        if match is None:
            spans.append(None)
            continue
        cursor = match.end()
        spans.append(Span(start=match.start(), end=match.end()))
    return spans
