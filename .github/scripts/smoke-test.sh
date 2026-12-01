#!/usr/bin/env bash
# Unpacks the portable archive in a fresh folder (as a user would), checks FFmpeg and the base, checks that MiningCat
# sees itself as a release, then starts the web interface and waits for it to answer.
# Usage: smoke-test.sh <windows|macos|linux>
set -euo pipefail

PLATFORM="$1"
ROOT="$(pwd)"
DIR="${RUNNER_TEMP:-/tmp}/miningcat-smoke"
rm -rf "$DIR" && mkdir -p "$DIR"

ASSET="$(ls "$ROOT"/dist/MiningCat-*)"
case "$PLATFORM" in
  windows) 7z x -y -o"$DIR" "$ASSET" > /dev/null
           PY="$DIR/MiningCat/python/python.exe" ;;
  *)       tar -xzf "$ASSET" -C "$DIR"
           PY="$DIR/MiningCat/python/bin/python3" ;;
esac

cd "$DIR/MiningCat"
export PYTHONPATH="$PWD/src"
# As the launchers: the archive's packages alone, not the runner's user site-packages.
export PYTHONNOUSERSITE=1
# The FFmpeg of the archive, ahead of the runner's.
export PATH="$PWD/ffmpeg/bin:$PATH"
test -x ffmpeg/bin/ffmpeg || test -x ffmpeg/bin/ffmpeg.exe || { echo "::error::The archive has no FFmpeg"; exit 1; }
ffmpeg -hide_banner -version | head -n 1
ffprobe -hide_banner -version | head -n 1

"$PY" - <<'PY'
import miningcat.interfaces.web, owocr, flask
from miningcat.infrastructure.system import components, updates
assert updates.is_release(), "MiningCat doesn't see itself as a release (VERSION, no .git)"
assert not components.installed(components.SPEECH), "Whisper isn't meant to be in the base"
print("base ok, version", updates.current_version())
PY

"$PY" -m miningcat.interfaces.web --port 5050 --no-browser > "$DIR/server.log" 2>&1 &
SERVER=$!
for _ in $(seq 1 120); do
  if curl -fs -o /dev/null http://127.0.0.1:5050/; then
    echo "The web interface answers on port 5050."
    kill "$SERVER" 2> /dev/null || true
    exit 0
  fi
  if ! kill -0 "$SERVER" 2> /dev/null; then
    break
  fi
  sleep 1
done

echo "::error::The web interface did not start. Server log:"
cat "$DIR/server.log"
kill "$SERVER" 2> /dev/null || true
exit 1
