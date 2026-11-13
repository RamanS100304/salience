"""HTML to PDF with headless Chromium (ADR-017, ADR-070). The only Playwright importer.

**Chromium runs on its own thread, with its own event loop.** Playwright drives
the browser as a subprocess, and on Windows asyncio can start subprocesses only
on the Proactor event loop. ``uvicorn --reload`` — how ``dev.ps1`` runs the API
— uses the Selector loop on Windows (``use_subprocess`` in uvicorn's config), so
a browser started on the server's loop fails there and nowhere else. The
renderer therefore owns a thread running a loop it chose itself (Proactor on
Windows, the default elsewhere), and the server awaits renders across it. The
browser is started once, on first use, and reused: a launch costs about a
second, a page a fraction of that.

**Each report gets a fresh browser context**, so nothing — cookies, cache,
storage — carries from one report to the next, and the context is the sandbox:

* **JavaScript is off.** A report is static HTML; message text is untrusted,
  and with scripting disabled even a markup bug that let text through unescaped
  could not run.
* **Every network request is aborted**, and the context is offline. The page is
  set from a string, its fonts are ``data:`` URIs, and it has nothing to fetch.
  A report that tried would be a bug, and it fails closed.

``render`` is bounded by the caller's timeout: cancelling the awaiting task
cancels the render on the browser's loop, and the context is closed either way.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import sys
import threading
from collections.abc import Coroutine
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol, TypeVar, runtime_checkable

from playwright.async_api import Browser, PdfMargins, Playwright, Route, async_playwright

from app.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

#: A4, with room for the running header and footer.
_MARGINS: Final[PdfMargins] = {"top": "18mm", "bottom": "22mm", "left": "16mm", "right": "16mm"}

#: A page object in a PDF: ``/Type /Page``, not ``/Pages``. Chromium (Skia)
#: writes every page as its own uncompressed object, which ``tests`` assert.
_PAGE: Final = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")


@dataclass(frozen=True, slots=True)
class RenderedPdf:
    data: bytes
    page_count: int


class RenderError(RuntimeError):
    """Chromium could not produce the PDF."""


@runtime_checkable
class PdfRenderer(Protocol):
    name: str

    async def render(self, html: str, *, header: str, footer: str, title: str) -> RenderedPdf: ...

    async def close(self) -> None: ...


def chromium_executable() -> str | None:
    """Where Playwright's Chromium is installed, or ``None`` if it is not.

    ``python -m playwright install chromium`` puts it there. The scripts ask
    through ``python -m app.reporting.check`` so that this module stays the only
    one that imports Playwright.
    """
    from playwright.sync_api import sync_playwright  # noqa: PLC0415 - only when asked

    try:
        with sync_playwright() as playwright:
            path = playwright.chromium.executable_path
    except Exception:
        return None
    return path if Path(path).exists() else None


def count_pages(pdf: bytes) -> int:
    return len(_PAGE.findall(pdf))


def new_event_loop() -> asyncio.AbstractEventLoop:
    """The renderer's own loop: Proactor on Windows, whatever the server uses.

    An explicit ``else``: mypy checks ``sys.platform`` for the machine it runs
    on, and on Windows a statement after the ``win32`` branch's ``return`` is
    unreachable (``warn_unreachable``). Both branches are platform-guarded, so
    mypy is clean on Linux and on Windows.
    """
    if sys.platform == "win32":  # pragma: no cover - exercised on Raman's machine
        return asyncio.ProactorEventLoop()
    else:
        return asyncio.new_event_loop()


async def _abort(route: Route) -> None:
    await route.abort("blockedbyclient")


class ChromiumRenderer:
    name = "chromium"

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._launching: asyncio.Lock | None = None

    # ------------------------------------------------------------ the thread --
    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._guard:
            if self._loop is not None:
                return self._loop
            loop = new_event_loop()
            ready = threading.Event()

            def run() -> None:
                asyncio.set_event_loop(loop)
                ready.set()
                loop.run_forever()
                # Stopped by ``close``: finish whatever Playwright left running
                # (its connection reader), so nothing is destroyed while pending.
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()

            thread = threading.Thread(target=run, name="salience-pdf-renderer", daemon=True)
            thread.start()
            ready.wait()
            self._loop, self._thread = loop, thread
            return loop

    async def _on_renderer_loop(self, coroutine: Coroutine[Any, Any, T]) -> T:
        future: Future[T] = asyncio.run_coroutine_threadsafe(coroutine, self._ensure_loop())
        return await asyncio.wrap_future(future)

    # ---------------------------------------------------- on the browser loop --
    async def _browser_ready(self) -> Browser:
        if self._launching is None:
            self._launching = asyncio.Lock()
        async with self._launching:
            if self._browser is None or not self._browser.is_connected():
                try:
                    if self._playwright is None:
                        self._playwright = await async_playwright().start()
                    self._browser = await self._playwright.chromium.launch(headless=True)
                except Exception:
                    # The driver may be what died. Forget it, so the next report
                    # starts a fresh one instead of failing on a dead one forever.
                    await self._shutdown()
                    raise
                logger.info("pdf_renderer_started", browser=self._browser.version)
            return self._browser

    async def _render(self, html: str, header: str, footer: str) -> RenderedPdf:
        browser = await self._browser_ready()
        context = await browser.new_context(java_script_enabled=False, offline=True)
        try:
            await context.route("**/*", _abort)
            page = await context.new_page()
            await page.set_content(html, wait_until="load")
            data = await page.pdf(
                format="A4",
                print_background=True,
                display_header_footer=True,
                header_template=header,
                footer_template=footer,
                margin=_MARGINS,
            )
        finally:
            with contextlib.suppress(Exception):
                await context.close()
        return RenderedPdf(data=data, page_count=count_pages(data))

    async def _shutdown(self) -> None:
        if self._browser is not None:
            with contextlib.suppress(Exception):
                await self._browser.close()
        if self._playwright is not None:
            with contextlib.suppress(Exception):
                await self._playwright.stop()
        self._browser = self._playwright = None

    # ------------------------------------------------------------- interface --
    async def render(self, html: str, *, header: str, footer: str, title: str) -> RenderedPdf:
        del title  # the document's <title> carries it into the PDF's metadata
        try:
            return await self._on_renderer_loop(self._render(html, header, footer))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise RenderError(f"{type(exc).__name__}: {exc}") from exc

    async def close(self) -> None:
        loop = self._loop
        if loop is None:
            return
        with contextlib.suppress(Exception):
            await self._on_renderer_loop(self._shutdown())
        loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            await asyncio.to_thread(self._thread.join, 5)
        with self._guard:
            self._loop = self._thread = None
