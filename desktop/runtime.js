// This module finds MiningCat's Python side and knows how to start it.
//
// From the repository with npm start, the runtime is the repository with its .venv or a portable python/ folder.
// A packaged app ships the portable release of its system as runtime.tar.gz, or runtime.zip on Windows.
// That release is unpacked at the first launch into the user's folder, which runtimeDir returns.
// The app's own folder is never written to, so the updates, the components and my-data/ all go to that copy.

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");

const run = promisify(execFile);

const WINDOWS = process.platform === "win32";
const MAC = process.platform === "darwin";
const LAUNCHER_MODULE = "miningcat.interfaces.web";
// This flag makes the launcher stop with this app, as src/miningcat/interfaces/web/process.py describes.
const WATCH_PARENT = "--watch-parent";
// Homebrew puts FFmpeg in these folders, which an app opened from the Finder doesn't get in its PATH.
const HOMEBREW_BIN = ["/opt/homebrew/bin", "/usr/local/bin"];
const ARCHIVE = WINDOWS ? "runtime.zip" : "runtime.tar.gz";
// This is the launcher's DEFAULT_PORT, which the portable version uses too.
const DEFAULT_PORT = 5050;

function pythonOf(root) {
  const candidates = WINDOWS
    ? [path.join(root, ".venv", "Scripts", "python.exe"), path.join(root, "python", "python.exe")]
    : [path.join(root, ".venv", "bin", "python3"), path.join(root, "python", "bin", "python3")];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

// This returns the Python version of a portable folder, such as "3.14", or null when there is none.
// It reads python/lib/python3.14/ on macOS and Linux, and python/python314.dll on Windows.
function pythonVersionOf(root) {
  const folder = path.join(root, "python");
  try {
    if (WINDOWS) {
      const library = fs.readdirSync(folder).find((name) => /^python3\d+\.dll$/i.test(name));
      return library ? `3.${library.match(/^python3(\d+)/i)[1]}` : null;
    }
    const libraryFolder = fs.readdirSync(path.join(folder, "lib")).find((name) => /^python3\.\d+$/.test(name));
    return libraryFolder ? libraryFolder.slice("python".length) : null;
  } catch {
    // A folder without python/ has no Python to report.
    return null;
  }
}

// This tells whether `candidate` is a newer version than `reference`, both made of `parts` numbers.
// A leading "v" is allowed as in updates.parse_version, and anything that isn't a version gives false.
function newer(candidate, reference, parts) {
  const parse = (version) => {
    const numbers = String(version ?? "")
      .trim()
      .replace(/^v/, "")
      .split(".");
    return numbers.length === parts && numbers.every((number) => /^\d+$/.test(number)) ? numbers.map(Number) : null;
  };
  const [candidateNumbers, referenceNumbers] = [parse(candidate), parse(reference)];
  if (!candidateNumbers || !referenceNumbers) return false;
  const differ = candidateNumbers.findIndex((number, index) => number !== referenceNumbers[index]);
  return differ !== -1 && candidateNumbers[differ] > referenceNumbers[differ];
}

// Python versions look like "3.15", and MiningCat versions look like "0.10.2".
const newerPython = (candidate, reference) => newer(candidate, reference, 2);
const newerVersion = (candidate, reference) => newer(candidate, reference, 3);

// This returns the version of MiningCat's code in a portable folder from its VERSION file, or null.
function versionOf(root) {
  try {
    return fs.readFileSync(path.join(root, "VERSION"), "utf8").trim();
  } catch {
    // A runtime without a VERSION file has no known version.
    return null;
  }
}

// This tells whether the runtime shipped in the app should replace the one in `root`.
// The `bundled` argument holds the shipped runtime's python and version.
// The shipped Python must be newer, and its code must not be older than what MiningCat's updates installed.
function shouldReplace(root, bundled) {
  return newerPython(bundled.python, pythonVersionOf(root)) && !newerVersion(versionOf(root), bundled.version);
}

// This returns the Python of the runtime shipped in the app, which scripts/dist.sh writes in package.json.
function bundledPython() {
  try {
    // The value is written as "python3.14" so that it stays a string, as scripts/dist.sh explains.
    return String(require("./package.json").miningcatPython ?? "").replace(/^python/, "") || null;
  } catch {
    // Without a readable package.json, the shipped Python is unknown and the runtime is not replaced.
    return null;
  }
}

function installed(root) {
  return fs.existsSync(path.join(root, "src", "miningcat")) && pythonOf(root) !== null;
}

// The portable folder is unpacked in ~/Library/Application Support/MiningCat/runtime on macOS.
// It goes in %APPDATA%\MiningCat\runtime on Windows.
// On Linux it goes in the data folder, ~/.local/share/MiningCat/runtime, rather than in ~/.config.
function runtimeDir(app) {
  if (process.platform === "linux") {
    const data = process.env.XDG_DATA_HOME || path.join(os.homedir(), ".local", "share");
    return path.join(data, "MiningCat", "runtime");
  }
  return path.join(app.getPath("userData"), "runtime");
}

// The system's tar is bsdtar on macOS and Windows, which reads .zip files too, and GNU tar on Linux.
// On Windows, System32's tar is used because another one first in the PATH, such as Git's, can't read a .zip file.
function tar() {
  return WINDOWS ? path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe") : "tar";
}

// This unpacks the bundled portable release into `root`.
// What the release brings, such as python/, src/ and ffmpeg/, replaces the old copies.
// Everything else moves into the new folder, including my-data/ and the import's backups.
// The old folder is only removed once the new one is in place.
async function install(archive, root) {
  if (!fs.existsSync(archive)) {
    throw new Error(`This build of the app has no MiningCat inside (${archive} is missing).`);
  }
  const staging = `${root}.installing`;
  const old = `${root}.old`;
  // These removals are asynchronous because a former runtime holds thousands of files and the window would freeze.
  await fs.promises.rm(staging, { recursive: true, force: true });
  await fs.promises.rm(old, { recursive: true, force: true });
  fs.mkdirSync(staging, { recursive: true });
  await run(tar(), ["-xf", archive, "-C", staging], { windowsHide: true });
  // The archive holds a single folder named MiningCat.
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
    // The data goes back to the old folder, and the old folder goes back in place.
    for (const name of moved) fs.renameSync(path.join(fresh, name), path.join(old, name));
    if (fs.existsSync(old) && !fs.existsSync(root)) fs.renameSync(old, root);
    throw error;
  }
  await fs.promises.rm(old, { recursive: true, force: true });
  await fs.promises.rm(staging, { recursive: true, force: true });
  // Files unpacked from a downloaded app can carry the quarantine flag, and the bundled Python isn't signed.
  if (MAC) {
    await run("xattr", ["-dr", "com.apple.quarantine", root]).catch((error) =>
      console.warn(`The quarantine flag couldn't be removed: ${error.message}`),
    );
  }
}

// This returns MiningCat's folder as root, its interpreter as python, and what it just installed as installed.
// The installed value is "first" at the first launch, "python" when a newer Python was installed, or null.
// A newer app doesn't replace the code itself, because MiningCat's own updates do that.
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
  // MiningCat uses its own packages and ignores those pip installed for the user, as the portable launchers do.
  env.PYTHONPATH = path.join(root, "src");
  env.PYTHONNOUSERSITE = "1";
  env.PYTHONUNBUFFERED = "1";
  // Windows spells the variable Path, and the copy above lost the case-insensitivity of process.env.
  const pathKey = Object.keys(env).find((key) => key.toUpperCase() === "PATH") ?? "PATH";
  const current = (env[pathKey] || (WINDOWS ? "" : "/usr/bin:/bin:/usr/sbin:/sbin")).split(path.delimiter);
  delete env[pathKey];
  const bundled = path.join(root, "ffmpeg", "bin");
  let folders;
  if (MAC) {
    // Like MiningCat.command, this prefers the user's FFmpeg from Homebrew and falls back on the bundled one.
    folders = [...HOMEBREW_BIN, ...current];
    const found = folders.some(
      (folder) => fs.existsSync(path.join(folder, "ffmpeg")) && fs.existsSync(path.join(folder, "ffprobe")),
    );
    if (!found) folders.unshift(bundled);
  } else {
    // Like MiningCat.bat and MiningCat.sh, this puts the bundled FFmpeg first.
    folders = [bundled, ...current];
  }
  env[WINDOWS ? "Path" : "PATH"] = [...new Set(folders.filter(Boolean))].join(path.delimiter);
  return env;
}

// The launcher updates MiningCat when the user asked for it, and then runs the server.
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
