"""Custom SQLAlchemy column types.

Where a PostgreSQL type has no exact Python equivalent, the mapping is made
explicit here rather than left for each model to annotate incorrectly.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Dialect
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.types import TypeDecorator


class InetString(TypeDecorator[str]):
    """A PostgreSQL ``INET`` column that reads and writes plain strings.

    The database type is the right one: it validates the value on write and
    supports network operators and indexes. But both drivers hydrate it as an
    ``ipaddress.IPv4Address``/``IPv6Address``, which every Pydantic schema then
    has to coerce, and which makes ``Mapped[str]`` on the model a lie.

    Converting once here keeps the storage type correct, the model annotation
    truthful, and the serialisation boundary free of per-field validators.
    """

    impl = INET
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> str | None:
        return None if value is None else str(value)

    def process_result_value(self, value: Any, dialect: Dialect) -> str | None:
        return None if value is None else str(value)
