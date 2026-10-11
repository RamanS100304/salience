"""How a report writes dates, times, durations and counts.

**Every instant is drawn in the report's zone** (ADR-065), the one the reader's
pages were drawn in when they asked for it, and the cover names it. Nothing here
formats a ``datetime`` without one.

**The same conventions as the web app** (``lib/format.ts``): British English,
day before month, a 24-hour clock, and the month abbreviations ICU uses for
``en-GB`` — so September is "Sept", as it is on screen. Written out here rather
than taken from the process locale, which differs between Raman's Windows
machine, the workspace and Render.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

_MONTHS: Final = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sept",
    "Oct",
    "Nov",
    "Dec",
)
_WEEKDAYS: Final = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

#: The range separator the web app prints ("8 Sept \u2013 7 Oct 2026").
_EN_DASH: Final = "\u2013"

_SECONDS_PER_MINUTE: Final = 60
_MINUTES_PER_HOUR: Final = 60


def local(instant: datetime, zone: str) -> datetime:
    if instant.tzinfo is None:
        raise ValueError("a report never formats a naive datetime")
    return instant.astimezone(ZoneInfo(zone))


def day(value: date) -> str:
    """``21 Aug 2026``."""
    return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"


def day_with_weekday(value: date) -> str:
    """``Fri 21 Aug 2026``."""
    return f"{_WEEKDAYS[value.weekday()]} {day(value)}"


def clock(instant: datetime, zone: str) -> str:
    """``22:40``."""
    return f"{local(instant, zone):%H:%M}"


def moment(instant: datetime, zone: str) -> str:
    """``Fri 21 Aug 2026, 22:40``."""
    at = local(instant, zone)
    return f"{day_with_weekday(at.date())}, {at:%H:%M}"


def day_range(first: date, last: date) -> str:
    """``8 Sept - 7 Oct 2026`` (with an en dash), or one day when both are the same."""
    if first == last:
        return day(first)
    if first.year == last.year:
        return f"{first.day} {_MONTHS[first.month - 1]} {_EN_DASH} {day(last)}"
    return f"{day(first)} {_EN_DASH} {day(last)}"


def zone_label(zone: str, at: datetime) -> str:
    """``Asia/Kolkata (UTC+05:30)``, the offset in force at ``at``."""
    offset = local(at, zone).utcoffset()
    seconds = int(offset.total_seconds()) if offset is not None else 0
    sign = "+" if seconds >= 0 else "-"
    hours, minutes = divmod(abs(seconds) // _SECONDS_PER_MINUTE, _MINUTES_PER_HOUR)
    return f"{zone} (UTC{sign}{hours:02d}:{minutes:02d})"


def duration(seconds: int | None) -> str | None:
    """``20 min``, ``1 h 05 min``, ``under a minute``; ``None`` when unknown."""
    if seconds is None:
        return None
    if seconds < _SECONDS_PER_MINUTE:
        return "under a minute"
    minutes = seconds // _SECONDS_PER_MINUTE
    hours, minutes = divmod(minutes, _MINUTES_PER_HOUR)
    if hours == 0:
        return f"{minutes} min"
    return f"{hours} h {minutes:02d} min"


def count(value: int, singular: str, plural: str | None = None) -> str:
    """``1 message``, ``3 messages``."""
    noun = singular if value == 1 else (plural or f"{singular}s")
    return f"{value:,} {noun}"
