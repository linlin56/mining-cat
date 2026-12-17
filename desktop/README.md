# MiningCat desktop

MiningCat in its own window: an Electron app that starts MiningCat's Python launcher and shows its pages, with no
terminal and no browser. Closing the window quits MiningCat. macOS (Apple Silicon), Windows (x64) and Linux (x86_64).

## Run it from the repository

Needs Node.js and the repository's `.venv` (`make install`).

```bash
cd desktop
npm install
npm start          # MININGCAT_ROOT=/other/checkout npm start to run another folder
```

## Build the app

```bash
npm run dist:mac      # dist/MiningCat-<version>-macos-arm64.dmg
npm run dist:win      # dist/MiningCat-<version>-windows-x64-setup.exe
npm run dist:linux    # dist/MiningCat-<version>-linux-x86_64.AppImage
bash scripts/dist.sh <macos|windows|linux> path/to/portable-archive   # around a portable archive built locally
```

Each app ships the portable release of its system (`scripts/fetch-runtime.sh`: the latest release's by default) and is
numbered as it. The CI builds and checks all three: Actions › Desktop › Run workflow (`.github/workflows/desktop.yml`).

At the first launch the app unpacks the portable release into the user's folder, and from then on everything happens
there, laid out exactly as the portable folder: in-app updates, components and `my-data/`. The app's own folder is
never written to.

| System | MiningCat (portable folder) | The app's files (`desktop.json`: port, window; `logs/`) |
| --- | --- | --- |
| macOS | `~/Library/Application Support/MiningCat/runtime/` | `~/Library/Application Support/MiningCat/` |
| Windows | `%APPDATA%\MiningCat\runtime\` | `%APPDATA%\MiningCat\` |
| Linux | `~/.local/share/MiningCat/runtime/` | `~/.config/MiningCat/` |

## Not signed

- macOS: ad-hoc signature only. The first time, macOS asks to allow the app in System Settings › Privacy & Security ›
  Open Anyway.
- Windows: SmartScreen warns about an unknown publisher (More info › Run anyway). The installer needs no
  administrator rights (it installs for the current user).
- Linux: the AppImage needs FUSE 2 (`libfuse2`, `libfuse2t64` on Ubuntu 24.04). Where Ubuntu forbids the user
  namespaces Chromium's sandbox needs (24.04 and later), the app turns that sandbox off: the pages it shows are
  MiningCat's own.
