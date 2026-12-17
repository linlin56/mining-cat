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
// MiningCat's port by default (the launcher's DEFAULT_PORT), the portable's too.
const DEFAULT_PORT = 5050;

function pythonOf(root) {
  const candidates = WINDOWS
    ? [path.join(root, ".venv", "Scripts", "python.exe"), path.join(root, "python", "python.exe")]
    : [path.join(root, ".venv", "bin", "python3"), path.join(root, "python", "bin", "python3")];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

// "3.14", the Python of a portable folder: python/lib/python3.14/ (macOS, Linux), python/python314.dll (Windows).
function pythonVersionOf(root) {
  const folder = path.join(root, "python");
  try {
    if (WINDOWS) {
      const dll = fs.readdirSync(folder).find((name) => /^python3\d+\.dll$/i.test(name));
      return dll ? `3.${dll.match(/^python3(\d+)/i)[1]}` : null;
    }
    const lib = fs.readdirSync(path.join(folder, "lib")).find((name) => /^python3\.\d+$/.test(name));
    return lib ? lib.slice("python".length) : null;
  } catch {
    return null;
  }
}

// Whether version `a` is newer than `b`, both of `parts` numbers ("v" first allowed, as updates.parse_version). False
// when either isn't one.
function newer(a, b, parts) {
  const parse = (v) => {
    const numbers = String(v ?? "")
      .trim()
      .replace(/^v/, "")
      .split(".");
    return numbers.length === parts && numbers.every((n) => /^\d+$/.test(n)) ? numbers.map(Number) : null;
  };
  const [x, y] = [parse(a), parse(b)];
  if (!x || !y) return false;
  const differ = x.findIndex((n, i) => n !== y[i]);
  return differ !== -1 && x[differ] > y[differ];
}

// Python ("3.15") and MiningCat ("0.10.2") versions.
const newerPython = (a, b) => newer(a, b, 2);
const newerVersion = (a, b) => newer(a, b, 3);

// The version of MiningCat's code in a portable folder (its VERSION file), or null.
function versionOf(root) {
  try {
    return fs.readFileSync(path.join(root, "VERSION"), "utf8").trim();
  } catch {
    return null;
  }
}

// Whether the runtime shipped in the app (`bundled`: { python, version }) should replace the one in `root`: its Python
// is newer, and its code isn't older than the code MiningCat's own updates installed there (never a downgrade).
function shouldReplace(root, bundled) {
  return newerPython(bundled.python, pythonVersionOf(root)) && !newerVersion(versionOf(root), bundled.version);
}

// The Python of the runtime shipped in the app, written by scripts/dist.sh.
function bundledPython() {
  try {
    return require("./package.json").miningcatPython ?? null;
  } catch {
    return null;
  }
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

// Unpacks the bundled portable release into `root`. What the release brings (python/, src/, ffmpeg/...) replaces the
// old; everything else moves into the new folder: my-data/, the import's backups, whatever MiningCat adds later. The
// old folder is only removed once the new one is in place.
async function install(archive, root) {
  if (!fs.existsSync(archive)) {
    throw new Error(`This build of the app has no MiningCat inside (${archive} is missing).`);
  }
  const staging = `${root}.installing`;
  const old = `${root}.old`;
  // Async: a former runtime with its components is thousands of files, the window would freeze.
  await fs.promises.rm(staging, { recursive: true, force: true });
  await fs.promises.rm(old, { recursive: true, force: true });
  fs.mkdirSync(staging, { recursive: true });
  await run(tar(), ["-xf", archive, "-C", staging], { windowsHide: true });
  // The archive holds one folder, MiningCat/.
  const fresh = path.join(staging, "MiningCat");
  if (fs.existsSync(root)) fs.renameSync(root, old);
  const moved = [];
  try {
    const released = new Set(fs.readdirSync(fresh));
    for (const name of fs.existsSync(old) ? fs.readdirSync(old) : []) {
      if (released.has(name)) continue;
      fs.renameSync(path.join(old, name), path.join(fresh, name));
      moved.push(name);
    }
    fs.renameSync(fresh, root);
  } catch (error) {
    // The data goes back to the old folder, and it back in place.
    for (const name of moved) fs.renameSync(path.join(fresh, name), path.join(old, name));
    if (fs.existsSync(old) && !fs.existsSync(root)) fs.renameSync(old, root);
    throw error;
  }
  await fs.promises.rm(old, { recursive: true, force: true });
  await fs.promises.rm(staging, { recursive: true, force: true });
  // Unpacked from a downloaded app, its files can carry the quarantine flag: the bundled Python isn't signed.
  if (MAC) await run("xattr", ["-dr", "com.apple.quarantine", root]).catch(() => {});
}

// Returns { root, python, installed }: MiningCat's folder and its interpreter, and what was installed first:
// "first" (the first launch), "python" (the runtime replaced: the app ships a newer Python), or null.
// The code itself isn't replaced by a newer app: MiningCat's own updates do that (they can't change Python).
async function prepare(app, say) {
  if (!app.isPackaged) {
    const root = process.env.MININGCAT_ROOT || path.resolve(__dirname, "..");
    const python = pythonOf(root);
    if (!python) throw new Error(`No Python in ${root}: create the .venv first (make install).`);
    return { root, python, installed: null };
  }
  const root = runtimeDir(app);
  const archive = path.join(process.resourcesPath, ARCHIVE);
  let done = null;
  if (!installed(root)) {
    say("First launch: installing MiningCat (about a minute)…");
    await install(archive, root);
    done = "first";
  } else if (shouldReplace(root, { python: bundledPython(), version: app.getVersion() })) {
    say("Installing a newer Python for MiningCat (about a minute)…");
    await install(archive, root);
    done = "python";
  }
  return { root, python: pythonOf(root), installed: done };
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

module.exports = {
  prepare,
  environment,
  command,
  install,
  tar,
  pythonVersionOf,
  newerPython,
  newerVersion,
  shouldReplace,
  DEFAULT_PORT,
};
