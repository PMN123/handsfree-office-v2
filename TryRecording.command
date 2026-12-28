#!/usr/bin/env bash
# Preview a local file through the camera pipeline without opening the webcam.
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd)"
preset=swipes
if [[ "${1:-}" == "--guard" ]]; then
  preset=guard
  shift
fi
if [[ $# -gt 1 || "${1:-}" == "--help" ]]; then
  echo 'Usage: ./TryRecording.command [--guard] [video.mp4]'
  echo 'Without a file, plays the bundled swipes or the fist-and-pinch example.'
  [[ "${1:-}" == "--help" ]] && exit 0
  exit 2
fi
clip="${1:-$root/desktop/$preset.mp4}"
if [[ "$clip" != /* ]]; then
  clip="$PWD/$clip"
fi
set -- --mock-camera "$clip"
if [[ "$preset" == guard ]]; then
  set -- "$@" --require-fist
fi
exec "$root/HandsFree.command" "$@"
