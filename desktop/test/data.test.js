// The runtime's install (data kept when it's replaced) and the import of a portable MiningCat's data, on folders in a
// temporary directory. `npm test`.

const assert = require("node:assert");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test, beforeEach, afterEach } = require("node:test");

const portable = require("../portable");
const runtime = require("../runtime");

const WINDOWS = process.platform === "win32";
// As runtime.js: on Windows, System32's tar (Git's, often first in the PATH, takes "D:" for a host).
const TAR = WINDOWS ? path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe") : "tar";

let dir;

function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}

const read = (file) => fs.readFileSync(file, "utf8");

// The Python `version` ("3.14") of a portable folder, laid out as on this system: python/lib/python3.14/ on macOS and
// Linux, python/python314.dll on Windows.
function addPython(root, version) {
  if (WINDOWS) write(path.join(root, "python", `python${version.replace(".", "")}.dll`), "");
  else fs.mkdirSync(path.join(root, "python", "lib", `python${version}`, "site-packages"), { recursive: true });
}

// A portable archive (MiningCat/ inside) of a release on Python `python`.
function archive(python) {
  const build = path.join(dir, "build");
  write(path.join(build, "MiningCat", "src", "miningcat", "code.py"), "new");
  addPython(path.join(build, "MiningCat"), python);
  const file = path.join(dir, "runtime.tar.gz");
  execFileSync(TAR, ["-czf", file, "-C", build, "MiningCat"]);
  return file;
}

// An installed runtime on Python 3.14, with the user's data.
function installedRuntime() {
  const root = path.join(dir, "runtime");
  write(path.join(root, "src", "miningcat", "code.py"), "old");
  addPython(root, "3.14");
  write(path.join(root, "my-data", "library", "miningcat.db"), "user db");
  fs.mkdirSync(path.join(root, "sources"));
  return root;
}

beforeEach(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "miningcat-desktop-"));
});

afterEach(() => {
  fs.rmSync(dir, { recursive: true, force: true });
});

test("Python versions compare by major then minor", () => {
  assert.ok(runtime.newerPython("3.15", "3.14"));
  assert.ok(runtime.newerPython("4.0", "3.14"));
  assert.ok(!runtime.newerPython("3.14", "3.14"));
  assert.ok(!runtime.newerPython("3.9", "3.14"));
  assert.ok(!runtime.newerPython(null, "3.14"));
});

test("a new runtime replaces the old one, and the user's data moves into it", async () => {
  const root = installedRuntime();
  assert.strictEqual(runtime.pythonVersionOf(root), "3.14");
  await runtime.install(archive("3.15"), root);
  assert.strictEqual(runtime.pythonVersionOf(root), "3.15");
  assert.strictEqual(read(path.join(root, "src", "miningcat", "code.py")), "new");
  assert.strictEqual(read(path.join(root, "my-data", "library", "miningcat.db")), "user db");
  assert.ok(fs.existsSync(path.join(root, "sources")), "the folders of the versions before my-data/ stay too");
  assert.ok(!fs.existsSync(`${root}.old`) && !fs.existsSync(`${root}.installing`));
});

test("an install that fails changes nothing", async () => {
  const root = installedRuntime();
  await assert.rejects(runtime.install(path.join(dir, "missing.tar.gz"), root));
  assert.strictEqual(read(path.join(root, "my-data", "library", "miningcat.db")), "user db");
  assert.strictEqual(runtime.pythonVersionOf(root), "3.14");
});

test("the portable's data is found from its folder or its my-data folder", () => {
  const source = path.join(dir, "portable");
  write(path.join(source, "my-data", "user", "settings.json"), "{}");
  const found = { source, folders: ["my-data"] };
  assert.deepStrictEqual(portable.findData(source, runtime.DATA_FOLDERS), found);
  assert.deepStrictEqual(portable.findData(path.join(source, "my-data"), runtime.DATA_FOLDERS), found);
  assert.strictEqual(portable.findData(path.join(dir), runtime.DATA_FOLDERS), null);
});

test("the import copies the portable's data, and keeps the app's aside", async () => {
  const root = installedRuntime();
  const source = path.join(dir, "portable");
  write(path.join(source, "my-data", "user", "settings.json"), "portable settings");
  const kept = await portable.importData(source, ["my-data"], root, runtime.DATA_FOLDERS);
  assert.strictEqual(read(path.join(root, "my-data", "user", "settings.json")), "portable settings");
  assert.ok(!fs.existsSync(path.join(root, "my-data", "library")));
  assert.strictEqual(read(path.join(kept, "my-data", "library", "miningcat.db")), "user db");
  assert.ok(fs.existsSync(path.join(kept, "sources")));
  assert.strictEqual(read(path.join(source, "my-data", "user", "settings.json")), "portable settings");
  // Imported again in the same second: another folder aside.
  const again = await portable.importData(source, ["my-data"], root, runtime.DATA_FOLDERS);
  assert.notStrictEqual(again, kept);
});

// Windows has no unreadable file for chmod to make.
test("an import that fails halfway puts the app's data back", { skip: WINDOWS }, async () => {
  const root = installedRuntime();
  const source = path.join(dir, "portable");
  const unreadable = path.join(source, "my-data", "user", "settings.json");
  write(unreadable, "portable settings");
  fs.chmodSync(unreadable, 0o000);
  try {
    await assert.rejects(portable.importData(source, ["my-data"], root, runtime.DATA_FOLDERS));
  } finally {
    fs.chmodSync(unreadable, 0o644);
  }
  assert.deepStrictEqual(fs.readdirSync(root).sort(), ["my-data", "python", "sources", "src"]);
  assert.strictEqual(read(path.join(root, "my-data", "library", "miningcat.db")), "user db");
});
