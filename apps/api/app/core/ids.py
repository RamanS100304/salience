"""UUIDv7 generation (ADR-006).

Every entity in Salience uses a time-ordered UUID as its primary key:

* **Non-enumerable.** Sequential integers in a URL leak how much data exists and
  invite trivial enumeration. For clinical-adjacent data that is unacceptable.
* **Index-friendly.** UUIDv4 is uniformly random, so every insert lands in a
  random leaf of the B-tree and the index fragments. UUIDv7 embeds a millisecond
  timestamp in its high bits, so inserts append — the write pattern of a bigserial
  with the opacity of a UUID.
* **Sortable.** ``ORDER BY id`` is chronological, which makes cursor pagination
  over creation order possible without an extra column.

Implemented here rather than pulled from a dependency: it is thirty lines, it has
no transitive dependencies, and RFC 9562 will not change.

Layout (RFC 9562 §5.7)::

    0                   1                   2                   3
    |unix_ts_ms (48 bits)                   |ver|counter (12)|var|random (62)|
"""

from __future__ import annotations

import secrets
import threading
import time
from datetime import UTC, datetime
from uuid import UUID

_VERSION = 0x7
_VARIANT = 0b10
_MAX_COUNTER = 0xFFF

_lock = threading.Lock()
_last_timestamp_ms = 0
_counter = 0


def uuid7() -> UUID:
    """Return a new time-ordered UUIDv7.

    Monotonic within a process: identifiers generated in the same millisecond are
    disambiguated by a 12-bit counter, so ordering by ``id`` never disagrees with
    insertion order even under a burst of writes.
    """
    global _last_timestamp_ms, _counter

    with _lock:
        timestamp_ms = time.time_ns() // 1_000_000

        if timestamp_ms == _last_timestamp_ms:
            _counter += 1
            if _counter > _MAX_COUNTER:
                # Counter exhausted inside one millisecond: borrow from the next.
                timestamp_ms = _last_timestamp_ms + 1
                _last_timestamp_ms = timestamp_ms
                _counter = 0
        elif timestamp_ms < _last_timestamp_ms:
            # Wall clock moved backwards (NTP correction). Never regress.
            timestamp_ms = _last_timestamp_ms
            _counter += 1
        else:
            _last_timestamp_ms = timestamp_ms
            # Seed low so a burst has room before rolling into the next ms.
            _counter = secrets.randbits(10)

        counter = _counter

    value = (timestamp_ms & 0xFFFF_FFFF_FFFF) << 80
    value |= _VERSION << 76
    value |= (counter & _MAX_COUNTER) << 64
    value |= _VARIANT << 62
    value |= secrets.randbits(62)

    return UUID(int=value)


def uuid7_timestamp(value: UUID) -> datetime:
    """Extract the creation instant embedded in a UUIDv7.

    Useful in migrations and analytics backfills where a ``created_at`` column is
    absent but ordering information is still needed.
    """
    if value.version != _VERSION:
        raise ValueError(f"{value} is a UUIDv{value.version}, not a UUIDv7")
    timestamp_ms = value.int >> 80
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC)
