#!/usr/bin/env python3
"""Block personal data and secrets from git. Standard library only; runs on Windows, macOS and Linux.

Modes (pick one):
  --staged        what is staged (the pre-commit hook)
  --message FILE  a commit message about to be made (the commit-msg hook)
  --range REVS    the files, messages and author/committer identities of these commits (the pre-push hook)
  --history       every commit reachable from any ref (run before every push)
  --tree          every tracked or untracked, not ignored, file in the working tree (CI and first scaffold)

Two kinds of check:
  1. Patterns any repo should refuse: tokens and keys, private keys, emails outside example domains, phone numbers,
     home-folder paths, IPv4 addresses outside the documentation ranges (RFC 5737) and loopback.
  2. A personal terms list kept OUTSIDE the repo, one term per line (names, employer, places, host names...).
     Path: $PRIVACY_TERMS_FILE, else the platform default below. Never printed: a hit names only its line number.
     --require-terms fails when the list is missing (the hooks pass it; CI, which has no list, does not).
  3. Commit identities: an author or committer line passes when its email is exactly one of the owner's GitHub
     no-reply addresses, listed one per line in privacy-identities.txt beside the terms list (or
     $PRIVACY_IDENTITIES_FILE), whatever the display name. GitHub's own web-flow committer passes too. Any other
     identity is checked like any other text.

A match is reported masked (first two characters, then asterisks). Exact public strings that must stay (a project's
own website link, say) go in .privacy-allow at the repo root, one per line; they are removed before the checks.
Exit code: 0 clean, 1 findings, 2 usage or setup error.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import subprocess
import sys
from pathlib import Path

APP_DIR = "privacy-guard"
TERMS_NAME = "privacy-terms.txt"
ALLOW_FILE = ".privacy-allow"
MAX_BYTES = 2_000_000
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf", ".woff", ".woff2", ".ttf", ".zip"}

SECRETS = [
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{20,})")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("API key (sk-)", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}")),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b")
SAFE_EMAIL = re.compile(
    r"(?:^|\.)(?:example\.(?:com|org|net)|example|test|invalid|localhost|" r"users\.noreply\.github\.com)$", re.I
)
SAFE_EMAIL_FULL = {"noreply@anthropic.com", "noreply@github.com"}
PHONE = re.compile(r"(?<![\w.-])\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b(?![\w-])")
PLACEHOLDER_USERS = r"(?!(?:runner|user|you|me|example|demo|name|username|<)\b)"
HOME_PATH = re.compile(r"(?:/Users/|/home/|[A-Za-z]:[\\/]+Users[\\/]+)" + PLACEHOLDER_USERS + r"[A-Za-z][\w.-]+", re.I)
IPV4 = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w.]*\d)")
DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "127.0.0.0/8")]
IDENTITY_SUFFIX = " message and identities"
IDENTITIES_NAME = "privacy-identities.txt"
# Owner decision 2026-12-09: a commit's author or committer line passes when its email is exactly one of the owner's
# GitHub no-reply addresses (listed outside the repo, beside the terms list), whatever the display name, so commits
# made by github.com's merge and revert buttons pass. GitHub's own web-flow committer passes too. Every other
# identity, every commit message and every file is still checked in full.
IDENTITY_LINE = re.compile(r"^(?:author|committer): (.*) <([^<>]*)>$")
WEB_FLOW = ("GitHub", "noreply@github.com")
SAFE_IPS = {"0.0.0.0", "255.255.255.255"}  # noqa: S104 - a list of allowed values, not a bind


def mask(s: str) -> str:
    return s[:2] + "*" * max(3, len(s) - 2)


def default_terms_path() -> Path:
    """Per-user, outside any repo: %LOCALAPPDATA% on Windows, Application Support on macOS, XDG on Linux."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_DIR / TERMS_NAME


def terms_path() -> Path:
    env = os.environ.get("PRIVACY_TERMS_FILE")
    return Path(env).expanduser() if env else default_terms_path()


def identities_path() -> Path:
    env = os.environ.get("PRIVACY_IDENTITIES_FILE")
    return Path(env).expanduser() if env else terms_path().with_name(IDENTITIES_NAME)


def load_identities(path: Path) -> set[str]:
    """The owner's no-reply emails, one per line; only GitHub no-reply addresses are accepted."""
    if not path.is_file():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        email = line.strip()
        if email and not email.startswith("#") and re.fullmatch(r"\d+\+[\w-]+@users\.noreply\.github\.com", email):
            out.add(email.lower())
    return out


def identity_ok(line: str, owner_emails: set[str]) -> bool:
    m = IDENTITY_LINE.match(line)
    if not m:
        return False
    name, email = m.group(1), m.group(2)
    return email.lower() in owner_emails or (name, email) == WEB_FLOW


def load_terms(path: Path) -> list[tuple[str, re.Pattern]]:
    out = []
    for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        term = line.strip()
        if not term or term.startswith("#"):
            continue
        left = r"(?<![A-Za-z0-9])" if term[0].isalnum() else ""
        right = r"(?![A-Za-z0-9])" if term[-1].isalnum() else ""
        out.append((f"term on line {n} of the terms list", re.compile(left + re.escape(term) + right, re.I)))
    return out


def load_allow(repo: Path) -> list[str]:
    f = repo / ALLOW_FILE
    if not f.is_file():
        return []
    lines = (s.strip() for s in f.read_text(encoding="utf-8").splitlines())
    return sorted((s for s in lines if s and not s.startswith("#")), key=len, reverse=True)


def ip_ok(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return True  # not an address (a version number like 1.2.3.4000, say)
    return text in SAFE_IPS or any(ip in net for net in DOC_NETS)


def scan_text(
    name: str, text: str, terms, allow: list[str], identities: bool = False, owner_emails: set[str] = frozenset()
) -> list[tuple[str, int, str, str]]:
    """Findings as (name, line number, kind, masked match)."""
    found = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if identities and identity_ok(line, owner_emails):
            continue
        for a in allow:
            line = line.replace(a, " ")
        for kind, rx in SECRETS:
            for m in rx.finditer(line):
                found.append((name, lineno, kind, mask(m.group(0))))
        for m in EMAIL.finditer(line):
            if not (SAFE_EMAIL.search(m.group(1)) or m.group(0).lower() in SAFE_EMAIL_FULL):
                found.append((name, lineno, "email", mask(m.group(0))))
        for m in PHONE.finditer(line):
            found.append((name, lineno, "phone number", mask(m.group(0))))
        for m in HOME_PATH.finditer(line):
            found.append((name, lineno, "home-folder path", mask(m.group(0))))
        for m in IPV4.finditer(line):
            if not ip_ok(m.group(1)):
                found.append((name, lineno, "IP address (use 192.0.2.x)", mask(m.group(1))))
        for kind, rx in terms:
            for m in rx.finditer(line):
                found.append((name, lineno, kind, mask(m.group(0))))
    return found


def git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, check=True).stdout


def decode(path: str, blob: bytes) -> str | None:
    if Path(path).suffix.lower() in BINARY_EXT or len(blob) > MAX_BYTES or b"\0" in blob[:8000]:
        return None
    return blob.decode("utf-8", errors="replace")


def staged_files(repo: Path):
    names = git(repo, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode().split("\0")
    for p in filter(None, names):
        yield p, git(repo, "show", f":{p}")


def tree_files(repo: Path):
    names = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
    for p in filter(None, names):
        f = repo / p
        if f.is_file():
            yield p, f.read_bytes()


def commits(repo: Path, revs: list[str]) -> list[str]:
    return git(repo, "rev-list", *revs).decode().split()


def commit_files(repo: Path, sha: str):
    out = git(repo, "diff-tree", "--root", "-r", "--no-commit-id", "--diff-filter=ACMR", "-z", "--name-only", sha)
    for p in filter(None, out.decode().split("\0")):
        yield f"{sha[:8]}:{p}", git(repo, "show", f"{sha}:{p}")


def commit_meta(repo: Path, sha: str) -> str:
    return git(repo, "show", "-s", "--format=author: %an <%ae>%ncommitter: %cn <%ce>%n%B", sha).decode(
        "utf-8", "replace"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Block personal data and secrets from git.")
    ap.add_argument("repo", nargs="?", default=str(Path(__file__).resolve().parent.parent))
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true")
    mode.add_argument("--message", metavar="FILE")
    mode.add_argument("--range", metavar="REVS")
    mode.add_argument("--history", action="store_true")
    mode.add_argument("--tree", action="store_true")
    ap.add_argument("--require-terms", action="store_true", help="fail if the personal terms list is missing")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    tp = terms_path()
    if tp.is_file():
        terms = load_terms(tp)
        terms_note = f"{len(terms)} personal terms"
    elif args.require_terms:
        print(f"privacy scan: no personal terms list at {tp.name} (set PRIVACY_TERMS_FILE). Refusing.", file=sys.stderr)
        return 2
    else:
        terms, terms_note = [], "no personal terms list (patterns only)"
    allow = load_allow(repo)
    owner_emails = load_identities(identities_path())

    items: list[tuple[str, str]] = []
    try:
        if args.message:
            items.append(("commit message", Path(args.message).read_text(encoding="utf-8", errors="replace")))
        elif args.staged:
            items += [(p, t) for p, b in staged_files(repo) if (t := decode(p, b)) is not None]
        elif args.tree:
            items += [(p, t) for p, b in tree_files(repo) if (t := decode(p, b)) is not None]
        else:
            revs = args.range.split() if args.range else ["--all"]
            for sha in commits(repo, revs):
                items.append((f"{sha[:8]}{IDENTITY_SUFFIX}", commit_meta(repo, sha)))
                items += [(p, t) for p, b in commit_files(repo, sha) if (t := decode(p, b)) is not None]
    except subprocess.CalledProcessError as e:
        print(f"privacy scan: git failed: {e.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return 2

    findings = [
        f
        for name, text in items
        for f in scan_text(name, text, terms, allow, name.endswith(IDENTITY_SUFFIX), owner_emails)
    ]
    for name, lineno, kind, shown in findings:
        print(f"{name}:{lineno}: {kind}: {shown}")
    status = f"{len(findings)} finding(s)" if findings else "clean"
    print(f"privacy scan: {status} in {len(items)} item(s), {terms_note}.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
