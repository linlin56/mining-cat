# MiningCat desktop (prototype, macOS)

MiningCat in its own window: an Electron app that starts MiningCat's Python launcher and shows its pages, with no
terminal and no browser. Closing the window quits MiningCat.

## Run it from the repository

Needs Node.js and the repository's `.venv` (`make install`).

```bash
cd desktop
npm install
npm start          # MININGCAT_ROOT=/other/checkout npm start to run another folder
```

## Build the app

```bash
npm run dist:mac                                   # the latest release's portable runtime, from GitHub
bash scripts/fetch-runtime.sh path/to/MiningCat-X.Y.Z-macos-arm64.tar.gz && npx electron-builder --mac
```

This produces `dist/MiningCat-<version>-arm64.dmg`. The app ships the portable release (`build/runtime.tar.gz`) and
unpacks it at the first launch into `~/Library/Application Support/MiningCat/runtime/`. From then on everything happens
there, laid out exactly as the portable folder: in-app updates, components and `my-data/`. The app bundle is never
written to. The app's own files, also in that folder, are `desktop.json` (port, window size) and `logs/miningcat.log`.

The app is not signed with an Apple identity (ad-hoc signature only): the first time, macOS asks to allow it in
System Settings › Privacy & Security › Open Anyway.
