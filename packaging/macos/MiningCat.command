#!/bin/bash
# Starts MiningCat from this folder: it opens in the browser. Keep this window open while you use it.
cd "$(dirname "$0")" || exit 1
# Downloaded files are quarantined by macOS, and the bundled Python isn't signed.
xattr -dr com.apple.quarantine . 2> /dev/null
export PYTHONPATH="$PWD/src"
# Only the packages of this folder: not those pip installed for the user (pip install --user, an older MiningCat).
export PYTHONNOUSERSITE=1
# The user's FFmpeg when there is one (Homebrew's), else the one in this folder.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v ffmpeg > /dev/null || ! command -v ffprobe > /dev/null; then
  export PATH="$PWD/ffmpeg/bin:$PATH"
fi
exec ./python/bin/python3 -m miningcat.interfaces.web --port 5050 "$@"
