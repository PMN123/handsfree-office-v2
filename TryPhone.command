#!/usr/bin/env bash
# Double-click in Finder to choose a temporary simulator for local Preview.
set -euo pipefail
cd "$(dirname "$0")"
exec ./HandsFree.command --preview-phone "$@"
