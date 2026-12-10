"""The static demo: expected files, no way to reach a server, only fake hosts and documentation addresses."""

import ipaddress
import json
import re
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_static  # noqa: E402
import privacy_scan  # noqa: E402

from opspane_demo import assess  # noqa: E402

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
TEST_NET_1 = ipaddress.ip_network("192.0.2.0/24")
TEXT = (".html", ".js", ".css", ".txt")
INTRO = (
    'A status board for <span data-fill="nodes">8</span> made-up machines that answers one question first: '
    "is anything wrong right now? Missing or old data is never shown as healthy."
)
PLAIN_HEADINGS = ("What you're looking at", "Why it matters", "What it solves")


class StaticBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.site = build_static.build(cls.tmp / "site", now=NOW)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def text(self, name):
        return (self.site / name).read_text(encoding="utf-8")

    def state(self):
        src = self.text("data-source.js")
        payload = src.split("Object.freeze(", 1)[1].rsplit(");\nwindow.opsPaneLive", 1)[0]
        return json.loads(payload)

    def test_expected_files(self):
        found = sorted(p.relative_to(self.site).as_posix() for p in self.site.rglob("*") if p.is_file())
        self.assertEqual(
            found,
            sorted(
                [
                    ".nojekyll",
                    "app.js",
                    "data-source.js",
                    "favicon.svg",
                    "fonts/OFL.txt",
                    "fonts/josefin-sans-latin-wght.woff2",
                    "index.html",
                    "style.css",
                ]
            ),
        )

    def test_intro_states_synthetic_data(self):
        index = self.text("index.html")
        self.assertIn('<section class="hero" aria-labelledby="intro-title">', index)
        self.assertIn("synthetic data</h2>", index)
        self.assertIn(INTRO, index)

    def test_plain_english_intro_and_glossary(self):
        index = self.text("index.html")
        for heading in PLAIN_HEADINGS:
            self.assertIn(f"<h3>{heading}</h3>", index)
        self.assertIn("It shows the method, not real company or customer figures.", index)
        self.assertIn('<h2 id="glossary-title">What the numbers mean</h2>', index)
        self.assertLess(index.index("What you're looking at"), index.index('id="screen"'))

    def test_glossary_numbers_match_the_rules(self):
        glossary = self.text("index.html").split('id="glossary-title"', 1)[1]
        for phrase in (
            f"Under {assess.DISK_FLOOR:g}% free is a warning. Under {assess.DISK_PAUSE:g}% is critical",
            f"{assess.SWAP_FLAG_GB:g} GB or more is a warning, over {assess.SWAP_STOP_GB:g} GB is critical",
            f"no report for more than {assess.NODE_STALE_MIN} minutes is stale",
            f"more than {assess.FILE_STALE_MIN // 60} hours old",
            "more than twice its normal gap",
            f"expires in less than {assess.TOKEN_WARN_DAYS} days",
        ):
            self.assertIn(phrase, glossary)

    def test_no_long_dashes_in_page_text(self):
        for name in ("index.html", "app.js"):
            self.assertNotIn("\u2014", self.text(name), name)  # no em dash

    def test_readme_key_result_matches_the_demo_fleet(self):
        o = self.state()["overview"]
        counts = (o["nodes_needing_a_look"], o["nodes_total"], o["jobs_late_or_failed"])
        self.assertEqual(counts + (o["prs_needing_owner"], o["ci_failing"]), (4, 8, 2, 1, 1))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("flags 4 of 8 machines, 2 late or failed jobs, 1 code change waiting", " ".join(readme.split()))

    def test_paths_are_relative(self):
        index = self.text("index.html")
        self.assertIsNone(re.search(r'(?:href|src)="/', index))
        self.assertNotIn('url("/', self.text("style.css"))

    def test_policy_blocks_every_connection(self):
        index = self.text("index.html")
        self.assertIn('http-equiv="Content-Security-Policy"', index)
        self.assertIn("connect-src 'none'", index)
        self.assertIn("default-src 'none'", index)
        self.assertLess(index.index("Content-Security-Policy"), index.index("<script"))

    def test_no_request_code_or_remote_address(self):
        for path in self.site.rglob("*"):
            if path.suffix not in TEXT or path.name == "OFL.txt":  # the font licence names its home page
                continue
            body = path.read_text(encoding="utf-8")
            for needle in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "http://", "https://"):
                self.assertNotIn(needle, body, f"{path.name}: {needle}")

    def test_data_is_baked_in_and_synthetic(self):
        state = self.state()
        self.assertTrue(state["demo"])
        self.assertEqual(state["seed"], 4242)
        self.assertEqual(state["generated"], "2026-01-15T12:00:00Z")
        self.assertEqual(len(state["nodes"]), 8)
        for node in state["nodes"]:
            self.assertRegex(node["name"], r"^demo-node-\d{2}$")
            self.assertIn(ipaddress.ip_address(node["address"]), TEST_NET_1)
        blob = self.text("data-source.js")
        for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", blob):
            self.assertIn(ipaddress.ip_address(ip), TEST_NET_1)

    def test_passes_the_privacy_scan(self):
        tp = privacy_scan.terms_path()
        terms = privacy_scan.load_terms(tp) if tp.is_file() else []  # with the owner's list where it exists
        allow = privacy_scan.load_allow(ROOT)
        for path in self.site.rglob("*"):
            if path.suffix in TEXT:
                found = privacy_scan.scan_text(path.name, path.read_text(encoding="utf-8"), terms, allow)
                self.assertEqual(found, [], path.name)

    def test_refuses_to_clear_a_folder_it_did_not_build(self):
        other = self.tmp / "other"
        other.mkdir()
        (other / "keep.txt").write_text("mine\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            build_static.build(other, now=NOW)
        self.assertTrue((other / "keep.txt").is_file())

    def test_rebuild_replaces_the_previous_output(self):
        out = build_static.build(self.tmp / "again", now=NOW)
        (out / "stale.txt").write_text("old\n", encoding="utf-8")
        build_static.build(out, now=NOW)
        self.assertFalse((out / "stale.txt").exists())


if __name__ == "__main__":
    unittest.main()
