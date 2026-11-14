"""How an analytics request's date range becomes instants and buckets (ADR-055).

Pure functions over the clock and the zone database, so every rule here is
unit-tested without a database: which zone applies, what a missing bound
means, how long a range may be, and which granularity a range gets by default.

**Days are drawn in the reader's zone.** The database stores instants in UTC,
and a turn sent at 02:00 in India belongs to the Indian calendar day, not to the
previous UTC one. The web app sends the browser's zone; an API client that
sends none gets the zone in the caller's settings.

**A range is local calendar days, both ends inclusive.** ``start`` is local
midnight at the beginning of the first day and ``end`` is local midnight after
the last, so a day in a zone that changes its clocks is 23 or 25 hours long, as
it is on the wall.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.enums import Granularity
from app.core.exceptions import ValidationFailedError
from app.core.timezones import canonical_zone

#: The range when neither end is given: the last thirty days, today included.
DEFAULT_RANGE_DAYS = 30

#: Up to a month of days is drawn day by day, up to half a year week by week,
#: and anything longer month by month — about 30, 26 and 24 points at the top
#: of each band, which is what a trend line stays readable at.
_DAILY_UP_TO_DAYS = 31
_WEEKLY_UP_TO_DAYS = 183


@dataclass(frozen=True, slots=True)
class RangeRequest:
    """What the caller asked for. Every field may be missing."""

    start_date: date | None = None
    end_date: date | None = None
    timezone: str | None = None
    granularity: Granularity | None = None


@dataclass(frozen=True, slots=True)
class ResolvedRange:
    start_date: date
    end_date: date
    timezone: str
    granularity: Granularity
    start: datetime
    end: datetime

    @property
    def days(self) -> int:
        return (self.end_date - self.start_date).days + 1


def resolve_zone(requested: str | None, fallback: str) -> str:
    """The zone to draw days in, by its canonical name: the requested one, else the caller's own.

    A legacy alias is answered with its canonical zone (``Asia/Calcutta`` →
    ``Asia/Kolkata``), because that is the name every PostgreSQL accepts
    (``app/core/timezones.py``). An unknown name is refused rather than
    replaced: a misspelt zone silently drawn as UTC would move every turn near
    midnight onto the wrong day, and the chart would look right.
    """
    name = requested if requested is not None else fallback
    canonical = canonical_zone(name)
    if canonical is None:
        raise ValidationFailedError(
            f"{name!r} is not a time zone this server knows.",
            code="INVALID_TIMEZONE",
            errors=[{"field": "query.tz", "message": "Use an IANA zone, e.g. Asia/Kolkata"}],
        )
    return canonical


def default_granularity(days: int) -> Granularity:
    if days <= _DAILY_UP_TO_DAYS:
        return Granularity.DAY
    if days <= _WEEKLY_UP_TO_DAYS:
        return Granularity.WEEK
    return Granularity.MONTH


def resolve_range(
    request: RangeRequest,
    *,
    fallback_zone: str,
    now: datetime,
    max_days: int,
) -> ResolvedRange:
    """Turn a request into local days, UTC instants and a granularity.

    A missing end is today; a missing start is thirty days before the end.
    ``now`` must be timezone-aware.
    """
    zone_name = resolve_zone(request.timezone, fallback_zone)
    zone = ZoneInfo(zone_name)
    today = now.astimezone(zone).date()

    end_date = request.end_date or (
        today if request.start_date is None or request.start_date <= today else request.start_date
    )
    start_date = request.start_date or end_date - timedelta(days=DEFAULT_RANGE_DAYS - 1)

    if end_date < start_date:
        raise ValidationFailedError(
            "The range ends before it starts.",
            code="INVALID_DATE_RANGE",
            errors=[{"field": "query.to", "message": "`to` must be on or after `from`"}],
        )
    days = (end_date - start_date).days + 1
    if days > max_days:
        raise ValidationFailedError(
            f"A range may cover at most {max_days} days; this one covers {days}.",
            code="DATE_RANGE_TOO_LONG",
            errors=[{"field": "query.from", "message": f"At most {max_days} days"}],
        )

    return ResolvedRange(
        start_date=start_date,
        end_date=end_date,
        timezone=zone_name,
        granularity=request.granularity or default_granularity(days),
        # In UTC, not in ``zone``: Python subtracts two datetimes that share a
        # tzinfo by wall clock, so a 23-hour day would measure 24 hours.
        start=datetime.combine(start_date, time.min, tzinfo=zone).astimezone(UTC),
        end=datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC),
    )


def local_days_to_instants(
    start_date: date | None, end_date: date | None, zone_name: str
) -> tuple[datetime | None, datetime | None]:
    """Local days, both inclusive, as UTC instants, the end exclusive (ADR-055).

    Either end may be missing. Search (M8) and the audit viewer (ADR-082) filter
    by it; moved here from ``search_service`` so both draw days one way.
    """
    if start_date is not None and end_date is not None and end_date < start_date:
        raise ValidationFailedError(
            "The range ends before it starts.",
            code="INVALID_DATE_RANGE",
            errors=[{"field": "query.to", "message": "`to` must be on or after `from`"}],
        )
    zone = ZoneInfo(zone_name)
    start = (
        datetime.combine(start_date, time.min, tzinfo=zone).astimezone(UTC)
        if start_date is not None
        else None
    )
    end = (
        datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
        if end_date is not None
        else None
    )
    return start, end
