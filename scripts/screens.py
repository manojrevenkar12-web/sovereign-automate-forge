"""Screenshots of the built dashboard for the README (reduced motion, so the hero is at its end state)."""

from __future__ import annotations

import http.server
import shutil
import socketserver
import threading
from functools import partial
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dashboard" / "dist"
OUT = ROOT / "docs" / "screens"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def main() -> None:
    with socketserver.TCPServer(("127.0.0.1", 0), partial(Quiet, directory=str(DIST))) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        OUT.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=shutil.which("google-chrome") or None, args=["--no-sandbox"])
            for name, size, full, scenario in [("overview", {"width": 1280, "height": 1100}, False, None),
                                               ("traces", {"width": 1280, "height": 1300}, False, "Injected: a note to the assistant"),
                                               ("phone", {"width": 390, "height": 844}, False, None)]:
                page = browser.new_page(viewport=size, device_scale_factor=2, reduced_motion="reduce")
                page.goto(f"http://127.0.0.1:{port}/index.html")
                page.wait_for_selector(".strips")
                if scenario:
                    page.get_by_role("radio", name=scenario).click()
                    page.locator("#traces").scroll_into_view_if_needed()
                    page.wait_for_timeout(400)
                    page.locator("#traces").screenshot(path=str(OUT / f"{name}.png"))
                else:
                    page.wait_for_timeout(600)
                    page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
            browser.close()
        httpd.shutdown()


if __name__ == "__main__":
    main()
