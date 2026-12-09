#!/usr/bin/env python3
"""Build the static demo: the dashboard and one seeded fleet, baked into a folder any static host can serve.

No server and no requests: the page reads the fleet from data-source.js, which carries it inline, and its
Content-Security-Policy (a meta tag, since static hosts can't set headers) blocks every connection. All paths are
relative, so the folder works at a site root or under a sub-path. Standard library only; Windows, macOS and Linux.

    python tools/build_static.py                  # writes site/ (seed 4242, 8 nodes)
    python tools/build_static.py --out public --seed 7 --nodes 20
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from opspane_demo import assess, fleet  # noqa: E402

STATIC = ROOT / "opspane_demo" / "static"
COPIED = ("index.html", "app.js", "style.css", "favicon.svg", "fonts/josefin-sans-latin-wght.woff2", "fonts/OFL.txt")
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
    "connect-src 'none'; base-uri 'none'; form-action 'none'"
)


def data_source(view: dict) -> str:
    payload = json.dumps(view, indent=1, sort_keys=True, ensure_ascii=True)
    return (
        "// Data source for the static demo: one synthetic fleet, baked in at build time. No requests.\n"
        '"use strict";\n'
        f"const OPS_PANE_STATE = Object.freeze({payload});\n"
        "window.opsPaneLive = false;\n"
        "window.opsPaneLoad = async () => OPS_PANE_STATE;\n"
    )


def build(out: Path, seed: int = fleet.DEFAULT_SEED, nodes: int = fleet.DEFAULT_NODES, now: datetime | None = None):
    now = now or datetime.now(timezone.utc)
    if out.exists():
        if not (out / "index.html").is_file() and any(out.iterdir()):
            raise SystemExit(f"refusing to clear {out}: it is not empty and has no index.html from a previous build")
        shutil.rmtree(out)
    for rel in COPIED:
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STATIC / rel, target)
    index = (out / "index.html").read_text(encoding="utf-8")
    meta = (
        f'  <meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '  <meta name="referrer" content="no-referrer">\n'
    )
    index = index.replace('  <meta charset="utf-8">\n', '  <meta charset="utf-8">\n' + meta, 1)
    (out / "index.html").write_text(index, encoding="utf-8", newline="\n")
    state = fleet.generate(seed=seed, nodes=nodes, now=now)
    (out / "data-source.js").write_text(data_source(assess.view(state, now)), encoding="utf-8", newline="\n")
    (out / ".nojekyll").write_text("", encoding="utf-8")  # serve files as they are
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "site"), help="output folder (default: site/)")
    ap.add_argument("--seed", type=int, default=fleet.DEFAULT_SEED)
    ap.add_argument("--nodes", type=int, default=fleet.DEFAULT_NODES)
    args = ap.parse_args(argv)
    out = build(Path(args.out), args.seed, args.nodes)
    print(f"built the static demo in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
