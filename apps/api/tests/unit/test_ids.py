"""UUIDv7 correctness (ADR-006)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.core.ids import uuid7, uuid7_timestamp


def test_version_and_variant_bits_are_rfc_compliant() -> None:
    value = uuid7()
    assert value.version == 7
    assert (value.int >> 62) & 0b11 == 0b10


def test_identifiers_are_unique() -> None:
    generated = {uuid7() for _ in range(10_000)}
    assert len(generated) == 10_000


def test_identifiers_are_monotonically_increasing() -> None:
    """Ordering by id must never disagree with insertion order."""
    values = [uuid7() for _ in range(5_000)]
    assert values == sorted(values)


def test_embedded_timestamp_is_current() -> None:
    before = datetime.now(UTC)
    value = uuid7()
    after = datetime.now(UTC)

    extracted = uuid7_timestamp(value)
    # The embedded timestamp is millisecond-truncated, so allow one tick of slack.
    assert before.timestamp() - 0.001 <= extracted.timestamp() <= after.timestamp() + 0.001


def test_timestamp_extraction_rejects_other_uuid_versions() -> None:
    with pytest.raises(ValueError, match="UUIDv4"):
        uuid7_timestamp(uuid4())


def test_string_ordering_matches_numeric_ordering() -> None:
    """Hex ordering must match integer ordering, or ORDER BY id::text lies."""
    values: list[UUID] = [uuid7() for _ in range(500)]
    assert [str(v) for v in values] == sorted(str(v) for v in values)
