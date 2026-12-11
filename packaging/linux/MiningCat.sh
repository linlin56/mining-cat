#!/usr/bin/env bash
# Starts MiningCat from this folder: it opens in the browser. Keep this terminal open while you use it.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
export PYTHONPATH="$PWD/src"
# Only the packages of this folder: not those pip installed for the user (pip install --user, an older MiningCat).
export PYTHONNOUSERSITE=1
# FFmpeg finds its libraries in ffmpeg/lib by itself (its RPATH, $ORIGIN/../lib): no LD_LIBRARY_PATH, which the
# browser MiningCat opens would inherit.
export PATH="$PWD/ffmpeg/bin:$PATH"
exec ./python/bin/python3 -m miningcat.interfaces.web --port 5050 "$@"
