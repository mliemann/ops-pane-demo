"""Command line: ``python -m opspane_demo`` serves the dashboard; ``--generate FILE`` writes one fleet to JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import fleet
from .server import make_server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="opspane_demo", description="Ops Pane demo: a fleet dashboard on fake hosts.")
    ap.add_argument("--seed", type=int, default=fleet.DEFAULT_SEED, help="fleet seed (default %(default)s)")
    ap.add_argument("--nodes", type=int, default=fleet.DEFAULT_NODES, help="number of fake nodes (1-99)")
    ap.add_argument("--host", default="127.0.0.1", help="address to bind (default: this computer only)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--generate", metavar="FILE", help="write one generated fleet to FILE and exit")
    args = ap.parse_args(argv)

    if args.generate:
        out = Path(args.generate)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(fleet.generate(args.seed, args.nodes), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out}")
        return 0

    server = make_server(args.host, args.port, args.seed, args.nodes)
    print(f"Ops Pane demo on http://{args.host}:{server.server_address[1]}/  (seed {args.seed}, Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
