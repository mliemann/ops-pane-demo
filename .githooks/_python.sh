# Sourced by the hooks: find a working Python 3 on Windows (Git Bash), macOS or Linux.
# Each candidate is run once, so the Windows Store "python3" stub, which only opens the Store, is skipped.
PY=""
for c in python3 python py; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "privacy hook: no Python 3.10+ found; refusing. Install Python or run tools/privacy_scan.py by hand." >&2
  exit 1
fi
ROOT="$(git rev-parse --show-toplevel)"
SCAN="$ROOT/tools/privacy_scan.py"
