"""Runs report generations after the request that asked for them (ADR-067).

**The table is the queue.** A report is created ``PENDING`` and committed before
it is submitted here, so this runner holds nothing a crash could lose: a report
that was submitted and never finished is still ``PENDING`` or ``GENERATING`` in
the database, and the next process to start picks it up (``recover`` in the
report repository). A claim is one conditional ``UPDATE``, so a report submitted
twice — by two replicas recovering at once, say — is made once.

**Bounded.** At most ``REPORT_MAX_CONCURRENT`` generations run at a time in a
process; the rest wait for a slot. Each holds a Chromium page, so the bound is
memory as much as CPU.

**Not a task queue.** ADR-003's argument applies: the lifecycle is in the data,
so moving generation to a separate worker later changes the composition root
and no client. At capstone scale an in-process runner is the whole of what is
needed, and it adds no infrastructure (no broker on Raman's machine, none on
Render).
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable

from app.core.logging import get_logger

logger = get_logger(__name__)

Job = Callable[[uuid.UUID], Awaitable[None]]


class ReportRunner:
    def __init__(self, job: Job, *, concurrency: int) -> None:
        self._job = job
        self._concurrency = concurrency
        self._slots: asyncio.Semaphore | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def in_flight(self) -> int:
        return len(self._tasks)

    def submit(self, report_id: uuid.UUID) -> None:
        """Start generating ``report_id`` as soon as a slot is free. Never raises."""
        if self._slots is None:
            self._slots = asyncio.Semaphore(self._concurrency)
        task = asyncio.get_running_loop().create_task(
            self._run(report_id), name=f"report-{report_id}"
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, report_id: uuid.UUID) -> None:
        assert self._slots is not None
        async with self._slots:
            try:
                await self._job(report_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                # The job records its own failures on the report. Anything that
                # reaches here escaped that, and must not end the process.
                logger.exception("report_job_crashed", report_id=str(report_id))

    async def drain(self) -> None:
        """Wait until every submitted generation has finished (tests, shutdown)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def close(self, *, grace_seconds: float) -> None:
        """Let running generations finish for a moment, then cancel the rest.

        A cancelled generation puts its report back to PENDING on the way out,
        so the next start picks it up rather than waiting for it to go stale.
        """
        if not self._tasks:
            return
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(grace_seconds):
                await self.drain()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*list(self._tasks), return_exceptions=True)
