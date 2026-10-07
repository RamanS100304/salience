"""How a request's range becomes days, instants and buckets (ADR-055)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.enums import Granularity
from app.core.exceptions import ValidationFailedError
from app.core.timezones import canonical_zone
from app.services.analytics_range import (
    DEFAULT_RANGE_DAYS,
    RangeRequest,
    ResolvedRange,
    default_granularity,
    resolve_range,
    resolve_zone,
)

#: 19:00 UTC on 6 October is 00:30 on 7 October in India.
NOW = datetime(2026, 10, 6, 19, 0, tzinfo=UTC)


def resolve(request: RangeRequest, *, fallback: str = "UTC", max_days: int = 731) -> ResolvedRange:
    return resolve_range(request, fallback_zone=fallback, now=NOW, max_days=max_days)


class TestTheZone:
    def test_the_requested_zone_wins(self) -> None:
        assert resolve_zone("Asia/Kolkata", "UTC") == "Asia/Kolkata"

    def test_without_one_the_callers_own_applies(self) -> None:
        assert resolve_zone(None, "Europe/London") == "Europe/London"

    @pytest.mark.parametrize(
        "name",
        [
            "Mars/Base",
            "",
            "../../etc/passwd",
            "Asia/Kolkata ",
            "UTC+5",
            # Files in a zoneinfo directory that are not zones.
            "localtime",
            "posixrules",
            # A zone the tz database defines to mean "not set".
            "Factory",
        ],
    )
    def test_an_unknown_zone_is_refused_not_replaced(self, name: str) -> None:
        with pytest.raises(ValidationFailedError) as caught:
            resolve_zone(name, "UTC")
        assert caught.value.code == "INVALID_TIMEZONE"
        assert caught.value.errors[0]["field"] == "query.tz"

    @pytest.mark.parametrize(
        ("alias", "canonical"),
        [
            # Chrome on Windows reports India by its legacy name, which a
            # PostgreSQL without the tz "backward" links refuses (ADR-055).
            ("Asia/Calcutta", "Asia/Kolkata"),
            ("Europe/Kiev", "Europe/Kyiv"),
            ("US/Eastern", "America/New_York"),
            ("Universal", "Etc/UTC"),
        ],
    )
    def test_a_legacy_alias_becomes_its_canonical_zone(self, alias: str, canonical: str) -> None:
        assert resolve_zone(alias, "UTC") == canonical

    def test_the_callers_own_zone_is_canonicalised_too(self) -> None:
        assert resolve_zone(None, "Asia/Calcutta") == "Asia/Kolkata"

    def test_utc_is_kept_as_written(self) -> None:
        # It is a link to Etc/UTC, but it is the settings default people read,
        # and every PostgreSQL knows it.
        assert canonical_zone("UTC") == "UTC"


class TestTheDays:
    def test_the_default_is_thirty_days_ending_today_in_the_zone(self) -> None:
        resolved = resolve(RangeRequest(timezone="Asia/Kolkata"))

        assert resolved.end_date == date(2026, 10, 7)  # already the 7th in India
        assert resolved.start_date == date(2026, 10, 7) - timedelta(days=DEFAULT_RANGE_DAYS - 1)
        assert resolved.days == DEFAULT_RANGE_DAYS

    def test_in_utc_today_is_still_the_sixth(self) -> None:
        assert resolve(RangeRequest()).end_date == date(2026, 10, 6)

    def test_instants_are_local_midnights_in_utc_end_exclusive(self) -> None:
        resolved = resolve(
            RangeRequest(
                start_date=date(2026, 9, 1), end_date=date(2026, 9, 30), timezone="Asia/Kolkata"
            )
        )

        assert resolved.start == datetime(2026, 8, 31, 18, 30, tzinfo=UTC)
        assert resolved.end == datetime(2026, 9, 30, 18, 30, tzinfo=UTC)

    def test_a_day_the_clocks_change_is_23_hours_long(self) -> None:
        # 8 March 2026: the US springs forward.
        resolved = resolve(
            RangeRequest(
                start_date=date(2026, 3, 8),
                end_date=date(2026, 3, 8),
                timezone="America/New_York",
            )
        )

        assert resolved.start.astimezone(UTC) == datetime(2026, 3, 8, 5, 0, tzinfo=UTC)
        assert resolved.end - resolved.start == timedelta(hours=23)

    def test_a_start_alone_runs_to_today(self) -> None:
        resolved = resolve(RangeRequest(start_date=date(2026, 9, 1)))
        assert (resolved.start_date, resolved.end_date) == (date(2026, 9, 1), date(2026, 10, 6))

    def test_an_end_alone_covers_the_thirty_days_before_it(self) -> None:
        resolved = resolve(RangeRequest(end_date=date(2026, 1, 31)))
        assert (resolved.start_date, resolved.end_date) == (date(2026, 1, 2), date(2026, 1, 31))

    def test_a_start_in_the_future_is_a_one_day_range_not_an_error(self) -> None:
        resolved = resolve(RangeRequest(start_date=date(2027, 1, 1)))
        assert (resolved.start_date, resolved.end_date, resolved.days) == (
            date(2027, 1, 1),
            date(2027, 1, 1),
            1,
        )

    def test_a_range_that_ends_before_it_starts_is_refused(self) -> None:
        with pytest.raises(ValidationFailedError) as caught:
            resolve(RangeRequest(start_date=date(2026, 9, 10), end_date=date(2026, 9, 1)))
        assert caught.value.code == "INVALID_DATE_RANGE"
        assert caught.value.errors[0]["field"] == "query.to"

    def test_the_longest_range_is_allowed_and_one_more_day_is_not(self) -> None:
        end = date(2026, 9, 30)
        assert resolve(RangeRequest(start_date=end - timedelta(days=9), end_date=end), max_days=10)
        with pytest.raises(ValidationFailedError) as caught:
            resolve(RangeRequest(start_date=end - timedelta(days=10), end_date=end), max_days=10)
        assert caught.value.code == "DATE_RANGE_TOO_LONG"
        assert "at most 10 days" in str(caught.value)


class TestTheBuckets:
    @pytest.mark.parametrize(
        ("days", "expected"),
        [
            (1, Granularity.DAY),
            (31, Granularity.DAY),
            (32, Granularity.WEEK),
            (183, Granularity.WEEK),
            (184, Granularity.MONTH),
            (731, Granularity.MONTH),
        ],
    )
    def test_the_default_follows_the_length(self, days: int, expected: Granularity) -> None:
        assert default_granularity(days) is expected

    def test_an_explicit_granularity_wins(self) -> None:
        assert resolve(RangeRequest(granularity=Granularity.MONTH)).granularity is Granularity.MONTH
