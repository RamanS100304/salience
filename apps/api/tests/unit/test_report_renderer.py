"""The PDF renderer (ADR-017, ADR-070), against the real Chromium.

These start a browser. They are skipped, with the reason shown, when Playwright's
Chromium is not installed — unless ``SALIENCE_REQUIRE_CHROMIUM=1``, which CI sets
so a missing browser fails the build instead of passing it silently.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app.reporting import renderer as renderer_module
from app.reporting.renderer import ChromiumRenderer, RenderError, count_pages, new_event_loop


def _chromium_installed() -> bool:
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    try:
        with sync_playwright() as playwright:
            return Path(playwright.chromium.executable_path).exists()
    except Exception:
        return False


REQUIRED = os.environ.get("SALIENCE_REQUIRE_CHROMIUM") == "1"
requires_chromium = pytest.mark.skipif(
    not REQUIRED and not _chromium_installed(),
    reason="Playwright's Chromium is not installed: python -m playwright install chromium",
)


# ------------------------------------------------------------ no browser --
def test_pages_are_counted_from_page_objects_not_the_page_tree() -> None:
    pdf = b"<< /Type /Pages /Count 2 >> << /Type /Page >> << /Type/Page/Parent 1 0 R >>"
    assert count_pages(pdf) == 2


def test_on_windows_the_renderer_asks_for_the_proactor_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``uvicorn --reload`` runs the Selector loop on Windows, which cannot start
    a browser. The renderer's own loop must be the Proactor one there."""

    class Proactor:
        pass

    monkeypatch.setattr(renderer_module.sys, "platform", "win32")
    monkeypatch.setattr(renderer_module.asyncio, "ProactorEventLoop", Proactor, raising=False)
    assert isinstance(new_event_loop(), Proactor)


@pytest.mark.skipif(sys.platform != "win32", reason="the Proactor loop exists on Windows only")
def test_on_windows_it_is_the_real_proactor_loop() -> None:
    loop = new_event_loop()
    try:
        if sys.platform == "win32":  # repeated so a type checker reads the Windows names
            assert isinstance(loop, asyncio.ProactorEventLoop)
    finally:
        loop.close()


@pytest.mark.skipif(sys.platform == "win32", reason="on Windows the loop is the Proactor one")
def test_elsewhere_it_is_an_ordinary_loop() -> None:
    loop = new_event_loop()
    try:
        assert isinstance(loop, asyncio.AbstractEventLoop)
    finally:
        loop.close()


# --------------------------------------------------------------- browser --
@pytest.fixture
async def renderer() -> AsyncIterator[ChromiumRenderer]:
    instance = ChromiumRenderer()
    try:
        yield instance
    finally:
        await instance.close()


@pytest.fixture
def server() -> Iterator[tuple[str, list[str]]]:
    """A local web server that records every request it is sent."""
    hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"body{background:red}")

        def log_message(self, *args: object) -> None:
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", hits
    finally:
        httpd.shutdown()


HEADER = "<div style='font-size:7pt'>header</div>"
FOOTER = (
    "<div style='font-size:7pt'>"
    "<span class='pageNumber'></span>/<span class='totalPages'></span></div>"
)


@requires_chromium
async def test_html_becomes_a_pdf_with_its_pages_counted(renderer: ChromiumRenderer) -> None:
    html = (
        "<html><body>"
        + "".join(f"<p style='break-after:page'>page {n}</p>" for n in range(3))
        + "</body></html>"
    )
    pdf = await renderer.render(html, header=HEADER, footer=FOOTER, title="t")
    assert pdf.data.startswith(b"%PDF-")
    assert pdf.page_count == 3


@requires_chromium
async def test_scripts_do_not_run(renderer: ChromiumRenderer) -> None:
    """If the script ran, the one page would become five.

    Measured by pages, not by searching the PDF for a word: text in a PDF is
    glyph-encoded and compressed, so a search for the script's word could never
    succeed, and a check that cannot fail proves nothing (START-HERE §6).
    """
    html = (
        "<html><body><p>one page</p><script>"
        "document.body.innerHTML = '<p style=\"break-after:page\">x</p>'.repeat(5);"
        "</script></body></html>"
    )
    pdf = await renderer.render(html, header=HEADER, footer=FOOTER, title="t")
    assert pdf.page_count == 1


@requires_chromium
async def test_the_page_cannot_reach_the_network(
    renderer: ChromiumRenderer, server: tuple[str, list[str]]
) -> None:
    url, hits = server
    html = (
        f"<html><head><link rel='stylesheet' href='{url}/style.css'></head>"
        f"<body><img src='{url}/pixel.png'><iframe src='{url}/frame'></iframe>"
        f"<p style='background:url({url}/bg.png)'>x</p></body></html>"
    )
    pdf = await renderer.render(html, header=HEADER, footer=FOOTER, title="t")
    assert pdf.data.startswith(b"%PDF-")
    assert hits == []


@requires_chromium
async def test_it_renders_from_a_server_running_the_selector_loop() -> None:
    """The situation ``dev.ps1`` creates on Windows, reproduced on this platform:
    the caller's loop is a SelectorEventLoop, and the browser runs on another."""

    async def run() -> tuple[bytes, bool]:
        instance = ChromiumRenderer()
        try:
            pdf = await instance.render("<p>x</p>", header=HEADER, footer=FOOTER, title="t")
            other_thread = (
                instance._thread is not None and instance._thread is not threading.current_thread()
            )
            return pdf.data, other_thread
        finally:
            await instance.close()

    def in_selector_loop() -> tuple[bytes, bool]:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            return runner.run(run())

    data, other_thread = await asyncio.to_thread(in_selector_loop)
    assert data.startswith(b"%PDF-")
    assert other_thread


@requires_chromium
async def test_a_render_is_cancelled_with_its_caller(renderer: ChromiumRenderer) -> None:
    huge = "<html><body>" + "<p>line</p>" * 200_000 + "</body></html>"
    task = asyncio.create_task(renderer.render(huge, header=HEADER, footer=FOOTER, title="t"))
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # The browser is still usable afterwards.
    pdf = await renderer.render("<p>after</p>", header=HEADER, footer=FOOTER, title="t")
    assert pdf.data.startswith(b"%PDF-")


class _DeadDriver:
    """A Playwright driver whose connection is gone: every launch fails."""

    class chromium:  # noqa: N801 - mirrors ``Playwright.chromium``
        @staticmethod
        async def launch(**_: object) -> None:
            raise ConnectionError("Connection closed while reading from the driver")

    async def stop(self) -> None:
        raise ConnectionError("already gone")


@requires_chromium
async def test_a_dead_driver_is_replaced_on_the_next_report(renderer: ChromiumRenderer) -> None:
    """One failed launch must not fail every report until the API restarts."""
    renderer._ensure_loop()
    renderer._playwright = _DeadDriver()  # type: ignore[assignment]
    with pytest.raises(RenderError):
        await renderer.render("<p>x</p>", header=HEADER, footer=FOOTER, title="t")
    pdf = await renderer.render("<p>again</p>", header=HEADER, footer=FOOTER, title="t")
    assert pdf.data.startswith(b"%PDF-")
