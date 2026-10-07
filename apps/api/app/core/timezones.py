"""IANA time-zone names, as PostgreSQL will accept them (M6, ADR-055).

**Why this module exists.** A browser reports its zone by name, and some
browsers report a *legacy alias*: Chrome on Windows says ``Asia/Calcutta`` for
India, not ``Asia/Kolkata``. Python's ``zoneinfo`` accepts every alias. A
PostgreSQL built against a tz database without the ``backward`` links does not,
and refuses ``AT TIME ZONE 'Asia/Calcutta'`` with SQLSTATE 22023 — measured
against PostgreSQL 16 during M6, which refused 98 of the 599 names Python
accepts, and accepted all 341 canonical ones. A zone checked only by Python
would therefore pass validation and fail inside the statement.

So every name is resolved to its **canonical** zone here, before it reaches the
database, using the link table that ships with the ``tzdata`` package
(``tzdata.zi``). That makes the answer independent of how the database server
was packaged, and the same on Windows, on Linux and on Neon.

A name is accepted only if the tz database defines it as a zone or a link.
``Factory`` (a placeholder zone that means "no zone") is refused, and so is any
file name that is not a zone at all (``localtime``, ``posixrules``).
"""

from __future__ import annotations

import importlib.resources
from functools import lru_cache
from typing import Final

#: Defined by the tz database, and meaning "the zone has not been set".
_PLACEHOLDER_ZONES: Final[frozenset[str]] = frozenset({"Factory"})
_UTC: Final[str] = "UTC"


@lru_cache(maxsize=1)
def _table() -> tuple[frozenset[str], dict[str, str]]:
    """The canonical zones and the link map, read once from ``tzdata.zi``."""
    source = importlib.resources.files("tzdata").joinpath("zoneinfo/tzdata.zi").read_text()
    zones: set[str] = set()
    links: dict[str, str] = {}
    for line in source.splitlines():
        # "Z <name> ..." defines a zone; "L <target> <link>" defines an alias.
        if line.startswith("Z "):
            zones.add(line.split()[1])
        elif line.startswith("L "):
            _, target, link = line.split()[:3]
            links[link] = target
    return frozenset(zones - _PLACEHOLDER_ZONES), links


def canonical_zone(name: str) -> str | None:
    """The canonical IANA name for ``name``, or ``None`` if it is not a zone.

    Links are followed to the end, although the current database has no link
    to a link: a future release that adds one must not break this. ``UTC`` is
    the one link kept as written: it is the settings default people read, and
    PostgreSQL knows it without any tz database at all.
    """
    if name == _UTC:
        return _UTC
    zones, links = _table()
    seen: set[str] = set()
    current = name
    while current in links and current not in seen:
        seen.add(current)
        current = links[current]
    return current if current in zones else None
