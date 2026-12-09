#!/usr/bin/env python3
"""Point this clone at the committed hooks in .githooks (pre-commit, commit-msg, pre-push). Run once per clone:

    python tools/install_hooks.py

Works the same on Windows (Git for Windows runs hooks with its own sh), macOS and Linux.
"""

from __future__ import annotations

import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ("pre-commit", "commit-msg", "pre-push")


def main() -> int:
    for name in HOOKS:
        hook = ROOT / ".githooks" / name
        if not hook.is_file():
            print(f"missing {hook.relative_to(ROOT)}", file=sys.stderr)
            return 1
        hook.chmod(hook.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    subprocess.run(["git", "-C", str(ROOT), "config", "core.hooksPath", ".githooks"], check=True)
    print("Hooks installed: core.hooksPath = .githooks (" + ", ".join(HOOKS) + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
