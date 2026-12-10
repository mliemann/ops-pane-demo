import unittest
from datetime import datetime, timedelta, timezone

from opspane_demo import assess, fleet

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


def node(**kw):
    base = {
        "name": "demo-node-01",
        "disk_free_pct": 50.0,
        "memory_pressure": "normal",
        "swap_written_today_gb": 1.0,
        "age_min": 1,
        "activity": "Idle",
    }
    base.update(kw)
    return base


class LimitTests(unittest.TestCase):
    def test_disk(self):
        self.assertEqual(assess.disk_level(15.0), assess.OK)
        self.assertEqual(assess.disk_level(14.9), assess.WARNING)
        self.assertEqual(assess.disk_level(10.0), assess.WARNING)
        self.assertEqual(assess.disk_level(9.9), assess.CRITICAL)
        self.assertEqual(assess.disk_level(None), assess.UNKNOWN)
        self.assertIn("pause heavy work", assess.disk_text(5))

    def test_swap(self):
        self.assertEqual(assess.swap_level(49.9), assess.OK)
        self.assertEqual(assess.swap_level(50), assess.WARNING)
        self.assertEqual(assess.swap_level(100), assess.WARNING)
        self.assertEqual(assess.swap_level(100.1), assess.CRITICAL)

    def test_worst(self):
        self.assertEqual(assess.worst(assess.OK, assess.UNKNOWN), assess.UNKNOWN)
        self.assertEqual(assess.worst(assess.WARNING, assess.CRITICAL, assess.OK), assess.CRITICAL)


class NodeTests(unittest.TestCase):
    def test_healthy(self):
        n = assess.assess_node(node(), 0)
        self.assertEqual((n["level"], n["summary"]), (assess.OK, "Healthy"))

    def test_stale_counts_the_file_age_and_is_never_ok(self):
        n = assess.assess_node(node(age_min=20), file_age=11)
        self.assertTrue(n["stale"])
        self.assertEqual(n["level"], assess.WARNING)
        self.assertIn("no report since 31 min ago", n["summary"])

    def test_stale_does_not_hide_critical(self):
        n = assess.assess_node(node(age_min=90, disk_free_pct=3), 0)
        self.assertEqual(n["level"], assess.CRITICAL)

    def test_missing_readings(self):
        n = assess.assess_node(node(disk_free_pct=None, memory_pressure=None, age_min=None), 0)
        self.assertEqual(n["disk"], "Not reported")
        self.assertEqual(n["level"], assess.WARNING)  # no report at all is stale
        self.assertIn("no report", n["summary"])

    def test_system_activity_and_disk_size(self):
        n = assess.assess_node(
            node(os="Debian 12", cpu_cores=8, ram_gb=32, disk_total_gb=500, activity="Building inventory-api (main)"), 0
        )
        self.assertEqual(n["system"], "Debian 12 · 8 cores · 32 GB RAM")
        self.assertEqual(n["activity"], "Building inventory-api (main)")
        self.assertEqual(n["disk"], "50% free (250 GB of 500 GB)")
        self.assertEqual(assess.disk_text(13.5, 1000), "13.5% free (135 GB of 1 TB), below the 15% warning line")

    def test_age_text(self):
        self.assertEqual(assess.age_text(7), "7 min ago")
        self.assertEqual(assess.age_text(95), "1 h 35 min ago")
        self.assertEqual(assess.age_text(180), "3 h ago")
        self.assertEqual(assess.age_text(3 * 1440), "3 days ago")
        self.assertEqual(assess.age_text(None), "Never")


class JobTests(unittest.TestCase):
    def job(self, **kw):
        base = {"name": "j", "interval_min": 60, "last_run_age_min": 10, "error": None, "expires_days": None}
        base.update(kw)
        return assess.assess_job(base, 0)

    def test_states(self):
        self.assertEqual(self.job()["state"], "on_time")
        self.assertEqual(self.job(last_run_age_min=121)["state"], "late")
        self.assertEqual(self.job(last_run_age_min=120)["state"], "on_time")
        self.assertEqual(self.job(error="bad")["state"], "failed")
        self.assertEqual(self.job(expires_days=13)["state"], "expires_soon")
        self.assertEqual(self.job(expires_days=14)["state"], "on_time")
        self.assertEqual(
            self.job(expires_days=9, expires_what="TLS certificate")["text"], "TLS certificate expires in 9 days"
        )
        self.assertIn("runs hourly", self.job()["text"])
        self.assertIn("runs daily", self.job(interval_min=1440)["text"])
        self.assertEqual(self.job(interval_min=None)["state"], "interval_unknown")

    def test_failed_beats_late(self):
        self.assertEqual(self.job(error="bad", last_run_age_min=999)["state"], "failed")


class ViewTests(unittest.TestCase):
    def test_default_demo_counts(self):
        state = fleet.generate(now=NOW)
        v = assess.view(state, NOW)
        o = v["overview"]
        self.assertGreaterEqual(o["nodes_needing_a_look"], 3)  # the three pinned nodes
        self.assertEqual(o["jobs_late_or_failed"], 2)
        self.assertGreaterEqual(o["prs_needing_owner"], 1)
        self.assertGreaterEqual(o["ci_failing"], 1)
        self.assertEqual(v["nodes"][0]["level"], assess.CRITICAL)  # worst first

    def test_counts_match_the_screens(self):
        v = assess.view(fleet.generate(now=NOW), NOW)
        self.assertEqual(v["overview"]["nodes_needing_a_look"], sum(n["level"] != "ok" for n in v["nodes"]))

    def test_old_file_is_not_counted(self):
        state = fleet.generate(now=NOW)
        v = assess.view(state, NOW + timedelta(minutes=121))
        self.assertTrue(v["file_stale"])
        self.assertTrue(all(value is None for k, value in v["overview"].items() if k != "nodes_total"))
        self.assertTrue(all(n["stale"] for n in v["nodes"]))

    def test_needs_owner_sorted_first(self):
        v = assess.view(fleet.generate(now=NOW), NOW)
        for repo in v["repos"]:
            states = [pr["state"] == "needs_owner" for pr in repo["prs"]]
            self.assertEqual(states, sorted(states, reverse=True))


if __name__ == "__main__":
    unittest.main()
