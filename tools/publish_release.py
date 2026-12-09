#!/usr/bin/env python3
"""Publish the working repo's main to the release copy. Standard library only; Windows, macOS and Linux.

All work happens in the private working repo (branches, pull requests, the self-hosted macOS runner). The release
copy only ever receives fast-forwards of the working repo's main, and only after these checks pass:

  1. origin/main is fetched; the local main equals it exactly and the working tree is clean.
  2. The full-history privacy scan passes with the personal terms list (tools/privacy_scan.py --history
     --require-terms), so a missing terms list refuses too.
  3. Every commit's author and committer email on main is an allowed identity: the owner's GitHub no-reply
     addresses from privacy-identities.txt (kept outside the repo, beside the terms list) or GitHub's own
     noreply@github.com (the committer of merges made on github.com).
  4. The release copy's main, if it exists, is an ancestor of the local main, so the push is a fast-forward.
  5. A tag passed with --tag points at main.

Dry run is the default: it prints the plan and pushes nothing. --push pushes. It never force-pushes.

The release copy's address is the first argument, or else the URL of a git remote named "release":

    git remote add release https://github.com/<owner>/ops-pane-demo.git     # once per clone
    python tools/publish_release.py                                          # dry run
    python tools/publish_release.py --push --tag v0.1.0

Exit codes: 0 ok (pushed, up to date, or dry run), 1 refused or a git step failed (reason printed), 2 usage error.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
WEB_FLOW_EMAIL = "noreply@github.com"


class Refused(Exception):  # noqa: N818 - named for the outcome
    pass


def git(root: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        raise Refused(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def _scanner():
    spec = importlib.util.spec_from_file_location("privacy_scan", TOOLS / "privacy_scan.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release_target(root: Path, given: str | None) -> str:
    if given:
        return given
    out = subprocess.run(["git", "config", "--get", "remote.release.url"], cwd=root, capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        raise Refused('no target: pass the release copy URL, or add a git remote named "release"')
    return out.stdout.strip()


def allowed_emails(extra: list[str] | None) -> set[str]:
    scan = _scanner()
    emails = set(scan.load_identities(scan.identities_path()))
    emails.update(e.lower() for e in (extra or []))
    emails.add(WEB_FLOW_EMAIL)
    return emails


def check_clean_and_current(root: Path, branch: str) -> str:
    git(root, "fetch", "--quiet", "origin", branch)
    local = git(root, "rev-parse", f"refs/heads/{branch}")
    remote = git(root, "rev-parse", f"refs/remotes/origin/{branch}")
    if local != remote:
        raise Refused(f"local {branch} ({local[:8]}) is not origin/{branch} ({remote[:8]})")
    if git(root, "status", "--porcelain"):
        raise Refused("working tree is not clean")
    return local


def check_privacy(root: Path, terms: str | None) -> None:
    env = dict(os.environ)
    if terms:
        env["PRIVACY_TERMS_FILE"] = terms
    r = subprocess.run(
        [sys.executable, str(TOOLS / "privacy_scan.py"), str(root), "--history", "--require-terms"],
        env=env,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)  # findings are already masked by the scanner
        raise Refused("privacy scan failed (findings above)")


def check_identities(root: Path, branch: str, allowed: set[str]) -> int:
    log = git(root, "log", branch, "--format=%h%x00%ae%x00%ce")
    bad, count = [], 0
    for line in filter(None, log.splitlines()):
        sha, author, committer = line.split("\x00")
        count += 1
        for role, addr in (("author", author), ("committer", committer)):
            if addr.lower() not in allowed:
                bad.append(f"{sha} {role} is not an allowed identity")
    if bad:
        raise Refused("commit identities: " + "; ".join(bad))
    return count


def check_fast_forward(root: Path, target: str, branch: str, local_sha: str) -> str | None:
    """The target's current sha (None for an empty target). Refuses if the push would not be a fast-forward."""
    heads = git(root, "ls-remote", target, f"refs/heads/{branch}")
    if not heads:
        return None
    target_sha = heads.split()[0]
    if target_sha == local_sha:
        return target_sha
    git(root, "fetch", "--quiet", target, f"+refs/heads/{branch}:refs/release-check/{branch}")
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", target_sha, local_sha], cwd=root).returncode
    if ancestor != 0:
        raise Refused(
            f"target {branch} ({target_sha[:8]}) is not an ancestor of {branch} ({local_sha[:8]}): "
            "the release copy has diverged; resolve it by hand"
        )
    return target_sha


def publish(
    root: Path, target: str, branch: str, terms: str | None, allowed: set[str], push: bool, tag: str | None
) -> str:
    local_sha = check_clean_and_current(root, branch)
    check_privacy(root, terms)
    commits = check_identities(root, branch, allowed)
    if tag:
        tagged = git(root, "rev-parse", f"refs/tags/{tag}^{{commit}}")
        if tagged != local_sha:
            raise Refused(f"tag {tag} points at {tagged[:8]}, not {branch} ({local_sha[:8]})")
    target_sha = check_fast_forward(root, target, branch, local_sha)
    before = target_sha[:8] if target_sha else "(empty)"
    plan = f"{branch}: {before} -> {local_sha[:8]} ({commits} commits checked)"
    if target_sha == local_sha and not tag:
        return f"up to date: {plan}"
    refspecs = [f"refs/heads/{branch}:refs/heads/{branch}"]
    if tag:
        refspecs.append(f"refs/tags/{tag}:refs/tags/{tag}")
        plan += f" + tag {tag}"
    if not push:
        return f"dry run, would push to the release copy: {plan}"
    git(root, "push", target, *refspecs)  # never --force
    return f"pushed to the release copy: {plan}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", help='release copy URL (default: the "release" remote)')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="check and show the plan (the default)")
    mode.add_argument("--push", action="store_true", help="really push (never forced)")
    ap.add_argument("--tag", help="also push this existing tag (must point at main)")
    ap.add_argument("--branch", default="main")
    ap.add_argument(
        "--terms",
        default=os.environ.get("PRIVACY_TERMS_FILE"),
        help="personal terms list outside the repo (default: $PRIVACY_TERMS_FILE or the platform default)",
    )
    ap.add_argument("--allow-email", action="append", help="another allowed author/committer email (repeatable)")
    ap.add_argument("--root", default=".")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        target = release_target(root, args.target)
        print(publish(root, target, args.branch, args.terms, allowed_emails(args.allow_email), args.push, args.tag))
    except Refused as err:
        print(f"publish refused: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
