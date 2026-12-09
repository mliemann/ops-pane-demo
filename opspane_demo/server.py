"""A tiny read-only web server for the demo, standard library only.

It binds to 127.0.0.1 by default, answers GET and HEAD only, serves a fixed list of static files (no path from the
request ever reaches the file system) and one JSON endpoint built from the synthetic fleet.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import assess, fleet

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/data-source.js": ("source-api.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/fonts/josefin-sans-latin-wght.woff2": ("fonts/josefin-sans-latin-wght.woff2", "font/woff2"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "font-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class DemoHandler(BaseHTTPRequestHandler):
    server_version = "ops-pane-demo"
    sys_version = ""

    def __init__(self, *args, seed: int, nodes: int, **kwargs):
        self.seed = seed
        self.nodes = nodes
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):  # noqa: A002 - signature fixed by the base class
        pass  # quiet by default; nothing personal to log either way

    def _send(self, status: int, body: bytes, content_type: str, head: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _route(self, head: bool) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/state":
            now = datetime.now(timezone.utc)
            state = fleet.generate(seed=self.seed, nodes=self.nodes, now=now)
            body = json.dumps(assess.view(state, now), indent=2).encode()
            return self._send(HTTPStatus.OK, body, "application/json", head)
        if path in STATIC_FILES:
            name, ctype = STATIC_FILES[path]
            return self._send(HTTPStatus.OK, (STATIC_DIR / name).read_bytes(), ctype, head)
        self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain; charset=utf-8", head)

    def do_GET(self):  # noqa: N802 - name fixed by the base class
        self._route(head=False)

    def do_HEAD(self):  # noqa: N802
        self._route(head=True)

    def _refuse(self):
        self._send(HTTPStatus.METHOD_NOT_ALLOWED, b"read-only demo\n", "text/plain; charset=utf-8")

    do_POST = do_PUT = do_DELETE = do_PATCH = _refuse  # noqa: N815 - names fixed by the base class


def make_server(
    host: str = "127.0.0.1", port: int = 8765, seed: int = fleet.DEFAULT_SEED, nodes: int = fleet.DEFAULT_NODES
) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), partial(DemoHandler, seed=seed, nodes=nodes))
