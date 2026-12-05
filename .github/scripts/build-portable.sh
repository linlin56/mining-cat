#!/usr/bin/env bash
# Builds a portable MiningCat folder and archives it: MiningCat's files (stage-app.sh), an embedded Python with the
# base installed (requirements/base.txt: no PyTorch, no Whisper, no EasyOCR; Settings › Components installs them), FFmpeg
# (Windows, Linux), and this system's launcher at the root.
# Usage: build-portable.sh <windows|macos|linux> <version>
set -euo pipefail

PLATFORM="$1"
VERSION="$2"
PYTHON_VERSION="${PYTHON_VERSION:-3.14}"
FFMPEG_BRANCH="${FFMPEG_BRANCH:-8.1}"
ROOT="$(pwd)"
OUT="$ROOT/dist/MiningCat"

rm -rf "$ROOT/dist"
mkdir -p "$ROOT/dist"

echo "::group::MiningCat's files"
bash "$ROOT/.github/scripts/stage-app.sh" "$VERSION" "$ROOT/dist"
cp "$OUT/launchers/$PLATFORM/"* "$OUT/"
echo "::endgroup::"

echo "::group::Embedded Python $PYTHON_VERSION"
# uv installs python-build-standalone builds, which can be moved to another folder.
export UV_PYTHON_PREFERENCE=only-managed
# pip installs the base into this Python even when the user site-packages already has some of it.
export PYTHONNOUSERSITE=1
uv python install "$PYTHON_VERSION"
PY_FOUND="$(uv python find "$PYTHON_VERSION")"
PY_HOME="$("$PY_FOUND" -c 'import sys; print(sys.base_prefix)')"
if [ "$PLATFORM" = windows ]; then
  PY_HOME="$(cygpath -u "$PY_HOME")"
fi
cp -a "$PY_HOME" "$OUT/python"
# uv marks its Pythons as externally managed: without the marker, pip installs the components into this one.
find "$OUT/python" -name EXTERNALLY-MANAGED -delete
if [ "$PLATFORM" = windows ]; then
  PY="$OUT/python/python.exe"
else
  PY="$OUT/python/bin/python3"
fi
"$PY" -m ensurepip --upgrade
"$PY" -m pip install --upgrade pip
echo "::endgroup::"

echo "::group::The base (as make install-base)"
# --no-compile: no .pyc in the archive (Python writes them at the first launch), a third lighter.
PIP=("$PY" -m pip install --no-cache-dir --no-compile --no-warn-script-location)
"${PIP[@]}" -r "$OUT/requirements/base.txt"
"${PIP[@]}" --no-deps "owocr>=1.26.8"
find "$OUT/python" -name __pycache__ -type d -prune -exec rm -rf {} +
echo "::endgroup::"

echo "::group::FFmpeg"
# BtbN's shared builds: ffmpeg and ffprobe share their libraries instead of holding them twice.
BTBN="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
TMP="$ROOT/dist/tmp"
mkdir -p "$TMP"
case "$PLATFORM" in
  windows)
    name="ffmpeg-n${FFMPEG_BRANCH}-latest-win64-gpl-shared-${FFMPEG_BRANCH}"
    curl -fsSL -o "$TMP/ffmpeg.zip" "$BTBN/$name.zip"
    7z x -y -o"$TMP" "$TMP/ffmpeg.zip" > /dev/null
    mkdir -p "$OUT/ffmpeg/bin"
    cp "$TMP/$name/bin/ffmpeg.exe" "$TMP/$name/bin/ffprobe.exe" "$TMP/$name"/bin/*.dll "$OUT/ffmpeg/bin/"
    cp "$TMP/$name/LICENSE.txt" "$OUT/ffmpeg/"
    ;;
  linux)
    name="ffmpeg-n${FFMPEG_BRANCH}-latest-linux64-gpl-shared-${FFMPEG_BRANCH}"
    curl -fsSL -o "$TMP/ffmpeg.tar.xz" "$BTBN/$name.tar.xz"
    tar -xJf "$TMP/ffmpeg.tar.xz" -C "$TMP"
    mkdir -p "$OUT/ffmpeg/bin" "$OUT/ffmpeg/lib"
    cp "$TMP/$name/bin/ffmpeg" "$TMP/$name/bin/ffprobe" "$OUT/ffmpeg/bin/"
    cp -a "$TMP/$name"/lib/*.so* "$OUT/ffmpeg/lib/"
    cp "$TMP/$name/LICENSE.txt" "$OUT/ffmpeg/"
    ;;
  macos)
    # Martin Riedl's static builds for Apple Silicon (signed and notarized, so Gatekeeper lets them run), checked
    # against their SHA-256. The launcher prefers the user's FFmpeg (Homebrew's) when there is one.
    RIEDL="https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release"
    mkdir -p "$OUT/ffmpeg/bin"
    for tool in ffmpeg ffprobe; do
      url="$(curl -fsSL -o /dev/null -w '%{url_effective}' "$RIEDL/$tool.zip")"
      curl -fsSL -o "$TMP/$tool.zip" "$url"
      expected="$(curl -fsSL "$url.sha256" | cut -d' ' -f1)"
      actual="$(shasum -a 256 "$TMP/$tool.zip" | cut -d' ' -f1)"
      if [ "$expected" != "$actual" ]; then
        echo "::error::$tool.zip doesn't match its SHA-256 ($url)"; exit 1
      fi
      unzip -q -o "$TMP/$tool.zip" -d "$OUT/ffmpeg/bin"
      echo "$tool: $url"
    done
    chmod +x "$OUT/ffmpeg/bin/ffmpeg" "$OUT/ffmpeg/bin/ffprobe"
    codesign --verify --verbose "$OUT/ffmpeg/bin/ffmpeg"
    ;;
esac
rm -rf "$TMP"
echo "::endgroup::"

echo "::group::Archive"
cd "$ROOT/dist"
case "$PLATFORM" in
  windows) ASSET="MiningCat-$VERSION-windows-x64.zip"
           7z a -tzip -mx=5 "$ASSET" MiningCat > /dev/null ;;
  macos)   ASSET="MiningCat-$VERSION-macos-arm64.tar.gz"
           tar -czf "$ASSET" MiningCat ;;
  linux)   ASSET="MiningCat-$VERSION-linux-x64.tar.gz"
           tar -czf "$ASSET" MiningCat ;;
esac
SIZE=$(wc -c < "$ASSET")
echo "$ASSET: $((SIZE / 1024 / 1024)) MB"
echo "- $ASSET: $((SIZE / 1024 / 1024)) MB" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
if [ "$SIZE" -ge 2147483648 ]; then
  echo "::error::$ASSET is over GitHub's 2 GB limit for a release asset."
  exit 1
fi
echo "::endgroup::"
