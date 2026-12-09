import ipaddress
import json
import re
import unittest
from datetime import datetime, timezone

from opspane_demo import fleet

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
TEST_NET_1 = ipaddress.ip_network("192.0.2.0/24")


class FleetTests(unittest.TestCase):
    def test_same_seed_same_fleet(self):
        self.assertEqual(fleet.generate(7, now=NOW), fleet.generate(7, now=NOW))

    def test_different_seed_different_fleet(self):
        self.assertNotEqual(fleet.generate(7, now=NOW)["nodes"], fleet.generate(8, now=NOW)["nodes"])

    def test_default_seed_is_pinned(self):
        # Screenshots and the README describe this fleet; a change to the generator must be deliberate.
        state = fleet.generate(now=NOW)
        self.assertEqual(state["seed"], 4242)
        self.assertEqual([n["name"] for n in state["nodes"]], [f"demo-node-{i:02d}" for i in range(1, 9)])

    def test_hosts_are_fake_and_addresses_are_documentation_only(self):
        state = fleet.generate(now=NOW, nodes=40)
        for node in state["nodes"]:
            self.assertRegex(node["name"], r"^demo-node-\d{2}$")
            self.assertIn(ipaddress.ip_address(node["address"]), TEST_NET_1)

    def test_marked_as_demo_and_serialisable(self):
        state = fleet.generate(now=NOW)
        self.assertTrue(state["demo"])
        self.assertEqual(state["generated"], "2026-01-15T12:00:00Z")
        json.dumps(state)

    def test_every_state_is_shown(self):
        state = fleet.generate(now=NOW)
        jobs = {j["name"]: j for j in state["jobs"]}
        self.assertIsNotNone(jobs["mirror-sync"]["error"])
        self.assertLess(jobs["cert-renew"]["token_expires_days"], 14)
        self.assertTrue(any(pr["state"] == "needs_owner" for r in state["repos"] for pr in r["prs"]))
        self.assertIn("failed", [r["ci_main"] for r in state["repos"]])

    def test_bounds(self):
        for bad in (0, 100):
            with self.assertRaises(ValueError):
                fleet.generate(nodes=bad, now=NOW)
        with self.assertRaises(ValueError):
            fleet.demo_address(254)

    def test_no_text_looks_like_a_real_address(self):
        text = json.dumps(fleet.generate(now=NOW, nodes=99))
        for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
            self.assertIn(ipaddress.ip_address(ip), TEST_NET_1)


if __name__ == "__main__":
    unittest.main()
