"""Tests that require a real PostgreSQL.

The switch lives here so the guard and the fixtures cannot disagree: a module
that forgets to skip would otherwise fail with a connection error on a machine
that simply has no database, which is a confusing way to learn that these tests
are optional.
"""

from __future__ import annotations

import os

import pytest

#: CI sets this and points DATABASE_URL at a service container.
RUN_INTEGRATION = os.environ.get("SALIENCE_RUN_INTEGRATION") == "1"

#: Apply as ``pytestmark`` in every module in this package.
requires_database = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set SALIENCE_RUN_INTEGRATION=1 and point DATABASE_URL at a test database",
)
