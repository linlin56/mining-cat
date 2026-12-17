#!/usr/bin/env bash
# This puts the portable release of a system in desktop/build/, to be shipped inside the app.
# The release is saved as runtime-macos.tar.gz, runtime-linux.tar.gz or runtime-windows.zip.
# Its version is saved in runtime-<platform>.version.
# Usage: fetch-runtime.sh <macos|windows|linux> [archive]
# The optional archive is one already built by .github/scripts/build-portable.sh <platform> <version>.
# Without it, the latest release is downloaded from GitHub and checked against its SHA256SUMS.txt.
set -euo pipefail

PLATFORM="$1"
DESKTOP="$(cd "$(dirname "$0")/.." && pwd)"
case "$PLATFORM" in
  macos)   SUFFIX="macos-arm64.tar.gz"; EXT="tar.gz" ;;
  linux)   SUFFIX="linux-x64.tar.gz";   EXT="tar.gz" ;;
  windows) SUFFIX="windows-x64.zip";    EXT="zip" ;;
  *) echo "Unknown platform: $PLATFORM (macos, windows or linux)" >&2; exit 1 ;;
esac
OUT="$DESKTOP/build/runtime-$PLATFORM.$EXT"
mkdir -p "$DESKTOP/build"

if [ $# -ge 2 ]; then
  cp "$2" "$OUT"
  # The archive is named MiningCat-<version>-<suffix>.
  name="$(basename "$2")"
  version="${name#MiningCat-}"
  echo "${version%-"$SUFFIX"}" > "$DESKTOP/build/runtime-$PLATFORM.version"
  echo "Runtime: $2"
  exit 0
fi

REPO="linlin56/mining-cat"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
TAG="$(gh release view --repo "$REPO" --json tagName --jq .tagName)"
ASSET="MiningCat-${TAG#v}-$SUFFIX"
gh release download "$TAG" --repo "$REPO" --pattern "$ASSET" --pattern SHA256SUMS.txt --dir "$TMP"
expected="$(awk -v asset="$ASSET" '$2 == asset {print $1}' "$TMP/SHA256SUMS.txt")"
if command -v sha256sum > /dev/null; then
  actual="$(sha256sum "$TMP/$ASSET" | cut -d' ' -f1)"
else
  actual="$(shasum -a 256 "$TMP/$ASSET" | cut -d' ' -f1)"
fi
if [ -z "$expected" ] || [ "$expected" != "$actual" ]; then
  echo "$ASSET doesn't match its SHA-256" >&2; exit 1
fi
mv "$TMP/$ASSET" "$OUT"
echo "${TAG#v}" > "$DESKTOP/build/runtime-$PLATFORM.version"
echo "Runtime: $ASSET ($TAG)"
