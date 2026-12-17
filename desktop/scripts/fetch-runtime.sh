#!/usr/bin/env bash
# Puts the macOS portable release in desktop/build/runtime.tar.gz, to be shipped inside the app.
# Usage: fetch-runtime.sh [archive]
#   archive: a MiningCat-<version>-macos-arm64.tar.gz already built (.github/scripts/build-portable.sh macos <version>)
#   none:    the latest release's, downloaded from GitHub and checked against its SHA256SUMS.txt
set -euo pipefail

DESKTOP="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$DESKTOP/build/runtime.tar.gz"
mkdir -p "$DESKTOP/build"

if [ $# -ge 1 ]; then
  cp "$1" "$OUT"
  echo "Runtime: $1"
  exit 0
fi

REPO="linlin56/mining-cat"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
TAG="$(gh release view --repo "$REPO" --json tagName --jq .tagName)"
ASSET="MiningCat-${TAG#v}-macos-arm64.tar.gz"
gh release download "$TAG" --repo "$REPO" --pattern "$ASSET" --pattern SHA256SUMS.txt --dir "$TMP"
(cd "$TMP" && grep " $ASSET\$" SHA256SUMS.txt | shasum -a 256 -c -)
mv "$TMP/$ASSET" "$OUT"
echo "Runtime: $ASSET ($TAG)"
