// Brings the data of a portable MiningCat (its my-data/ folder) into the app's: the library, the settings, the words,
// the books and videos. Copied, never moved: the portable folder stays as it was. The app's data before the import is
// kept aside in before-import-<date>/.
// The paths MiningCat keeps are relative to my-data/ (config/paths.py, to_ref): the copy works as it is.

const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");

// The port the portable MiningCat uses by default: it must be closed while its database is copied.
const PORTABLE_PORT = 5050;

// The data folders of a portable MiningCat chosen by the user (its folder, or its my-data/ folder), as
// { source, folders }, or null when there is none.
function findData(chosen, dataFolders) {
  const source = path.basename(chosen) === "my-data" ? path.dirname(chosen) : chosen;
  const folders = dataFolders.filter((name) => fs.existsSync(path.join(source, name)));
  return folders.length ? { source, folders } : null;
}

// Whether a MiningCat answers on the portable's port.
function portableRunning() {
  return new Promise((resolve) => {
    const request = http.get(`http://127.0.0.1:${PORTABLE_PORT}/`, (response) => {
      response.resume();
      resolve(true);
    });
    request.on("error", () => resolve(false));
    request.setTimeout(2000, () => {
      request.destroy();
      resolve(false);
    });
  });
}

// Copies `folders` from `source` into `root`. Returns the folder where the app's former data was put, or null.
async function importData(source, folders, root, dataFolders) {
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
  let aside = path.join(root, `before-import-${stamp}`);
  for (let n = 2; fs.existsSync(aside); n++) aside = path.join(root, `before-import-${stamp}-${n}`);
  let kept = null;
  for (const name of dataFolders) {
    if (!fs.existsSync(path.join(root, name))) continue;
    fs.mkdirSync(aside, { recursive: true });
    fs.renameSync(path.join(root, name), path.join(aside, name));
    kept = aside;
  }
  try {
    for (const name of folders) {
      await fs.promises.cp(path.join(source, name), path.join(root, name), {
        recursive: true,
        preserveTimestamps: true,
        verbatimSymlinks: true,
      });
    }
  } catch (error) {
    // Half copied (a full disk...): the app's former data goes back in place.
    for (const name of dataFolders) fs.rmSync(path.join(root, name), { recursive: true, force: true });
    if (kept) {
      for (const name of fs.readdirSync(kept)) fs.renameSync(path.join(kept, name), path.join(root, name));
      fs.rmdirSync(kept);
    }
    throw error;
  }
  return kept;
}

module.exports = { findData, portableRunning, importData, PORTABLE_PORT };
