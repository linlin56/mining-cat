#!/usr/bin/env bash
# This builds the desktop app of a system, numbered as the MiningCat it ships, and records its Python version.
# The app uses that version to replace an installed runtime whose Python is older (see runtime.js).
# Usage: dist.sh <macos|windows|linux> [archive]
# The optional archive is described in fetch-runtime.sh, and without it the latest release is used.
set -euo pipefail

PLATFORM="$1"
DESKTOP="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DESKTOP"
bash scripts/fetch-runtime.sh "$@"
VERSION="$(cat "build/runtime-$PLATFORM.version")"

# The archive's Python is in MiningCat/python/lib/python3.X/ on macOS and Linux.
# On Windows, it is MiningCat/python/python3XX.dll.
case "$PLATFORM" in
  windows)
    ARCHIVE="build/runtime-windows.zip"
    if command -v unzip > /dev/null; then LIST=(unzip -Z1 "$ARCHIVE"); else LIST=(7z l -ba "$ARCHIVE"); fi
    python_library="$("${LIST[@]}" | grep -oiE 'python[/\\]python3[0-9]+\.dll' | head -n 1 || true)"
    digits="$(echo "$python_library" | grep -oE '3[0-9]+' | tail -n 1 || true)"
    PYTHON="${digits:+3.${digits#3}}"
    TARGET=--win ;;
  macos|linux)
    # With grep -m 1, tar stops at the first match instead of reading the whole archive.
    PYTHON="$(tar -tzf "build/runtime-$PLATFORM.tar.gz" | grep -m 1 -oE '^MiningCat/python/lib/python3\.[0-9]+/' || true)"
    PYTHON="${PYTHON#MiningCat/python/lib/python}"
    PYTHON="${PYTHON%/}"
    if [ "$PLATFORM" = macos ]; then TARGET=--mac; else TARGET=--linux; fi ;;
esac
if ! [[ "$PYTHON" =~ ^3\.[0-9]+$ ]]; then
  echo "The Python of the runtime wasn't found (got '$PYTHON')." >&2; exit 1
fi
echo "MiningCat $VERSION, Python $PYTHON"
# The Python is written as "python3.14" because the command line turns a bare 3.14 into a number, and 3.10 into 3.1.
npx electron-builder "$TARGET" --publish never \
  -c.extraMetadata.version="$VERSION" -c.extraMetadata.miningcatPython="python$PYTHON"
