# MiningCat app

The app is a window around MiningCat, made with Electron. It starts MiningCat and shows it, without a terminal or a
browser. Closing the window quits MiningCat. It works on Windows, macOS (Apple Silicon) and Linux.

## Try it from the code

You need Node.js and MiningCat installed in this folder (`make install`).

```bash
cd desktop
npm install
npm start
```

## Build it

```bash
npm run dist:mac
npm run dist:win
npm run dist:linux
```

The installer is in `dist/`. Each app holds the portable version of its system, from the latest release.
The CI builds the three of them on each pull request that changes the app, and with each release.

## How it works

The first time it opens, the app puts MiningCat in your user folder, laid out like the portable version. From then on,
MiningCat updates itself as usual, and your data stays in its `my-data/` folder.

If you used the portable version, the app offers to bring your `my-data/` over. It copies it and leaves the portable
folder as it was.

## Tests

```bash
npm test
```

## Not signed

The app isn't signed by Apple or Microsoft. The first time, macOS asks to allow it in System Settings, Privacy &
Security. Windows may show a warning: click More info, then Run anyway.
