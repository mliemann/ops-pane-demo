import io
import json
import unittest
from pathlib import Path

from opspane_demo.server import DemoHandler, make_server

STATIC = Path(__file__).resolve().parent.parent / "opspane_demo" / "static"


class FakeSocket:
    """Feeds one raw request to the handler and collects its reply, with no network involved.

    Real sockets on 127.0.0.1 are not reliable in tests: some desktop security tools proxy loopback HTTP and
    rewrite headers. The handler is exercised exactly as the server would call it, just over memory.
    """

    def __init__(self, raw: bytes):
        self.rfile = io.BytesIO(raw)
        self.out = bytearray()

    def makefile(self, mode, *args, **kwargs):
        return self.rfile

    def sendall(self, data):
        self.out += data

    def settimeout(self, *_):
        pass

    def setsockopt(self, *_):
        pass


class HandlerTests(unittest.TestCase):
    def request(self, method, path):
        crlf = chr(13) + chr(10)
        raw = f"{method} {path} HTTP/1.1{crlf}Host: 127.0.0.1{crlf}Connection: close{crlf}{crlf}"
        sock = FakeSocket(raw.encode())
        DemoHandler(sock, ("127.0.0.1", 0), None, seed=4242, nodes=8)
        head, _, body = bytes(sock.out).partition((crlf * 2).encode())
        lines = head.decode("iso-8859-1").split(crlf)
        status = int(lines[0].split()[1])
        headers = dict(line.split(": ", 1) for line in lines[1:])
        return status, headers, body

    def test_index_and_assets(self):
        for path, ctype in (
            ("/", "text/html"),
            ("/app.js", "text/javascript"),
            ("/data-source.js", "text/javascript"),
            ("/style.css", "text/css"),
        ):
            status, headers, body = self.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["Content-Type"].startswith(ctype))
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertTrue(body)

    def test_font(self):
        status, headers, body = self.request("GET", "/fonts/josefin-sans-latin-wght.woff2")
        self.assertEqual((status, headers["Content-Type"]), (200, "font/woff2"))
        self.assertTrue(body.startswith(b"wOF2"))
        self.assertIn("font-src 'self'", headers["Content-Security-Policy"])

    def test_served_page_has_the_intro(self):
        status, _, body = self.request("GET", "/")
        page = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn('aria-labelledby="intro-title"', page)
        self.assertIn("made-up machines that answers one question first: is anything wrong right now?", page)
        self.assertIn("Missing or old data is never shown as healthy.", page)
        self.assertIn("<h3>What you're looking at</h3>", page)

    def test_api_state(self):
        status, headers, body = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json")
        data = json.loads(body)
        self.assertTrue(data["demo"])
        self.assertEqual(len(data["nodes"]), 8)
        self.assertIn("overview", data)

    def test_no_path_reaches_the_file_system(self):
        for path in ("/../README.md", "/static/app.js", "/%2e%2e/server.py", "/server.py", "/app.js/..", "//etc"):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 404, path)

    def test_read_only(self):
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            status, _, _ = self.request(method, "/api/state")
            self.assertEqual(status, 405, method)

    def test_head(self):
        status, headers, body = self.request("HEAD", "/")
        self.assertEqual((status, body), (200, b""))
        self.assertGreater(int(headers["Content-Length"]), 0)


class ServerBindTests(unittest.TestCase):
    def test_binds_to_loopback_by_default(self):
        server = make_server(port=0)
        try:
            self.assertEqual(server.server_address[0], "127.0.0.1")
        finally:
            server.server_close()


class StaticSafetyTests(unittest.TestCase):
    def test_app_makes_no_requests_itself(self):
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        for call in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon"):
            self.assertNotIn(call, js)
        self.assertIn('fetch("api/state"', (STATIC / "source-api.js").read_text(encoding="utf-8"))

    def test_script_never_writes_html(self):
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(sink, js)

    def test_page_has_no_inline_script_or_style(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertNotIn("<style", html)
        self.assertNotIn("http://", html.replace("http://www.w3.org", ""))


if __name__ == "__main__":
    unittest.main()
