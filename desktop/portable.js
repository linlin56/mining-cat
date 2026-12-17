// Brings the data of a portable MiningCat (its my-data/ folder) into the app's: the library, the settings, the words,
// the books and videos. Copied, never moved: the portable folder stays as it was. The app's data before the import is
// kept aside in before-import-<date>/.
// The paths MiningCat keeps are relative to my-data/ (config/paths.py, to_ref): the copy works as it is.

const fs = require("node:fs");
const path = require("node:path");

const { answers } = require("./ports");
const { DEFAULT_PORT } = require("./runtime");

// The user's data: my-data/, and the folders the versions before it kept at the root (DATA_FOLDER and LEGACY_FOLDERS
// of src/miningcat/config/paths.py; test/data.test.js checks they match).
const DATA_FOLDERS = ["my-data", "sources", "output", "library", "user"];
// Where the app's former data is put aside.
const BACKUP_PREFIX = "before-import-";

// What only a MiningCat folder holds: its launchers, or its code.
const MARKERS = ["MiningCat.command", "MiningCat.bat", "MiningCat.sh", "src"];

// The entries of a folder, with their exact case (macOS and Windows find "library" when asked, for ~/Library).
function entries(folder) {
  try {
    return new Set(fs.readdirSync(folder));
  } catch {
    return new Set();
  }
}

// The data folders of a portable MiningCat chosen by the user (its folder, or its my-data/ folder), as
// { source, folders }, or null when it isn't one. my-data/ is enough; the folders of the versions before it (library/,
// user/...) are common names, only taken from a folder that is MiningCat's (MARKERS), never from the home folder.
function findData(chosen) {
  const source = path.basename(chosen) === "my-data" ? path.dirname(chosen) : chosen;
  const names = entries(source);
  const miningcat =
    MARKERS.some((name) => names.has(name)) &&
    (!names.has("src") || entries(path.join(source, "src")).has("miningcat"));
  const folders = DATA_FOLDERS.filter((name) => names.has(name) && (name === "my-data" || miningcat));
  return folders.includes("my-data") || (miningcat && folders.length) ? { source, folders } : null;
}

// Whether a MiningCat answers on the portable's port: it must be closed while its database is copied.
const portableRunning = () => answers(DEFAULT_PORT);

// Copies `folders` from `source` into `root`. Returns the folder where the app's former data was put, or null.
async function importData(source, folders, root) {
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  let aside = path.join(root, `${BACKUP_PREFIX}${stamp}`);
  for (let n = 2; fs.existsSync(aside); n++) aside = path.join(root, `${BACKUP_PREFIX}${stamp}-${n}`);
  const moved = []; // the app's folders put aside
  const copied = []; // the portable's folders whose copy started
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
    // A folder in use (Windows), a full disk...: what was copied goes, the app's data goes back in place. A folder
    // neither moved nor copied is the app's own, untouched.
    for (const name of copied) await fs.promises.rm(path.join(root, name), { recursive: true, force: true });
    for (const name of moved) fs.renameSync(path.join(aside, name), path.join(root, name));
    if (moved.length) await fs.promises.rm(aside, { recursive: true, force: true });
    throw error;
  }
  return moved.length ? aside : null;
}

module.exports = { findData, portableRunning, importData, DATA_FOLDERS, BACKUP_PREFIX };
