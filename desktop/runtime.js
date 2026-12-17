// Where MiningCat's Python side lives, and how to start it.
//
// From the repository (npm start): the repository itself, with its .venv (or a portable python/ folder).
// Packaged: the portable release, shipped in the app as runtime.tar.gz and unpacked at the first launch into the
// user's folder (~/Library/Application Support/MiningCat/runtime). The app bundle is never written to: the in-app
// updates, the components (pip) and my-data/ all go to that copy, laid out exactly as the portable folder.

const fs = require("node:fs");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");

const run = promisify(execFile);

const LAUNCHER_MODULE = "miningcat.interfaces.web";
// The flag that makes the launcher stop with this app (src/miningcat/interfaces/web/process.py).
const WATCH_PARENT = "--watch-parent";
// Where Homebrew puts FFmpeg: an app opened from the Finder doesn't get the shell's PATH.
const SYSTEM_BIN = ["/opt/homebrew/bin", "/usr/local/bin"];

function pythonOf(root) {
  const candidates = [path.join(root, ".venv", "bin", "python3"), path.join(root, "python", "bin", "python3")];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

function installed(root) {
  return fs.existsSync(path.join(root, "src", "miningcat")) && pythonOf(root) !== null;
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
  await run("tar", ["-xzf", archive, "-C", staging]);
  // The archive holds one folder, MiningCat/.
  fs.rmSync(root, { recursive: true, force: true });
  fs.renameSync(path.join(staging, "MiningCat"), root);
  fs.rmSync(staging, { recursive: true, force: true });
  // Unpacked from a downloaded app, its files can carry the quarantine flag: the bundled Python isn't signed.
  await run("xattr", ["-dr", "com.apple.quarantine", root]).catch(() => {});
}

// Returns { root, python }: MiningCat's folder and its interpreter, installed first when needed.
async function prepare(app, say) {
  if (!app.isPackaged) {
    const root = process.env.MININGCAT_ROOT || path.resolve(__dirname, "..");
    const python = pythonOf(root);
    if (!python) throw new Error(`No Python in ${root}: create the .venv first (make install).`);
    return { root, python };
  }
  const root = path.join(app.getPath("userData"), "runtime");
  if (!installed(root)) await install(path.join(process.resourcesPath, "runtime.tar.gz"), root, say);
  return { root, python: pythonOf(root) };
}

function environment(root) {
  const env = { ...process.env };
  // MiningCat's own packages, not those pip installed for the user (as the portable launchers).
  env.PYTHONPATH = path.join(root, "src");
  env.PYTHONNOUSERSITE = "1";
  env.PYTHONUNBUFFERED = "1";
  const dirs = [...SYSTEM_BIN, ...(env.PATH || "/usr/bin:/bin:/usr/sbin:/sbin").split(path.delimiter)];
  // The user's FFmpeg when there is one (Homebrew's), else the one in the folder.
  const hasFfmpeg = dirs.some(
    (dir) => fs.existsSync(path.join(dir, "ffmpeg")) && fs.existsSync(path.join(dir, "ffprobe")),
  );
  if (!hasFfmpeg) dirs.unshift(path.join(root, "ffmpeg", "bin"));
  env.PATH = [...new Set(dirs)].join(path.delimiter);
  return env;
}

// The launcher's command line: it updates MiningCat when the user chose it, then runs the server.
function command(python, port) {
  return [python, ["-m", LAUNCHER_MODULE, "--port", String(port), "--no-browser", WATCH_PARENT]];
}

module.exports = { prepare, environment, command };
