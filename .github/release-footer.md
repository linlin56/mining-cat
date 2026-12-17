---

### Download

**The app** (the simplest: MiningCat in its own window, nothing else to install):

| System | File |
|---|---|
| Windows 10/11 (64-bit) | `MiningCat-…-windows-x64-setup.exe` |
| macOS (Apple Silicon) | `MiningCat-…-macos-arm64.dmg` |
| Linux (64-bit) | `MiningCat-…-linux-x86_64.AppImage` |

**Or the portable version** (a folder to unzip, MiningCat opens in your browser):

| System | File |
|---|---|
| Windows 10/11 (64-bit) | `MiningCat-…-windows-x64.zip` |
| macOS (Apple Silicon) | `MiningCat-…-macos-arm64.tar.gz` |
| Linux (64-bit) | `MiningCat-…-linux-x64.tar.gz` |

Unzip it and start **MiningCat.bat** (Windows), **MiningCat.command** (macOS) or **MiningCat.sh** (Linux). Whisper, the OCR engines and the other large parts are installed from MiningCat when you need them (Settings › Components).

Already have MiningCat? It offers this version on its home page and only downloads what changed (`…-update.tar.gz`), in the app as in the portable version. Moving from the portable version to the app? The app offers to import your data at its first launch (or File › Import from the Portable Version).

- **Windows:** if SmartScreen warns about the file, choose *More info → Run anyway*.
- **macOS:** MiningCat isn't signed by Apple: the first time, click *Open Anyway* in System Settings › Privacy & Security. For the portable version you can also run `xattr -dr com.apple.quarantine ~/Downloads/MiningCat` in Terminal once (adjust the path to where you unzipped it).
- **Linux:** make the AppImage executable (`chmod +x`). It needs FUSE 2 (`libfuse2`, or `libfuse2t64` on Ubuntu 24.04).

Prefer running from source? See [the documentation](https://linlin56.github.io/mining-cat/).

### Community

Questions, ideas or bugs? Join our [Discord server](https://discord.gg/w7kRrq6BVS)!
