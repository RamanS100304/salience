"""The report's charts, as inline SVG (ADR-070).

§10 planned matplotlib PNGs. Inline SVG is drawn here instead, because the
report is HTML printed by Chromium: SVG stays sharp at any zoom and in print,
its text is real text (selectable, searchable, and set in the report's own
typeface), and it needs no plotting dependency. Each function returns markup
for one figure; the template puts a caption and, where a chart has more than a
handful of values, a table of the same numbers beneath it (ADR-058).

**Colour is never the only encoding** (frontend invariant 6, ADR-058), and on
paper it matters more than on screen — a report is printed in greyscale and
photocopied:

* risk levels are named on the axis or in the legend, and each level has its
  own **marker shape** (High a triangle, Medium a diamond, Low a circle);
* an uncertain rating is a **hollow** marker;
* in stacked columns High carries a **hatch**, and every segment is separated
  by a 2 px gap in the page colour;
* every emotion bar is labelled with its name and count.

The print palette is the screen's risk hues one step darker, validated against
white with the dataviz skill's checker: all checks pass, with the
amber/green pair in the 6 to 8 delta-E band for protanopia, which is legal only with
the secondary encodings above. Text never wears a data colour.

Every string that reaches the SVG is escaped here; nothing a person typed is
ever placed into markup unescaped.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from html import escape
from typing import Final

from markupsafe import Markup

from app.reporting.document import EmotionBar, RiskColumn, RiskPoint

#: Print hues (screen tokens one step darker), validated against white.
RISK_INK: Final = {"High": "#E11D48", "Medium": "#D97706", "Low": "#059669"}
#: ``EMOTION_TOKENS`` in ``apps/web/src/lib/design/tokens.ts``, ADR-015's order.
EMOTION_INK: Final = {
    "Despair": "#7C3AED",
    "Anxiety": "#F59E0B",
    "Anger": "#EF4444",
    "Sadness": "#3B82F6",
    "Fear": "#D946EF",
    "Hope": "#10B981",
    "Neutral": "#71717A",
    "Joy": "#22D3EE",
}

_TEXT: Final = "#18181B"
_MUTED: Final = "#52525B"
_GRID: Final = "#E4E4E7"
_SURFACE: Final = "#FFFFFF"
_LINE: Final = "#A1A1AA"

_LEVELS: Final = ("High", "Medium", "Low")
#: Past this many messages the by-message markers are drawn smaller.
_DENSE_POINTS: Final = 40
#: A column's rounded cap needs at least its own radius of height.
_CAP_RADIUS: Final = 4.0
_FONT: Final = 'font-family="inherit" font-size="9"'


def _text(value: object) -> str:
    return escape(str(value), quote=True)


def _marker(level: str, x: float, y: float, *, uncertain: bool, size: float = 4.5) -> str:
    """A level's shape at (x, y): hollow when the rating was uncertain."""
    colour = RISK_INK[level]
    fill = _SURFACE if uncertain else colour
    stroke = (
        f'stroke="{colour}" stroke-width="1.6"'
        if uncertain
        else f'stroke="{_SURFACE}" stroke-width="1.5"'
    )
    if level == "High":
        r = size * 1.15
        points = f"{x:.1f},{y - r:.1f} {x + r:.1f},{y + r * 0.8:.1f} {x - r:.1f},{y + r * 0.8:.1f}"
        return f'<polygon points="{points}" fill="{fill}" {stroke} stroke-linejoin="round"/>'
    if level == "Medium":
        r = size * 1.1
        points = f"{x:.1f},{y - r:.1f} {x + r:.1f},{y:.1f} {x:.1f},{y + r:.1f} {x - r:.1f},{y:.1f}"
        return f'<polygon points="{points}" fill="{fill}" {stroke} stroke-linejoin="round"/>'
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{size:.1f}" fill="{fill}" {stroke}/>'


def _svg(width: float, height: float, body: str, label: str) -> Markup:
    return Markup(  # noqa: S704 - every interpolated string above went through _text
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="100%" role="img" aria-label="{_text(label)}" class="chart">{body}</svg>'
    )


# ------------------------------------------------------- risk by message --
def risk_by_message(points: Sequence[RiskPoint], *, label: str) -> Markup:
    """Each analysed message's level, in reading order, on a High/Medium/Low axis."""
    width, height = 640.0, 150.0
    left, right, top, bottom = 58.0, 14.0, 14.0, 30.0
    plot_w, plot_h = width - left - right, height - top - bottom
    band = plot_h / 3

    def y_of(level: str) -> float:
        return top + band * _LEVELS.index(level) + band / 2

    parts: list[str] = []
    for level in _LEVELS:
        y = y_of(level)
        parts.append(
            f'<line x1="{left:.1f}" x2="{width - right:.1f}" y1="{y:.1f}" y2="{y:.1f}" '
            f'stroke="{_GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 22:.1f}" y="{y + 3:.1f}" text-anchor="end" {_FONT} '
            f'fill="{_TEXT}">{level}</text>'
        )
        parts.append(_marker(level, left - 11, y, uncertain=False, size=3.4))

    if points:
        # Inset from the axis, so the first marker never touches the level labels.
        inset = 16.0
        span = plot_w - 2 * inset
        step = span / max(len(points) - 1, 1)
        xs = [
            left + inset + (index * step if len(points) > 1 else span / 2)
            for index in range(len(points))
        ]
        path = " ".join(
            f"{'M' if index == 0 else 'L'}{x:.1f},{y_of(point.level):.1f}"
            for index, (x, point) in enumerate(zip(xs, points, strict=True))
        )
        parts.append(
            f'<path d="{path}" fill="none" stroke="{_LINE}" stroke-width="1.5" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
        size = 4.5 if len(points) <= _DENSE_POINTS else 3.2
        parts.extend(
            _marker(point.level, x, y_of(point.level), uncertain=point.uncertain, size=size)
            for x, point in zip(xs, points, strict=True)
        )
        # Message numbers along the bottom: every one if they fit, else a few.
        every = max(1, math.ceil(len(points) / 16))
        for index, (x, point) in enumerate(zip(xs, points, strict=True)):
            if index % every and index != len(points) - 1:
                continue
            parts.append(
                f'<text x="{x:.1f}" y="{height - bottom + 14:.1f}" text-anchor="middle" '
                f'{_FONT} fill="{_MUTED}">{point.number}</text>'
            )
        parts.append(
            f'<text x="{left + plot_w / 2:.1f}" y="{height - 3:.1f}" text-anchor="middle" '
            f'{_FONT} fill="{_MUTED}">Message number</text>'
        )
    return _svg(width, height, "".join(parts), label)


# ------------------------------------------------------------- emotions --
def emotion_bars(bars: Sequence[EmotionBar], *, label: str) -> Markup:
    """One horizontal bar per emotion that occurred, named and counted."""
    row, gap = 14.0, 6.0
    left, right = 70.0, 40.0
    width = 640.0
    height = max(len(bars), 1) * (row + gap) + 4
    plot_w = width - left - right
    peak = max((bar.count for bar in bars), default=1) or 1
    parts: list[str] = []
    for index, bar in enumerate(bars):
        y = 2 + index * (row + gap)
        length = max(plot_w * bar.count / peak, 3.0)
        colour = EMOTION_INK.get(bar.emotion, _LINE)
        parts.append(
            f'<text x="{left - 8:.1f}" y="{y + row / 2 + 3:.1f}" text-anchor="end" {_FONT} '
            f'fill="{_TEXT}">{_text(bar.emotion)}</text>'
        )
        # Square at the baseline, a 4 px round at the data end.
        parts.append(
            f'<path d="M{left:.1f},{y:.1f} h{length - 4:.1f} a4,4 0 0 1 4,4 v{row - 8:.1f} '
            f'a4,4 0 0 1 -4,4 h{-(length - 4):.1f} z" fill="{colour}"/>'
        )
        parts.append(
            f'<text x="{left + length + 6:.1f}" y="{y + row / 2 + 3:.1f}" {_FONT} '
            f'fill="{_TEXT}">{bar.count:,}</text>'
        )
    return _svg(width, height, "".join(parts), label)


# ------------------------------------------------------ levels over time --
def _ticks(peak: int) -> list[int]:
    if peak <= 0:
        return [0]
    raw = peak / 4
    magnitude = 10 ** math.floor(math.log10(raw)) if raw >= 1 else 1
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
    step = max(int(step), 1)
    return list(range(0, peak + step, step))


def risk_columns(columns: Sequence[RiskColumn], *, label: str) -> Markup:
    """Messages rated High, Medium and Low in each period, stacked with High on top."""
    width, height = 640.0, 190.0
    left, right, top, bottom = 34.0, 8.0, 26.0, 26.0
    plot_w, plot_h = width - left - right, height - top - bottom
    totals = [c.high + c.medium + c.low for c in columns]
    ticks = _ticks(max(totals, default=0))
    scale_top = ticks[-1] or 1
    slot = plot_w / max(len(columns), 1)
    bar_w = min(24.0, slot * 0.7)

    parts: list[str] = [
        '<defs><pattern id="hatch-high" width="5" height="5" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)">'
        f'<rect width="5" height="5" fill="{RISK_INK["High"]}"/>'
        f'<line x1="0" y1="0" x2="0" y2="5" stroke="{_SURFACE}" stroke-width="1.6" '
        'stroke-opacity="0.55"/></pattern></defs>'
    ]
    fills = {"High": "url(#hatch-high)", "Medium": RISK_INK["Medium"], "Low": RISK_INK["Low"]}

    # Legend, above the plot: a swatch beside each word.
    x = left
    for level in _LEVELS:
        parts.append(
            f'<rect x="{x:.1f}" y="4" width="12" height="10" rx="2" fill="{fills[level]}"/>'
        )
        parts.append(f'<text x="{x + 16:.1f}" y="12.5" {_FONT} fill="{_TEXT}">{level}</text>')
        x += 16 + len(level) * 6 + 18

    for tick in ticks:
        y = top + plot_h - plot_h * tick / scale_top
        parts.append(
            f'<line x1="{left:.1f}" x2="{width - right:.1f}" y1="{y:.1f}" y2="{y:.1f}" '
            f'stroke="{_GRID}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 6:.1f}" y="{y + 3:.1f}" text-anchor="end" {_FONT} '
            f'fill="{_MUTED}">{tick:,}</text>'
        )

    every = max(1, math.ceil(len(columns) / 12))
    for index, column in enumerate(columns):
        cx = left + slot * index + slot / 2
        x0 = cx - bar_w / 2
        base = top + plot_h
        segments = [
            (n, level)
            for n, level in ((column.low, "Low"), (column.medium, "Medium"), (column.high, "High"))
            if n
        ]
        for position, (n, level) in enumerate(segments):
            h = plot_h * n / scale_top
            gap = 2.0 if position > 0 else 0.0
            y = base - h
            is_top = position == len(segments) - 1
            draw_h = max(h - gap, 0.8)
            if is_top and draw_h > _CAP_RADIUS:
                parts.append(
                    f'<path d="M{x0:.1f},{base - gap:.1f} v{-(draw_h - 4):.1f} a4,4 0 0 1 4,-4 '
                    f'h{bar_w - 8:.1f} a4,4 0 0 1 4,4 v{draw_h - 4:.1f} z" fill="{fills[level]}"/>'
                )
            else:
                parts.append(
                    f'<rect x="{x0:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{draw_h:.1f}" '
                    f'fill="{fills[level]}"/>'
                )
            base = y
        if index % every == 0:
            parts.append(
                f'<text x="{cx:.1f}" y="{height - bottom + 13:.1f}" text-anchor="middle" '
                f'{_FONT} fill="{_MUTED}">{_text(column.label)}</text>'
            )
    return _svg(width, height, "".join(parts), label)
