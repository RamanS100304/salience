"""Simulated cost and unreliability, so the interface meets both before MentalBERT does.

A mock that answers instantly and never fails produces an interface whose
loading states have never been seen and whose error states have never been
rendered. ``AI_MOCK_LATENCY_MS`` and ``AI_MOCK_FAILURE_RATE`` exist to make both
visible during development (architecture §7.4).

Both are charged **once per analysis**, in the distress stage — the first stage,
and the one a real pipeline blocks on first. Spreading them across three stages
would make the configured numbers mean something other than what they say.

Failure is random, not seeded by the text. A real provider fails transiently —
a timeout, an exhausted GPU — and retrying the same message may well succeed.
A mock that always failed on the same sentence would teach the interface that a
retry is pointless, which is the wrong lesson. The *result*, when there is one,
stays deterministic.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable


class SimulatedProviderError(RuntimeError):
    """Raised when ``AI_MOCK_FAILURE_RATE`` decides this analysis fails."""


class MockRuntime:
    """Sleeps and fails on demand. One instance is shared by a provider bundle."""

    def __init__(
        self,
        *,
        latency_ms: int,
        failure_rate: float,
        rng: random.Random | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if latency_ms < 0:
            raise ValueError("latency_ms must not be negative")
        if not 0.0 <= failure_rate <= 1.0:
            raise ValueError("failure_rate must be between 0 and 1")
        self.latency_ms = latency_ms
        self.failure_rate = failure_rate
        self._rng = rng or random.Random()  # noqa: S311 - fault injection, not security
        self._sleep = sleep
        # ``random.Random`` is not documented as thread-safe, and analyses run on
        # worker threads. The lock makes the failure rate an exact property of
        # the stream rather than an approximate one.
        self._lock = threading.Lock()

    def simulate(self) -> None:
        """Spend the configured latency, then fail with the configured probability."""
        if self.latency_ms:
            self._sleep(self.latency_ms / 1000)
        if not self.failure_rate:
            return
        with self._lock:
            roll = self._rng.random()
        if roll < self.failure_rate:
            raise SimulatedProviderError(
                f"simulated provider failure (AI_MOCK_FAILURE_RATE={self.failure_rate})"
            )
