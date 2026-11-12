"""What part of a message a search result shows (M8)."""

from __future__ import annotations

from app.services.search_snippet import MATCH_CLOSE, MATCH_OPEN, SnippetSpan, build_snippet


def mark(word: str) -> str:
    return f"{MATCH_OPEN}{word}{MATCH_CLOSE}"


def render(parts: list[SnippetSpan]) -> str:
    return "".join(f"[{p.text}]" if p.match else p.text for p in parts)


def test_a_short_message_is_shown_whole_with_its_marks() -> None:
    marked = f"I feel {mark('trapped')} and {mark('trapped')} again"
    assert render(build_snippet(marked, fragment=None, width=200)) == (
        "I feel [trapped] and [trapped] again"
    )


def test_a_long_message_is_cut_around_the_first_match_on_word_boundaries() -> None:
    before = " ".join(f"w{i}" for i in range(80))
    after = " ".join(f"z{i}" for i in range(80))
    parts = build_snippet(f"{before} {mark('lantern')} {after}", fragment=None, width=60)
    text = render(parts)
    assert text.startswith("…") and text.endswith("…")
    assert "[lantern]" in text
    # Never opens or closes mid-word.
    body = text.strip("…")
    assert all(token.startswith(("w", "z", "[")) for token in body.split())
    assert len(body) <= 60


def test_a_fragment_is_marked_when_the_database_marked_nothing() -> None:
    parts = build_snippet("I feel TRAPPED inside", fragment="rapp", width=200)
    assert render(parts) == "I feel T[RAPP]ED inside"


def test_the_fragment_is_literal_text_not_a_pattern() -> None:
    assert render(build_snippet("a.b axb", fragment="a.b", width=200)) == "[a.b] axb"


def test_nothing_searched_shows_the_opening() -> None:
    text = " ".join(f"word{i}" for i in range(100))
    rendered = render(build_snippet(text, fragment=None, width=40))
    assert rendered.startswith("word0 ") and rendered.endswith("…")
    assert "[" not in rendered


def test_a_match_at_the_very_end_is_reached() -> None:
    text = " ".join(f"w{i}" for i in range(100)) + " " + mark("end")
    rendered = render(build_snippet(text, fragment=None, width=40))
    assert rendered.startswith("…") and rendered.endswith("[end]")


def test_adjacent_plain_runs_are_one_part() -> None:
    parts = build_snippet(f"a {mark('b')} c", fragment=None, width=100)
    assert [p.match for p in parts] == [False, True, False]


def test_an_unclosed_mark_is_dropped_rather_than_swallowing_the_text() -> None:
    assert render(build_snippet(f"a {MATCH_OPEN}b c", fragment=None, width=100)) == "a b c"
