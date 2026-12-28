#!/usr/bin/env bash
# Double-click in Finder. Input is simulated until a separate --live launch.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ ! -x .handsfree/bin/python || ! -s server/models/hand_landmarker.task ]] ||
   ! .handsfree/bin/python -c 'import cryptography' 2>/dev/null; then
  ./setup.sh
fi
if [[ "${1:-}" == "--preview-phone" ]]; then
  shift
  exec .handsfree/bin/python scripts/phone_preview.py "$@"
fi
# Double-click enables pairing. Explicit arguments choose a launch mode.
if [[ $# -eq 0 ]]; then
  set -- --lan
fi
exec .handsfree/bin/python server/server.py --open-panel "$@"
