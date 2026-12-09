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
        self.assertLess(jobs["cert-renew"]["expires_days"], 14)
        self.assertTrue(any(pr["state"] == "needs_owner" for r in state["repos"] for pr in r["prs"]))
        self.assertIn("failed", [r["ci_main"] for r in state["repos"]])

    def test_numbers_fit_the_hardware(self):
        state = fleet.generate(now=NOW, nodes=40)
        pinned = {"demo-node-02"}  # the runner pinned to thrash
        for node in state["nodes"]:
            os_name, cores, ram, disk = fleet.HARDWARE[node["role"]]
            self.assertEqual(
                (node["os"], node["cpu_cores"], node["ram_gb"], node["disk_total_gb"]), (os_name, cores, ram, disk)
            )
            self.assertTrue(0 <= node["cpu_pct"] <= 100)
            self.assertTrue(0 < node["disk_free_pct"] < 100)
            if node["name"] not in pinned:
                self.assertLessEqual(node["swap_written_today_gb"], 0.4 * ram, node["name"])
                self.assertIn(node["memory_pressure"], ("normal", "warning"))
            self.assertNotIn(node["name"], node["activity"])  # nothing replicates to itself

    def test_jobs_run_on_reporting_hosts_of_the_right_role(self):
        state = fleet.generate(now=NOW)
        nodes = {n["name"]: n for n in state["nodes"]}
        roles = {name: role for name, _, role, _ in fleet.JOBS}
        for job in state["jobs"]:
            self.assertIn(job["host"], nodes)
            self.assertEqual(nodes[job["host"]]["role"], roles[job["name"]])
            self.assertLessEqual(nodes[job["host"]]["age_min"], 30)

    def test_pull_requests_read_like_a_real_history(self):
        for repo in fleet.generate(now=NOW, seed=11)["repos"]:
            prs = repo["prs"]
            self.assertEqual(len({p["title"] for p in prs}), len(prs))  # no duplicate titles
            numbers = [p["number"] for p in prs]
            ages = [p["age_hours"] for p in prs]
            self.assertEqual(numbers, sorted(numbers))
            self.assertEqual(ages, sorted(ages, reverse=True))  # newer PRs, higher numbers
            for p in prs:
                self.assertIn(p["title"], fleet.PR_TITLES[repo["name"]])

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
