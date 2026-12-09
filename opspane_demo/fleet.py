"""Synthetic fleet generator.

Everything here is made up. The same seed and clock always give the same fleet, so screenshots and tests are
reproducible on any machine. Host names follow ``demo-node-NN`` and the only addresses used come from the
documentation ranges in RFC 5737 (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), which never route on a real
network.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

DEFAULT_SEED = 4242
DEFAULT_NODES = 8
SCHEMA = 1

ROLES = ("build", "runner", "storage", "gateway")
REPOS = ("sample-api", "sample-web", "infra-scripts")
BRANCHES = ("main", "feature/search", "fix/timeouts", "chore/deps", "docs/readme")
PR_TITLES = (
    "Add retry with backoff to the sync client",
    "Cache the health endpoint for 30 seconds",
    "Split the settings page into tabs",
    "Bump the test runner",
    "Document the local setup",
    "Fix flaky timeout in the upload test",
    "Remove the unused export command",
    "Show units on every chart axis",
)
JOBS = (
    # name, interval in minutes, whether it carries a credential with an expiry
    ("nightly-backup", 1440, False),
    ("health-check", 60, False),
    ("log-rotate", 360, False),
    ("cert-renew", 720, True),
    ("mirror-sync", 30, False),
)
CI_STATES = ("passed", "passed", "passed", "failed", "running")


def demo_address(index: int) -> str:
    """A documentation-only IPv4 address (RFC 5737 TEST-NET-1)."""
    if not 0 <= index < 254:
        raise ValueError("index out of range for 192.0.2.0/24")
    return f"192.0.2.{index + 1}"


def generate(seed: int = DEFAULT_SEED, nodes: int = DEFAULT_NODES, now: datetime | None = None) -> dict:
    """Build one fleet state, shaped like a collector's output.

    The first three nodes are pinned to a warning, a critical and a stale reading so every demo shows each state;
    the rest are drawn from the seed.
    """
    if not 1 <= nodes <= 99:
        raise ValueError("nodes must be between 1 and 99")
    rng = random.Random(seed)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)

    fleet = []
    for i in range(nodes):
        node = {
            "name": f"demo-node-{i + 1:02d}",
            "role": ROLES[i % len(ROLES)],
            "address": demo_address(10 + i),
            "disk_free_pct": round(rng.uniform(22, 78), 1),
            "memory_pressure": rng.choice(("normal", "normal", "normal", "warning")),
            "swap_written_today_gb": round(rng.uniform(0, 35), 1),
            "age_min": rng.randint(0, 12),
            "session": None,
        }
        if rng.random() < 0.5:
            node["session"] = {"repo": rng.choice(REPOS), "branch": rng.choice(BRANCHES)}
        fleet.append(node)

    pins = [
        {"disk_free_pct": 13.5, "memory_pressure": "normal"},  # below the floor: warning
        {"swap_written_today_gb": 112.0, "memory_pressure": "critical"},  # over the stop: critical
        {"age_min": 95},  # no report for over 30 minutes: stale
    ]
    for node, pin in zip(fleet, pins, strict=False):
        node.update(pin)

    jobs = []
    for name, interval, has_token in JOBS:
        job = {
            "name": name,
            "interval_min": interval,
            "last_run_age_min": rng.randint(0, interval),
            "error": None,
            "token_expires_days": rng.randint(30, 90) if has_token else None,
        }
        jobs.append(job)
    jobs[1]["last_run_age_min"] = jobs[1]["interval_min"] * 3  # late
    jobs[3]["token_expires_days"] = 9  # expires soon
    jobs[4]["error"] = "feed was not valid JSON"  # failed

    repos = []
    number = 100
    for name in REPOS:
        prs = []
        for _ in range(rng.randint(1, 3)):
            number += rng.randint(1, 9)
            prs.append(
                {
                    "number": number,
                    "title": rng.choice(PR_TITLES),
                    "age_hours": rng.randint(1, 120),
                    "state": rng.choice(("needs_owner", "draft", "waiting_review", "waiting_review")),
                }
            )
        repos.append({"name": name, "ci_main": rng.choice(CI_STATES), "prs": prs})
    repos[0]["prs"][0]["state"] = "needs_owner"
    repos[-1]["ci_main"] = "failed"

    return {
        "schema": SCHEMA,
        "demo": True,
        "seed": seed,
        "generated": now.isoformat().replace("+00:00", "Z"),
        "nodes": fleet,
        "jobs": jobs,
        "repos": repos,
    }


def generated_at(state: dict) -> datetime:
    return datetime.fromisoformat(state["generated"].replace("Z", "+00:00"))


def at(state: dict, minutes: int) -> datetime:
    """A clock ``minutes`` after the state was generated (used by tests and the stale-file demo)."""
    return generated_at(state) + timedelta(minutes=minutes)
