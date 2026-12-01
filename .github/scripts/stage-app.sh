#!/usr/bin/env bash
# Stages MiningCat's own files for a release into <out>/MiningCat: the code and what it reads (no Python, no FFmpeg,
# no component), every system's launcher in launchers/, VERSION, and MANIFEST.txt listing them all. The portable
# archives start from it; the update archive is it alone, so an update only writes these files (see
# infrastructure/system/updates.py).
# Usage: stage-app.sh <version> <out>
set -euo pipefail

VERSION="$1"
OUT="$2/MiningCat"
ROOT="$(pwd)"

rm -rf "$OUT"
mkdir -p "$OUT"
# What MiningCat needs at runtime, from the commit being released (not the docs, the tests, the tooling): those of
# these paths the commit has, and every requirements*.txt.
PATHS=()
for path in src/miningcat LICENSE README.md CHANGELOG.md; do
  if git cat-file -e "HEAD:$path" 2> /dev/null; then PATHS+=("$path"); fi
done
while IFS= read -r path; do PATHS+=("$path"); done < <(git ls-tree --name-only HEAD | grep -E '^requirements.*\.txt$')
git archive --format=tar HEAD "${PATHS[@]}" | tar -x -C "$OUT"
echo "$VERSION" > "$OUT/VERSION"
printf '__version__ = "%s"\n' "$VERSION" > "$OUT/src/miningcat/_version.py"
for system in windows macos linux; do
  mkdir -p "$OUT/launchers/$system"
  cp "$ROOT/packaging/$system/"* "$OUT/launchers/$system/"
done
chmod +x "$OUT"/launchers/*/*.sh "$OUT"/launchers/*/*.command
cp "$ROOT/packaging/README-portable.txt" "$OUT/"
(cd "$OUT" && find . -type f ! -name MANIFEST.txt | sed 's|^\./||' | LC_ALL=C sort > MANIFEST.txt)
echo "Staged $(wc -l < "$OUT/MANIFEST.txt") files of MiningCat $VERSION"
