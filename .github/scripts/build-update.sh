#!/usr/bin/env bash
# Builds the update archive of a release: MiningCat's files alone (stage-app.sh), the same for every system. A
# portable MiningCat downloads it to update in place (infrastructure/system/updates.py: update_release).
# Usage: build-update.sh <version>
set -euo pipefail

VERSION="$1"
ROOT="$(pwd)"
rm -rf "$ROOT/dist" && mkdir -p "$ROOT/dist/stage"
bash "$ROOT/.github/scripts/stage-app.sh" "$VERSION" "$ROOT/dist/stage"
tar -czf "$ROOT/dist/MiningCat-$VERSION-update.tar.gz" -C "$ROOT/dist/stage" MiningCat
rm -rf "$ROOT/dist/stage"
echo "- MiningCat-$VERSION-update.tar.gz: $(( $(wc -c < "$ROOT/dist/MiningCat-$VERSION-update.tar.gz") / 1024 )) KB" \
  >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
