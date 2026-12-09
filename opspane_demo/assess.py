"""Turn a fleet state into what the screens show: a level and a sentence for every node, job and repo.

The rules are deliberately plain so a reader can check any card by hand:

* Disk: under 10% free is critical (pause heavy work), under 15% is a warning.
* Swap written today: over 100 GB is critical, 50 GB or more is a warning.
* Memory pressure: taken as reported (normal, warning, critical); missing is "not reported".
* A node is stale after 30 minutes without a report (its own age plus the file's age). Stale is never "ok".
* A job is failed if its feed had an error, late past twice its interval, and flagged when a credential expires
  within 14 days.
* Data older than 2 hours is not counted at all: the overview says "stale, not counted" instead of a number.
"""

from __future__ import annotations

from datetime import datetime, timezone

OK, UNKNOWN, WARNING, CRITICAL = "ok", "unknown", "warning", "critical"
_RANK = {OK: 0, UNKNOWN: 1, WARNING: 2, CRITICAL: 3}

DISK_FLOOR = 15.0
DISK_PAUSE = 10.0
SWAP_FLAG_GB = 50.0
SWAP_STOP_GB = 100.0
NODE_STALE_MIN = 30
FILE_STALE_MIN = 120
TOKEN_WARN_DAYS = 14


def worst(*levels: str) -> str:
    return max(levels, key=_RANK.__getitem__) if levels else UNKNOWN


def file_age_min(state: dict, now: datetime) -> int:
    generated = datetime.fromisoformat(state["generated"].replace("Z", "+00:00"))
    return max(0, int((now.astimezone(timezone.utc) - generated).total_seconds() // 60))


def disk_level(pct: float | None) -> str:
    if pct is None:
        return UNKNOWN
    return CRITICAL if pct < DISK_PAUSE else WARNING if pct < DISK_FLOOR else OK


def disk_text(pct: float | None) -> str:
    if pct is None:
        return "Not reported"
    if pct < DISK_PAUSE:
        return f"{pct:g}% free, under {DISK_PAUSE:g}%: pause heavy work"
    if pct < DISK_FLOOR:
        return f"{pct:g}% free, below the {DISK_FLOOR:g}% floor"
    return f"{pct:g}% free"


def swap_level(gb: float | None) -> str:
    if gb is None:
        return UNKNOWN
    return CRITICAL if gb > SWAP_STOP_GB else WARNING if gb >= SWAP_FLAG_GB else OK


def swap_text(gb: float | None) -> str:
    if gb is None:
        return "Not reported"
    if gb > SWAP_STOP_GB:
        return f"{gb:g} GB, over the {SWAP_STOP_GB:g} GB stop"
    if gb >= SWAP_FLAG_GB:
        return f"{gb:g} GB, over the {SWAP_FLAG_GB:g} GB flag"
    return f"{gb:g} GB"


def memory_level(pressure: str | None) -> str:
    return {"normal": OK, "warning": WARNING, "critical": CRITICAL}.get(pressure or "", UNKNOWN)


def assess_node(node: dict, file_age: int) -> dict:
    age = node.get("age_min")
    total_age = None if age is None else age + file_age
    stale = total_age is None or total_age > NODE_STALE_MIN
    levels = {
        "disk": disk_level(node.get("disk_free_pct")),
        "swap": swap_level(node.get("swap_written_today_gb")),
        "memory": memory_level(node.get("memory_pressure")),
    }
    level = worst(*levels.values())
    if stale:
        level = worst(level, WARNING)
    issues = []
    if levels["disk"] in (WARNING, CRITICAL):
        issues.append("disk " + disk_text(node.get("disk_free_pct")))
    if levels["swap"] in (WARNING, CRITICAL):
        issues.append("swap " + swap_text(node.get("swap_written_today_gb")))
    if levels["memory"] in (WARNING, CRITICAL):
        issues.append(f"memory pressure {node.get('memory_pressure')}")
    if stale:
        issues.append("no report" if total_age is None else f"no report for {total_age} min")
    session = node.get("session")
    if session and session.get("repo"):
        session_text = f"Running in {session['repo']}" + (f" on {session['branch']}" if session.get("branch") else "")
    else:
        session_text = "No session running"
    return {
        "name": node["name"],
        "role": node.get("role", ""),
        "address": node.get("address", ""),
        "level": level,
        "levels": levels,
        "stale": stale,
        "age_min": total_age,
        "disk": disk_text(node.get("disk_free_pct")),
        "disk_free_pct": node.get("disk_free_pct"),
        "swap": swap_text(node.get("swap_written_today_gb")),
        "memory": (node.get("memory_pressure") or "not reported").capitalize(),
        "session": session_text,
        "summary": "Healthy" if level == OK else "Needs a look: " + "; ".join(issues),
    }


def assess_job(job: dict, file_age: int) -> dict:
    age = job["last_run_age_min"] + file_age
    interval = job.get("interval_min")
    expires = job.get("token_expires_days")
    if job.get("error"):
        level, state, text = CRITICAL, "failed", f"Failed: {job['error']}"
    elif interval and age > 2 * interval:
        level, state, text = WARNING, "late", f"Late: last ran {age} min ago, every {interval} min"
    elif expires is not None and expires < TOKEN_WARN_DAYS:
        level, state, text = WARNING, "token_expires_soon", f"Credential expires in {expires} days"
    elif interval is None:
        level, state, text = UNKNOWN, "interval_unknown", f"Last ran {age} min ago, interval not known"
    else:
        level, state, text = OK, "on_time", f"On time: last ran {age} min ago"
    return {"name": job["name"], "level": level, "state": state, "text": text, "age_min": age}


PR_STATE_TEXT = {"needs_owner": "Needs the owner", "draft": "Draft", "waiting_review": "Waiting for review"}
CI_LEVEL = {"passed": OK, "failed": CRITICAL, "running": UNKNOWN}


def assess_repo(repo: dict) -> dict:
    prs = sorted(repo.get("prs", []), key=lambda p: (p["state"] != "needs_owner", -p["age_hours"]))
    return {
        "name": repo["name"],
        "ci_main": repo.get("ci_main", "unknown"),
        "ci_level": CI_LEVEL.get(repo.get("ci_main", ""), UNKNOWN),
        "prs": [dict(pr, state_text=PR_STATE_TEXT.get(pr["state"], pr["state"])) for pr in prs],
    }


def view(state: dict, now: datetime | None = None) -> dict:
    """Everything the dashboard draws, computed once on the server so the browser only renders text."""
    now = now or datetime.now(timezone.utc)
    age = file_age_min(state, now)
    file_stale = age > FILE_STALE_MIN
    nodes = sorted((assess_node(n, age) for n in state.get("nodes", [])), key=lambda n: (-_RANK[n["level"]], n["name"]))
    jobs = sorted((assess_job(j, age) for j in state.get("jobs", [])), key=lambda j: (-_RANK[j["level"]], j["name"]))
    repos = [assess_repo(r) for r in state.get("repos", [])]

    def count(value: int) -> int | None:
        return None if file_stale else value

    return {
        "demo": bool(state.get("demo")),
        "seed": state.get("seed"),
        "generated": state["generated"],
        "file_age_min": age,
        "file_stale": file_stale,
        "nodes": nodes,
        "jobs": jobs,
        "repos": repos,
        "overview": {
            "nodes_needing_a_look": count(sum(n["level"] != OK for n in nodes)),
            "nodes_total": len(nodes),
            "jobs_late_or_failed": count(sum(j["state"] in ("late", "failed") for j in jobs)),
            "prs_needing_owner": count(sum(pr["state"] == "needs_owner" for r in repos for pr in r["prs"])),
            "ci_failing": count(sum(r["ci_main"] == "failed" for r in repos)),
        },
    }
