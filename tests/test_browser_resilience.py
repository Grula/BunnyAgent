"""The browser tool on busy pages: a page that never finishes loading, an element under an overlay.

Both happened to researchers on Wowhead: navigations with wait_until="networkidle" timed out
after 30 s and returned nothing, and clicks on tabs covered by a cookie banner timed out.
These tests drive a real headless Chromium against a local server.
"""

from __future__ import annotations

import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bunnyagent.core.agent.tools import browser

pytestmark = pytest.mark.skipif(not browser.PLAYWRIGHT_AVAILABLE, reason="Playwright is not installed")

_PAGES = {
    # The image never arrives, so "load" never fires; the text is there at once.
    "/busy": b'<html><head><title>Busy</title></head><body><p>Drop chance 12.5%</p><img src="/hang.png"></body></html>',
    # A full-page overlay (like a cookie banner) covers the tab the agent wants.
    "/overlay": b"""<html><head><title>Tabs</title></head><body>
        <div id="tab" onclick="document.title='clicked'">Dropped by (3)</div>
        <div style="position:fixed;inset:0;background:rgba(0,0,0,.4)">Accept cookies?</div>
        </body></html>""",
}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (http.server's name)
        if self.path in ("/hang.png", "/never"):
            time.sleep(20)  # longer than any timeout in these tests
            return
        body = _PAGES.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body or b"not found")

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()


@pytest.fixture
async def manager(monkeypatch):
    monkeypatch.setattr(browser, "NAVIGATION_TIMEOUT_MS", 2000)
    monkeypatch.setattr(browser, "CLICK_TIMEOUT_MS", 1000)
    bm = browser.BrowserManager()
    try:
        await bm.ensure_started()
    except Exception as exc:  # no Chromium downloaded
        pytest.skip(f"Chromium is not available: {exc}")
    yield bm
    await bm.close()


async def test_a_page_that_never_finishes_loading_still_returns_its_content(server, manager):
    result = await manager.navigate(f"{server}/busy", wait_until="load")
    assert "Drop chance 12.5%" in result["content_preview"]
    assert result["title"] == "Busy"
    assert "did not reach 'load'" in result["note"]
    assert "domcontentloaded" in result["note"]
    assert "**Note:** The page did not reach 'load'" in browser._make_text_body(result)


async def test_a_page_that_loads_normally_has_no_note(server, manager):
    result = await manager.navigate(f"{server}/busy")  # domcontentloaded: the image doesn't matter
    assert result["note"] == ""
    assert "Drop chance" in result["content_preview"]


async def test_a_navigation_that_never_starts_is_still_an_error(server, manager):
    await manager.navigate(f"{server}/busy")
    with pytest.raises(browser.PlaywrightTimeoutError):
        await manager.navigate(f"{server}/never")


async def test_a_covered_element_is_clicked_from_javascript(server, manager):
    await manager.navigate(f"{server}/overlay")
    result = await manager.click(selector="", text="Dropped by (3)")
    assert result["note"] == browser.JS_CLICK_NOTE
    assert result["title"] == "clicked"


async def test_clicking_something_that_is_not_there_still_fails(server, manager):
    await manager.navigate(f"{server}/overlay")
    with pytest.raises(browser.PlaywrightTimeoutError):
        await manager.click(selector="", text="No such tab")
