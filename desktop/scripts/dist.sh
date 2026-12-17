#!/usr/bin/env bash
# Builds the desktop app of a system, numbered as the MiningCat it ships.
# Usage: dist.sh <macos|windows|linux> [archive]   (archive: see fetch-runtime.sh; none: the latest release's)
set -euo pipefail

PLATFORM="$1"
DESKTOP="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DESKTOP"
bash scripts/fetch-runtime.sh "$@"
VERSION="$(cat "build/runtime-$PLATFORM.version")"
case "$PLATFORM" in
  macos)   TARGET=--mac ;;
  windows) TARGET=--win ;;
  linux)   TARGET=--linux ;;
esac
npx electron-builder "$TARGET" --publish never -c.extraMetadata.version="$VERSION"
