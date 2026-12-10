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
# What a small, fictional build-and-deploy fleet looks like, per role: operating system, cores, memory, disk size.
HARDWARE = {
    "build": ("Ubuntu 24.04 LTS", 16, 64, 1000),
    "runner": ("Debian 12", 8, 32, 500),
    "storage": ("Debian 12", 4, 16, 8000),
    "gateway": ("Alpine Linux 3.20", 2, 4, 64),
}
REPOS = ("inventory-api", "status-site", "infra-playbooks")
BRANCHES = {
    "inventory-api": ("main", "feature/bulk-import", "fix/pagination-off-by-one", "chore/bump-deps"),
    "status-site": ("main", "feature/dark-mode", "fix/timezone-labels"),
    "infra-playbooks": ("main", "feature/log-shipping", "fix/ntp-drift"),
}
IDLE_ACTIVITY = {
    "storage": ("Replicating snapshots to the backup pool", "Scrubbing the data pool", "Idle"),
    "gateway": ("Proxying 4 internal services", "Renewing DNS records", "Idle"),
}
PR_TITLES = {
    "inventory-api": (
        "Add bulk import endpoint for CSV uploads",
        "Fix off-by-one in paginated search results",
        "Return 429 with Retry-After when rate limited",
        "Bump the HTTP client to the latest patch",
    ),
    "status-site": (
        "Add a dark mode toggle",
        "Show incident times in the reader's time zone",
        "Cache the status JSON for 30 seconds",
    ),
    "infra-playbooks": (
        "Ship node logs to the storage pool",
        "Pin NTP servers to fix clock drift",
        "Rotate gateway TLS certificates automatically",
        "Remove the retired staging inventory",
    ),
}
JOBS = (
    # name, interval in minutes, runs on (role), what expires (if anything)
    ("nightly-backup", 1440, "storage", None),
    ("health-check", 60, "gateway", None),
    ("log-rotate", 360, "build", None),
    ("cert-renew", 720, "gateway", "TLS certificate"),
    ("mirror-sync", 30, "storage", None),
)
CI_STATES = ("passed", "passed", "passed", "running")


def demo_address(index: int) -> str:
    """A documentation-only IPv4 address (RFC 5737 TEST-NET-1)."""
    if not 0 <= index < 254:
        raise ValueError("index out of range for 192.0.2.0/24")
    return f"192.0.2.{index + 1}"


def _host_for(role: str, fleet: list[dict], avoid: tuple[str, ...] = ()) -> str:
    for node in fleet:
        if node["role"] == role and node["name"] not in avoid:
            return node["name"]
    return fleet[-1]["name"]


def generate(seed: int = DEFAULT_SEED, nodes: int = DEFAULT_NODES, now: datetime | None = None) -> dict:
    """Build one fleet state, shaped like a collector's output.

    The first three nodes are pinned to a warning (a build host low on disk), a critical (a runner swapping hard
    under critical memory pressure) and a stale reading (a storage host silent for 95 minutes) so every demo shows
    each state; the rest are drawn from the seed and stay healthy and plausible for their hardware.
    """
    if not 1 <= nodes <= 99:
        raise ValueError("nodes must be between 1 and 99")
    rng = random.Random(seed)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)

    fleet = []
    for i in range(nodes):
        role = ROLES[i % len(ROLES)]
        os_name, cores, ram_gb, disk_gb = HARDWARE[role]
        node = {
            "name": f"demo-node-{i + 1:02d}",
            "role": role,
            "address": demo_address(10 + i),
            "os": os_name,
            "cpu_cores": cores,
            "ram_gb": ram_gb,
            "disk_total_gb": disk_gb,
            "disk_free_pct": round(rng.uniform(24, 71), 1),
            "cpu_pct": rng.randint(4, 38),
            "memory_pressure": "normal",
            # Swap written today stays a fraction of RAM on a healthy host.
            "swap_written_today_gb": round(rng.uniform(0, 0.4 * ram_gb), 1),
            "uptime_days": rng.randint(3, 61),
            "age_min": rng.randint(0, 9),
        }
        if role in ("build", "runner"):
            repo = rng.choice(REPOS)
            busy = rng.random() < 0.6
            node["activity"] = f"Building {repo} ({rng.choice(BRANCHES[repo])})" if busy else "Idle"
            node["cpu_pct"] = rng.randint(55, 92) if busy else node["cpu_pct"]
        else:
            node["activity"] = rng.choice(IDLE_ACTIVITY[role])
        fleet.append(node)
    # One healthy host under some memory pressure, so a warning that isn't a pin shows up too.
    if nodes > 6:
        fleet[6].update(memory_pressure="warning", cpu_pct=71)

    pins = [
        # build host: 13.5% of 1 TB free, below the 15% warning line
        {"disk_free_pct": 13.5},
        # runner: thrashing, 112 GB of swap written today on a 32 GB host, memory pressure critical
        {
            "swap_written_today_gb": 112.0,
            "memory_pressure": "critical",
            "cpu_pct": 97,
            "activity": "Building inventory-api (feature/bulk-import)",
        },
        # storage host: last report 95 minutes ago
        {"age_min": 95, "activity": "Unknown (no report)"},
    ]
    for node, pin in zip(fleet, pins, strict=False):
        node.update(pin)

    stale = tuple(n["name"] for n in fleet if n["age_min"] > 30)
    jobs = []
    for name, interval, role, expires in JOBS:
        jobs.append(
            {
                "name": name,
                "host": _host_for(role, fleet, avoid=stale),
                "interval_min": interval,
                "last_run_age_min": rng.randint(1, max(2, interval // 2)),
                "error": None,
                "expires_what": expires,
                "expires_days": rng.randint(40, 85) if expires else None,
            }
        )
    by_name = {j["name"]: j for j in jobs}
    by_name["health-check"]["last_run_age_min"] = 180  # three hourly runs missed: late
    by_name["cert-renew"]["expires_days"] = 9  # renewal keeps failing quietly: the certificate expires soon
    by_name["mirror-sync"]["error"] = "exited 1 after 30 s: upstream mirror timed out"

    repos = []
    for name in REPOS:
        titles = list(PR_TITLES[name])
        rng.shuffle(titles)
        count = rng.randint(1, 3)
        # Newer pull requests get higher numbers, so ages fall as numbers rise.
        ages = sorted((rng.randint(2, 96) for _ in range(count)), reverse=True)
        number = rng.randint(40, 180)
        prs = []
        for title, age in zip(titles[:count], ages, strict=True):
            number += rng.randint(1, 6)
            prs.append(
                {
                    "number": number,
                    "title": title,
                    "age_hours": age,
                    "state": rng.choice(("draft", "waiting_review", "waiting_review")),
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
