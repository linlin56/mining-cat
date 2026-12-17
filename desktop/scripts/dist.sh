#!/usr/bin/env bash
# Builds the desktop app of a system, numbered as the MiningCat it ships, and noting its Python's version (the app
# replaces an installed runtime whose Python is older: runtime.js).
# Usage: dist.sh <macos|windows|linux> [archive]   (archive: see fetch-runtime.sh; none: the latest release's)
set -euo pipefail

PLATFORM="$1"
DESKTOP="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DESKTOP"
bash scripts/fetch-runtime.sh "$@"
VERSION="$(cat "build/runtime-$PLATFORM.version")"

# The Python of the archive: MiningCat/python/lib/python3.X/ (macOS, Linux), MiningCat/python/python3XX.dll (Windows).
case "$PLATFORM" in
  windows)
    ARCHIVE="build/runtime-windows.zip"
    if command -v unzip > /dev/null; then LIST=(unzip -Z1 "$ARCHIVE"); else LIST=(7z l -ba "$ARCHIVE"); fi
    dll="$("${LIST[@]}" | grep -oiE 'python[/\\]python3[0-9]+\.dll' | head -n 1 || true)"
    digits="$(echo "$dll" | grep -oE '3[0-9]+' | tail -n 1 || true)"
    PYTHON="${digits:+3.${digits#3}}"
    TARGET=--win ;;
  macos|linux)
    # grep -m 1: tar stops at the first match instead of reading the whole archive.
    PYTHON="$(tar -tzf "build/runtime-$PLATFORM.tar.gz" | grep -m 1 -oE '^MiningCat/python/lib/python3\.[0-9]+/' || true)"
    PYTHON="${PYTHON#MiningCat/python/lib/python}"
    PYTHON="${PYTHON%/}"
    if [ "$PLATFORM" = macos ]; then TARGET=--mac; else TARGET=--linux; fi ;;
esac
if ! [[ "$PYTHON" =~ ^3\.[0-9]+$ ]]; then
  echo "The Python of the runtime wasn't found (got '$PYTHON')." >&2; exit 1
fi
echo "MiningCat $VERSION, Python $PYTHON"
npx electron-builder "$TARGET" --publish never \
  -c.extraMetadata.version="$VERSION" -c.extraMetadata.miningcatPython="$PYTHON"
