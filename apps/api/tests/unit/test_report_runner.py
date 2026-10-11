"""The report runner (ADR-067): bounded, never fatal, and drained or cancelled on shutdown."""

from __future__ import annotations

import asyncio
import uuid

from app.reporting.runner import ReportRunner


async def test_no_more_than_the_bound_run_at_once() -> None:
    running = 0
    peak = 0
    release = asyncio.Event()

    async def job(_: uuid.UUID) -> None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await release.wait()
        running -= 1

    runner = ReportRunner(job, concurrency=2)
    for _ in range(5):
        runner.submit(uuid.uuid4())
    await asyncio.sleep(0.05)
    assert (running, runner.in_flight) == (2, 5)
    release.set()
    await runner.drain()
    assert (peak, runner.in_flight) == (2, 0)


async def test_a_job_that_raises_does_not_escape_the_runner() -> None:
    finished: list[str] = []

    async def job(report_id: uuid.UUID) -> None:
        if report_id.int % 2:
            raise RuntimeError("boom")
        finished.append("ok")

    runner = ReportRunner(job, concurrency=1)
    runner.submit(uuid.UUID(int=1))
    runner.submit(uuid.UUID(int=2))
    await runner.drain()
    assert finished == ["ok"]


async def test_close_waits_for_the_grace_then_cancels_the_rest() -> None:
    cancelled: list[uuid.UUID] = []

    async def job(report_id: uuid.UUID) -> None:
        try:
            await asyncio.sleep(0.01 if report_id.int == 1 else 60)
        except asyncio.CancelledError:
            cancelled.append(report_id)
            raise

    runner = ReportRunner(job, concurrency=4)
    runner.submit(uuid.UUID(int=1))
    runner.submit(uuid.UUID(int=2))
    await runner.close(grace_seconds=0.2)
    assert cancelled == [uuid.UUID(int=2)]
    assert runner.in_flight == 0
