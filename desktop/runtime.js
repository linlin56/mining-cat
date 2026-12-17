// Where MiningCat's Python side lives, and how to start it.
//
// From the repository (npm start): the repository itself, with its .venv (or a portable python/ folder).
// Packaged: the portable release of this system, shipped in the app (runtime.tar.gz, runtime.zip on Windows) and
// unpacked at the first launch into the user's folder (runtimeDir). The app's own folder is never written to: the
// in-app updates, the components (pip) and my-data/ all go to that copy, laid out exactly as the portable folder.

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");

const run = promisify(execFile);

const WINDOWS = process.platform === "win32";
const MAC = process.platform === "darwin";
const LAUNCHER_MODULE = "miningcat.interfaces.web";
// The flag that makes the launcher stop with this app (src/miningcat/interfaces/web/process.py).
const WATCH_PARENT = "--watch-parent";
// Where Homebrew puts FFmpeg: an app opened from the Finder doesn't get the shell's PATH.
const HOMEBREW_BIN = ["/opt/homebrew/bin", "/usr/local/bin"];
const ARCHIVE = WINDOWS ? "runtime.zip" : "runtime.tar.gz";

function pythonOf(root) {
  const candidates = WINDOWS
    ? [path.join(root, ".venv", "Scripts", "python.exe"), path.join(root, "python", "python.exe")]
    : [path.join(root, ".venv", "bin", "python3"), path.join(root, "python", "bin", "python3")];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

function installed(root) {
  return fs.existsSync(path.join(root, "src", "miningcat")) && pythonOf(root) !== null;
}

// The unpacked portable folder: ~/Library/Application Support/MiningCat/runtime on macOS, %APPDATA%\MiningCat\runtime
// on Windows, and on Linux the data folder (~/.local/share/MiningCat/runtime) rather than ~/.config.
function runtimeDir(app) {
  if (process.platform === "linux") {
    const data = process.env.XDG_DATA_HOME || path.join(os.homedir(), ".local", "share");
    return path.join(data, "MiningCat", "runtime");
  }
  return path.join(app.getPath("userData"), "runtime");
}

// The system's tar: bsdtar on macOS and Windows (it reads .zip too), GNU tar on Linux. On Windows, System32's, not
// one another program put first in the PATH (Git's can't read a .zip).
function tar() {
  return WINDOWS ? path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe") : "tar";
}

// Unpacks the bundled portable release into `root`. `say` shows progress on the loading page.
async function install(archive, root, say) {
  if (!fs.existsSync(archive)) {
    throw new Error(`This build of the app has no MiningCat inside (${archive} is missing).`);
  }
  say("First launch: installing MiningCat (about a minute)…");
  const staging = `${root}.installing`;
  fs.rmSync(staging, { recursive: true, force: true });
  fs.mkdirSync(staging, { recursive: true });
  await run(tar(), ["-xf", archive, "-C", staging], { windowsHide: true });
  // The archive holds one folder, MiningCat/.
  fs.rmSync(root, { recursive: true, force: true });
  fs.renameSync(path.join(staging, "MiningCat"), root);
  fs.rmSync(staging, { recursive: true, force: true });
  // Unpacked from a downloaded app, its files can carry the quarantine flag: the bundled Python isn't signed.
  if (MAC) await run("xattr", ["-dr", "com.apple.quarantine", root]).catch(() => {});
}

// Returns { root, python }: MiningCat's folder and its interpreter, installed first when needed.
async function prepare(app, say) {
  if (!app.isPackaged) {
    const root = process.env.MININGCAT_ROOT || path.resolve(__dirname, "..");
    const python = pythonOf(root);
    if (!python) throw new Error(`No Python in ${root}: create the .venv first (make install).`);
    return { root, python };
  }
  const root = runtimeDir(app);
  if (!installed(root)) await install(path.join(process.resourcesPath, ARCHIVE), root, say);
  return { root, python: pythonOf(root) };
}

function environment(root) {
  const env = { ...process.env };
  // MiningCat's own packages, not those pip installed for the user (as the portable launchers).
  env.PYTHONPATH = path.join(root, "src");
  env.PYTHONNOUSERSITE = "1";
  env.PYTHONUNBUFFERED = "1";
  // Windows spells it Path: the copy above lost the case-insensitivity of process.env.
  const pathKey = Object.keys(env).find((key) => key.toUpperCase() === "PATH") ?? "PATH";
  const current = (env[pathKey] || (WINDOWS ? "" : "/usr/bin:/bin:/usr/sbin:/sbin")).split(path.delimiter);
  delete env[pathKey];
  const bundled = path.join(root, "ffmpeg", "bin");
  let dirs;
  if (MAC) {
    // As MiningCat.command: the user's FFmpeg when there is one (Homebrew's), else the one in the folder.
    dirs = [...HOMEBREW_BIN, ...current];
    const found = dirs.some(
      (dir) => fs.existsSync(path.join(dir, "ffmpeg")) && fs.existsSync(path.join(dir, "ffprobe")),
    );
    if (!found) dirs.unshift(bundled);
  } else {
    // As MiningCat.bat and MiningCat.sh: the folder's FFmpeg first.
    dirs = [bundled, ...current];
  }
  env[WINDOWS ? "Path" : "PATH"] = [...new Set(dirs.filter(Boolean))].join(path.delimiter);
  return env;
}

// The launcher's command line: it updates MiningCat when the user chose it, then runs the server.
function command(python, port) {
  return [python, ["-m", LAUNCHER_MODULE, "--port", String(port), "--no-browser", WATCH_PARENT]];
}

module.exports = { prepare, environment, command };
