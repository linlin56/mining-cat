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
  execFileSync(runtime.tar(), ["-czf", file, "-C", build, "MiningCat"]);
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

test("whatever the release doesn't bring stays when the runtime is replaced", async () => {
  const root = installedRuntime();
  write(path.join(root, ".update", "pending.json"), "{}");
  await runtime.install(archive("3.15"), root);
  assert.strictEqual(read(path.join(root, ".update", "pending.json")), "{}");
});

test("the data folders are MiningCat's (src/miningcat/config/paths.py)", () => {
  const paths = read(path.join(__dirname, "..", "..", "src", "miningcat", "config", "paths.py"));
  const dataFolder = paths.match(/^DATA_FOLDER = "([^"]+)"/m)[1];
  const legacy = [...paths.match(/^LEGACY_FOLDERS = \(([^)]*)\)/m)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  assert.deepStrictEqual(portable.DATA_FOLDERS, [dataFolder, ...legacy]);
});

test("the data an import put aside stays when the runtime is replaced", async () => {
  const root = installedRuntime();
  write(
    path.join(root, `${portable.BACKUP_PREFIX}2026-12-17-10-00-00`, "my-data", "library", "miningcat.db"),
    "former",
  );
  await runtime.install(archive("3.15"), root);
  const kept = path.join(root, `${portable.BACKUP_PREFIX}2026-12-17-10-00-00`, "my-data", "library", "miningcat.db");
  assert.strictEqual(read(kept), "former");
});

test("MiningCat versions compare as MAJOR.MINOR.PATCH", () => {
  assert.ok(runtime.newerVersion("0.10.0", "0.9.5"));
  assert.ok(runtime.newerVersion("1.0.0", "0.99.99"));
  assert.ok(!runtime.newerVersion("0.9.0", "0.9.0"));
  assert.ok(!runtime.newerVersion("0.9.0", "0.10.0"));
  assert.ok(!runtime.newerVersion(null, "0.9.0"));
});

test("the runtime is replaced for a newer Python, never to bring older code", () => {
  const root = installedRuntime();
  write(path.join(root, "VERSION"), "1.5.0\n");
  assert.ok(runtime.shouldReplace(root, { python: "3.15", version: "1.5.0" }));
  assert.ok(runtime.shouldReplace(root, { python: "3.15", version: "1.6.0" }));
  // MiningCat's own updates went further than the app's code: kept, until an app as new comes.
  assert.ok(!runtime.shouldReplace(root, { python: "3.15", version: "1.4.0" }));
  // Same Python: the updates are enough.
  assert.ok(!runtime.shouldReplace(root, { python: "3.14", version: "1.6.0" }));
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
  assert.deepStrictEqual(portable.findData(source), found);
  assert.deepStrictEqual(portable.findData(path.join(source, "my-data")), found);
  assert.strictEqual(portable.findData(path.join(dir)), null);
});

test("a folder with library/ or user/ isn't a portable MiningCat without MiningCat's files", () => {
  // The home folder: ~/Library (found as "library" on macOS and Windows), ~/Documents...
  const home = path.join(dir, "home");
  fs.mkdirSync(path.join(home, "Library"), { recursive: true });
  fs.mkdirSync(path.join(home, "library"), { recursive: true }); // where the file system tells the cases apart
  fs.mkdirSync(path.join(home, "user"));
  fs.mkdirSync(path.join(home, "src"));
  assert.strictEqual(portable.findData(home), null);
  // A portable MiningCat from before my-data/: its launcher, its folders at the root.
  const old = path.join(dir, "MiningCat");
  write(path.join(old, "MiningCat.sh"), "");
  fs.mkdirSync(path.join(old, "library"));
  fs.mkdirSync(path.join(old, "user"));
  assert.deepStrictEqual(portable.findData(old), { source: old, folders: ["library", "user"] });
});

test("the import copies the portable's data, and keeps the app's aside", async () => {
  const root = installedRuntime();
  const source = path.join(dir, "portable");
  write(path.join(source, "my-data", "user", "settings.json"), "portable settings");
  const kept = await portable.importData(source, ["my-data"], root);
  assert.strictEqual(read(path.join(root, "my-data", "user", "settings.json")), "portable settings");
  assert.ok(!fs.existsSync(path.join(root, "my-data", "library")));
  assert.strictEqual(read(path.join(kept, "my-data", "library", "miningcat.db")), "user db");
  assert.ok(fs.existsSync(path.join(kept, "sources")));
  assert.strictEqual(read(path.join(source, "my-data", "user", "settings.json")), "portable settings");
  // Imported again in the same second: another folder aside.
  const again = await portable.importData(source, ["my-data"], root);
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
    await assert.rejects(portable.importData(source, ["my-data"], root));
  } finally {
    fs.chmodSync(unreadable, 0o644);
  }
  assert.deepStrictEqual(fs.readdirSync(root).sort(), ["my-data", "python", "sources", "src"]);
  assert.strictEqual(read(path.join(root, "my-data", "library", "miningcat.db")), "user db");
});

test("an import whose data can't be put aside changes nothing", async (t) => {
  const root = installedRuntime();
  const source = path.join(dir, "portable");
  write(path.join(source, "my-data", "user", "settings.json"), "portable settings");
  // sources/ is in use (Windows): my-data/ was already put aside.
  const rename = fs.renameSync;
  t.mock.method(fs, "renameSync", (from, to) => {
    if (path.basename(from) === "sources" && path.basename(path.dirname(to)).startsWith(portable.BACKUP_PREFIX)) {
      throw Object.assign(new Error("EBUSY: resource busy"), { code: "EBUSY" });
    }
    return rename(from, to);
  });
  await assert.rejects(portable.importData(source, ["my-data"], root));
  t.mock.restoreAll();
  assert.deepStrictEqual(fs.readdirSync(root).sort(), ["my-data", "python", "sources", "src"]);
  assert.strictEqual(read(path.join(root, "my-data", "library", "miningcat.db")), "user db");
});
