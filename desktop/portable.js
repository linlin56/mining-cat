// This module brings a portable MiningCat's data, from its my-data/ folder, into the app's data.
// The data is copied and never moved, so the portable folder stays as it was.
// The app's data from before the import is kept aside in before-import-<date>/.
// The copy works as it is because MiningCat keeps its paths relative to my-data/ (see to_ref in config/paths.py).

const fs = require("node:fs");
const path = require("node:path");

const { answers } = require("./ports");
const { DEFAULT_PORT } = require("./runtime");

// The user's data is my-data/ plus the folders that older versions kept at the root.
// They match DATA_FOLDER and LEGACY_FOLDERS in src/miningcat/config/paths.py, which test/data.test.js checks.
const DATA_FOLDERS = ["my-data", "sources", "output", "library", "user"];
// The app's former data is put aside in a folder with this prefix.
const BACKUP_PREFIX = "before-import-";

// Only a MiningCat folder holds these launchers or this code folder.
const MARKERS = ["MiningCat.command", "MiningCat.bat", "MiningCat.sh", "src"];

// This lists a folder's entries with their exact case, since macOS and Windows find ~/Library when asked for "library".
function entries(folder) {
  try {
    return new Set(fs.readdirSync(folder));
  } catch {
    // A folder that can't be read holds no data to import.
    return new Set();
  }
}

// This returns the data folders of the portable MiningCat the user chose, as { source, folders }, or null.
// The user may choose the portable folder itself or its my-data/ folder, and my-data/ alone is enough.
// Older folder names such as library/ and user/ are common, so they are only taken from a folder with MARKERS.
function findData(chosen) {
  const source = path.basename(chosen) === "my-data" ? path.dirname(chosen) : chosen;
  const names = entries(source);
  const miningcat =
    MARKERS.some((name) => names.has(name)) &&
    (!names.has("src") || entries(path.join(source, "src")).has("miningcat"));
  const folders = DATA_FOLDERS.filter((name) => names.has(name) && (name === "my-data" || miningcat));
  return folders.includes("my-data") || (miningcat && folders.length) ? { source, folders } : null;
}

// The portable MiningCat must be closed while its database is copied, so this checks whether its port answers.
const portableRunning = () => answers(DEFAULT_PORT);

// This copies `folders` from `source` into `root`, and returns the folder holding the app's former data, or null.
async function importData(source, folders, root) {
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  let aside = path.join(root, `${BACKUP_PREFIX}${stamp}`);
  for (let attempt = 2; fs.existsSync(aside); attempt++) aside = path.join(root, `${BACKUP_PREFIX}${stamp}-${attempt}`);
  // These list the app's folders put aside and the portable's folders whose copy started.
  const moved = [];
  const copied = [];
  try {
    for (const name of DATA_FOLDERS) {
      if (!fs.existsSync(path.join(root, name))) continue;
      fs.mkdirSync(aside, { recursive: true });
      fs.renameSync(path.join(root, name), path.join(aside, name));
      moved.push(name);
    }
    for (const name of folders) {
      copied.push(name);
      await fs.promises.cp(path.join(source, name), path.join(root, name), {
        recursive: true,
        preserveTimestamps: true,
        verbatimSymlinks: true,
      });
    }
  } catch (error) {
    // On a folder in use or a full disk, the copied folders are removed and the app's data goes back in place.
    // A folder that was neither moved nor copied is the app's own and stays untouched.
    for (const name of copied) await fs.promises.rm(path.join(root, name), { recursive: true, force: true });
    for (const name of moved) fs.renameSync(path.join(aside, name), path.join(root, name));
    if (moved.length) await fs.promises.rm(aside, { recursive: true, force: true });
    throw error;
  }
  return moved.length ? aside : null;
}

module.exports = { findData, portableRunning, importData, DATA_FOLDERS, BACKUP_PREFIX };
