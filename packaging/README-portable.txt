MiningCat — portable version
============================

Everything MiningCat needs to start is in this folder: there is nothing to install.

Start
  Windows : double-click MiningCat.bat
  macOS   : double-click MiningCat.command (the first time, if macOS refuses:
            System Settings › Privacy & Security › Open Anyway)
  Linux   : run ./MiningCat.sh

MiningCat opens in your browser at http://127.0.0.1:5050.
Keep the window that opens with it while you use MiningCat; close it to quit.

Components
  The large parts (Whisper to align and transcribe, some OCR engines, the Taigi
  and Qwen3 speech engines...) are installed when you need them: MiningCat
  offers them, or see Settings › Components.

Updates
  MiningCat offers new versions on its home page (or updates at launch, see
  Settings › User preferences). Only the files that changed are downloaded:
  your library, your settings and the components stay.

Your files are all in my-data/: copy it into the new folder if you move MiningCat.

Documentation: https://linlin56.github.io/mining-cat/
Licence: AGPL-3.0-or-later (see LICENSE). FFmpeg (ffmpeg folder) is under the
GPL; its source is at https://ffmpeg.org (builds: https://github.com/BtbN/FFmpeg-Builds
on Windows and Linux, https://ffmpeg.martin-riedl.de on macOS).
