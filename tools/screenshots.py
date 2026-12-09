#!/usr/bin/env python3
"""Take the README screenshots of every screen, light and dark, with a headless browser.

Development only (needs Playwright: ``python -m pip install playwright``). It uses an installed Chrome or Edge when
there is one, else Playwright's own Chromium (``python -m playwright install chromium``).

No network is used: the browser's requests to http://demo.invalid/ are answered in process by the same handler the
server uses, so a local proxy or firewall can't change what is captured. The clock and seed are fixed, so the
pictures only change when the code does.

    python tools/screenshots.py            # writes docs/screenshots/*.png
"""

from __future__ import annotations

import argparse
import io
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from opspane_demo import server  # noqa: E402

BASE = "http://demo.invalid"
CLOCK = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
SCREENS = ("overview", "nodes", "jobs", "prs")


class _Socket:
    def __init__(self, raw: bytes):
        self.rfile = io.BytesIO(raw)
        self.out = bytearray()

    def makefile(self, *_args, **_kwargs):
        return self.rfile

    def sendall(self, data):
        self.out += data


def answer(method: str, path: str) -> tuple[int, dict, bytes]:
    crlf = "\r\n"
    sock = _Socket(f"{method} {path} HTTP/1.1{crlf}Host: demo.invalid{crlf}{crlf}".encode())
    server.DemoHandler(sock, ("127.0.0.1", 0), None, seed=4242, nodes=8)
    head, _, body = bytes(sock.out).partition((crlf * 2).encode())
    lines = head.decode("iso-8859-1").split(crlf)
    headers = dict(line.split(": ", 1) for line in lines[1:])
    return int(lines[0].split()[1]), headers, body


class _FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return CLOCK if tz else CLOCK.replace(tzinfo=None)


def launch(p):
    for channel in ("chrome", "msedge"):
        try:
            return p.chromium.launch(channel=channel)
        except Exception:  # noqa: BLE001, S112 - try the next browser
            continue
    return p.chromium.launch()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "screenshots"))
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=860)
    args = ap.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed: python -m pip install playwright", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    def route(r):
        path = "/" + r.request.url.split("/", 3)[3].split("#", 1)[0] if r.request.url.count("/") >= 3 else "/"
        status, headers, body = answer(r.request.method, path)
        r.fulfill(status=status, headers=headers, body=body)

    with mock.patch.object(server, "datetime", _FixedClock), sync_playwright() as p:
        browser = launch(p)
        for scheme in ("light", "dark"):
            ctx = browser.new_context(
                viewport={"width": args.width, "height": args.height},
                color_scheme=scheme,
                device_scale_factor=2,
                reduced_motion="reduce",
            )
            ctx.route(f"{BASE}/**", route)
            page = ctx.new_page()
            for screen in SCREENS:
                page.goto(f"{BASE}/#{screen}")
                page.wait_for_selector("body[data-ready='true']")
                page.evaluate("document.fonts.ready")
                target = out / f"{screen}-{scheme}.png"
                page.screenshot(path=str(target), full_page=True)
                print(f"wrote {target.relative_to(ROOT)}")
            ctx.close()
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
