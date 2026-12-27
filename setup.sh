#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -n "${PYTHON:-}" ]]; then
  exec "$PYTHON" scripts/setup_desktop.py "$@"
elif command -v python3.11 >/dev/null; then
  exec python3.11 scripts/setup_desktop.py "$@"
else
  exec python3 scripts/setup_desktop.py "$@"
fi
