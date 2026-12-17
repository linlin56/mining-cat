// This is MiningCat's desktop app, which starts the Python launcher and shows its pages in a Chromium window.
// The launcher runs the local server and watches the pipe of its stdin with --watch-parent.
// Closing the window quits the app, and the launcher then stops the server however the app ended.

const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { app, BrowserWindow, Menu, dialog, session, shell } = require("electron");

const pages = require("./pages");
const portable = require("./portable");
const { HOST, answers, listenOnce, portFree } = require("./ports");
const runtime = require("./runtime");

const POLL_MS = 300;
const STOP_TIMEOUT_MS = 15 * 1000;
const LOG_LINES = 80;
// These are the only permissions MiningCat's pages may ask the browser for.
const ALLOWED_PERMISSIONS = new Set(["clipboard-sanitized-write", "clipboard-read", "fullscreen", "media"]);
// With MININGCAT_DESKTOP_SMOKE=1, the CI quits with code 0 once the home page loads, or with code 1 if it never does.
const SMOKE = process.env.MININGCAT_DESKTOP_SMOKE === "1";
const SMOKE_TIMEOUT_MS = 5 * 60 * 1000;
const DOCS_URL = "https://linlin56.github.io/mining-cat/";
// Every window keeps Node out of its pages and runs them in Chromium's sandbox.
const WEB_PREFERENCES = { contextIsolation: true, sandbox: true, nodeIntegration: false };

const LOGO = app.isPackaged
  ? path.join(process.resourcesPath, "miningcat.png")
  : path.join(__dirname, "..", "docs", "assets", "logo", "miningcat.png");
pages.setLogo(LOGO);

// This holds the launcher's process while it runs.
let server = null;
let port = null;
let mainWindow = null;
let quitting = false;
// This is true while the server is stopped on purpose for an import, so that its end is not reported as a crash.
let restarting = false;
let runtimeRoot = null;
let pythonPath = null;
const lastLines = [];

// The app keeps its own settings, the port and the window's bounds, apart from MiningCat's.
const settingsFile = () => path.join(app.getPath("userData"), "desktop.json");

function readSettings() {
  try {
    return JSON.parse(fs.readFileSync(settingsFile(), "utf8"));
  } catch (error) {
    // A missing file is the first launch, and an unreadable one is reported and then replaced by the defaults.
    if (error.code !== "ENOENT") console.warn(`The desktop settings couldn't be read: ${error.message}`);
    return {};
  }
}

function writeSettings(changes) {
  fs.mkdirSync(path.dirname(settingsFile()), { recursive: true });
  fs.writeFileSync(settingsFile(), JSON.stringify({ ...readSettings(), ...changes }, null, 2));
}

// The app reuses the port it chose the first time, which is MiningCat's default whenever that one is free.
// The pages' localStorage belongs to their origin, port included, so the port has to stay the same.
async function choosePort() {
  for (const candidate of [readSettings().port, runtime.DEFAULT_PORT].filter(Boolean)) {
    if (await portFree(candidate)) return candidate;
  }
  // Another MiningCat already uses that port, so any free port is taken and kept for the next launches.
  return listenOnce(0);
}

const origin = () => `http://${HOST}:${port}`;

function isMiningCat(url) {
  try {
    const parsed = new URL(url);
    return (
      parsed.protocol === "http:" &&
      ["127.0.0.1", "localhost"].includes(parsed.hostname) &&
      parsed.port === String(port)
    );
  } catch {
    // A URL that can't be parsed is not one of MiningCat's pages.
    return false;
  }
}

// This resolves once the server answers, and rejects if the launcher stopped in the meantime.
async function serverReady() {
  while (!(await answers(port))) {
    if (server === null) throw new Error("stopped");
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}

function showStatus(text) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (!mainWindow.webContents.getURL().startsWith("data:")) return;
  mainWindow.webContents
    .executeJavaScript(`document.getElementById("status").textContent = ${JSON.stringify(text)};`)
    .catch((error) => console.warn(`The loading page's status couldn't be updated: ${error.message}`));
}

function openLog() {
  const logsFolder = path.join(app.getPath("userData"), "logs");
  fs.mkdirSync(logsFolder, { recursive: true });
  const file = path.join(logsFolder, "miningcat.log");
  if (fs.existsSync(file)) fs.renameSync(file, `${file}.old`);
  return fs.createWriteStream(file);
}

function record(chunk, log) {
  log.write(chunk);
  if (!app.isPackaged) process.stdout.write(chunk);
  const lines = chunk
    .toString()
    .split(/\r?\n/)
    .filter((line) => line.trim());
  if (!lines.length) return;
  lastLines.push(...lines);
  lastLines.splice(0, lastLines.length - LOG_LINES);
  // The loading page only shows the last line of the chunk.
  const last = lines.at(-1);
  showStatus(last.length > 160 ? `${last.slice(0, 160)}…` : last);
}

// When the app ends, the launcher sees its parent gone and stops the server.
function killServer() {
  if (server === null) return;
  server.stdin.end();
  server.kill();
}

// In the CI's smoke test, the exit code tells whether MiningCat started.
function smokeEnd(code, why) {
  if (!SMOKE) return;
  console.log(`Smoke test: ${why}`);
  if (code !== 0) console.log(lastLines.join("\n"));
  quitting = true;
  // The server is stopped here because app.exit skips before-quit.
  killServer();
  app.exit(code);
}

// Ubuntu 24.04 and its derivatives forbid the unprivileged user namespaces that Chromium's sandbox needs.
// An AppImage can't ship the setuid helper that replaces them, so without this check the app doesn't open there.
// Turning the sandbox off is acceptable because the app only shows MiningCat's own pages.
function linuxSandboxBlocked() {
  if (process.platform !== "linux") return false;
  try {
    return fs.readFileSync("/proc/sys/kernel/apparmor_restrict_unprivileged_userns", "utf8").trim() === "1";
  } catch {
    // Kernels without this setting don't restrict the namespaces.
    return false;
  }
}

function startServer() {
  const log = openLog();
  const [file, args] = runtime.command(pythonPath, port);
  // The stdin pipe closes when this app is gone, and that stops MiningCat.
  // The windowsHide option hides Python's console window, which the processes it starts share.
  server = spawn(file, args, {
    cwd: runtimeRoot,
    env: runtime.environment(runtimeRoot),
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
  });
  server.stdout.on("data", (chunk) => record(chunk, log));
  server.stderr.on("data", (chunk) => record(chunk, log));
  server.on("exit", (code, signal) => {
    server = null;
    log.end();
    if (quitting || restarting) return;
    const reason = signal ? `It was stopped (${signal}).` : `It ended with code ${code}.`;
    smokeEnd(1, `MiningCat stopped. ${reason}`);
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.loadURL(pages.stopped(reason, lastLines.join("\n")));
  });
}

// This stops the server and resolves once it is gone.
// Closing the launcher's stdin makes it stop the server, wait for it, and then end (see process.watch_parent).
// Killing the launcher instead would end it at once on Windows while the server still holds the database open.
// The launcher is only killed if it hasn't stopped in time.
// The function then waits for the port, because the server holds it until its very end.
async function stopServer() {
  if (server !== null) {
    const stopping = server;
    await new Promise((resolve) => {
      const timer = setTimeout(() => stopping.kill(), STOP_TIMEOUT_MS);
      stopping.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });
      stopping.stdin.end();
    });
  }
  const deadline = Date.now() + STOP_TIMEOUT_MS;
  while (port !== null && !(await portFree(port)) && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}

// This shows the loading page until the server answers, and then loads `url`.
async function openWhenReady(url) {
  if (!mainWindow) return;
  await mainWindow.loadURL(pages.loading());
  try {
    await serverReady();
  } catch {
    // The launcher stopped, and its exit handler already shows why.
    return;
  }
  // A load that fails while the server restarts is retried by the did-fail-load handler.
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.loadURL(url).catch((error) => console.warn(`${url} didn't load: ${error.message}`));
  }
}

function createWindow() {
  const bounds = readSettings().bounds ?? { width: 1280, height: 860 };
  mainWindow = new BrowserWindow({
    ...bounds,
    minWidth: 720,
    minHeight: 500,
    title: "MiningCat",
    // Windows and Linux get the window's icon and a menu bar shown with Alt, since macOS has its own menu.
    ...(process.platform === "darwin" ? {} : { icon: LOGO, autoHideMenuBar: true }),
    show: !SMOKE,
    webPreferences: WEB_PREFERENCES,
  });
  mainWindow.on("close", () => writeSettings({ bounds: mainWindow.getBounds() }));
  // Closing the main window quits the app on every system, the game page's window included.
  mainWindow.on("closed", () => {
    mainWindow = null;
    app.quit();
  });
  // A page loaded while the server restarts after an update fails, so it is loaded again once the server answers.
  mainWindow.webContents.on("did-fail-load", (_event, code, _description, url, isMainFrame) => {
    if (isMainFrame && code !== -3 && isMiningCat(url) && server !== null) openWhenReady(url);
  });
  mainWindow.webContents.on("did-finish-load", () => {
    if (isMiningCat(mainWindow.webContents.getURL())) smokeEnd(0, "MiningCat's home page loaded.");
  });
}

// MiningCat's pages stay in the app, and the game page opens in a second window.
// The rest of the web opens in the user's browser.
function guardContents(contents) {
  contents.setWindowOpenHandler(({ url }) => {
    if (isMiningCat(url)) {
      return {
        action: "allow",
        overrideBrowserWindowOptions: {
          width: 1100,
          height: 800,
          webPreferences: WEB_PREFERENCES,
        },
      };
    }
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  contents.on("will-navigate", (event, url) => {
    if (isMiningCat(url) || url.startsWith("data:")) return;
    event.preventDefault();
    if (/^https?:/.test(url)) shell.openExternal(url);
  });
}

// This asks for a portable MiningCat's folder, copies its data into the app's, and returns whether it did.
// The server must be stopped first, because MiningCat's database is replaced.
async function importFromPortable() {
  const choice = await dialog.showOpenDialog(mainWindow, {
    title: "Choose the folder of your portable MiningCat",
    message:
      "Choose the folder of your portable MiningCat (the one with MiningCat.command, .bat or .sh, or its my-data folder).",
    properties: ["openDirectory"],
  });
  if (choice.canceled || !choice.filePaths.length) return false;
  const found = portable.findData(choice.filePaths[0]);
  if (!found || path.resolve(found.source) === path.resolve(runtimeRoot)) {
    await dialog.showMessageBox(mainWindow, {
      type: "warning",
      message: "No MiningCat data in this folder.",
      detail: "Choose the folder of your portable MiningCat: it holds a my-data folder.",
    });
    return false;
  }
  while (await portable.portableRunning()) {
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: "warning",
      message: "Your portable MiningCat is running.",
      detail: "Close it first (close its terminal window), so that its library is copied whole.",
      buttons: ["Try again", "Cancel"],
      defaultId: 0,
      cancelId: 1,
    });
    if (response === 1) return false;
  }
  showStatus("Copying your data from the portable MiningCat (a few minutes for a large library)…");
  try {
    const kept = await portable.importData(found.source, found.folders, runtimeRoot);
    await dialog.showMessageBox(mainWindow, {
      type: "info",
      message: "Your data is imported.",
      detail:
        "The portable folder is unchanged: you can delete it once you're happy with the app. " +
        "Components such as Whisper or the OCR engines are installed again from Settings › Components." +
        (kept ? `\n\nThe app's data from before the import is kept in ${kept}.` : ""),
    });
    return true;
  } catch (error) {
    await dialog.showMessageBox(mainWindow, {
      type: "error",
      message: "The data couldn't be imported: nothing changed.",
      detail: String(error.message || error),
    });
    return false;
  }
}

// The menu's import stops the server and starts it again on the imported data.
async function importFromMenu() {
  if (!runtimeRoot) return;
  const { response } = await dialog.showMessageBox(mainWindow, {
    type: "question",
    message: "Import the data of a portable MiningCat?",
    detail:
      "Its library, settings, words, books and videos replace the app's. The app's current data is kept aside, not deleted.",
    buttons: ["Choose its folder…", "Cancel"],
    defaultId: 0,
    cancelId: 1,
  });
  if (response === 1) return;
  restarting = true;
  await stopServer();
  await mainWindow.loadURL(pages.loading());
  await importFromPortable();
  restarting = false;
  startServer();
  await openWhenReady(`${origin()}/`);
}

// At the first launch, someone who used the portable version can take their data along.
async function offerImport() {
  const { response } = await dialog.showMessageBox(mainWindow, {
    type: "question",
    message: "Did you use the portable version of MiningCat?",
    detail:
      "Its library, settings, words, books and videos can be copied into the app. You can also do it later: File › Import from the portable version.",
    buttons: ["Import my data…", "Start fresh"],
    defaultId: 0,
    cancelId: 1,
  });
  if (response === 0) await importFromPortable();
}

function setMenu() {
  const mac = process.platform === "darwin";
  const importItem = {
    label: "Import from the Portable Version…",
    // From the repository, my-data/ is the developer's own and must not be replaced.
    enabled: app.isPackaged,
    click: () => importFromMenu(),
  };
  const template = [
    ...(mac ? [{ role: "appMenu" }] : []),
    { label: "File", submenu: [importItem, { type: "separator" }, mac ? { role: "close" } : { role: "quit" }] },
    { role: "editMenu" },
    { role: "viewMenu" },
    { role: "windowMenu" },
    {
      role: "help",
      submenu: [
        { label: "Documentation", click: () => shell.openExternal(DOCS_URL) },
        { type: "separator" },
        { label: "Open MiningCat's Folder", click: () => runtimeRoot && shell.openPath(runtimeRoot) },
        { label: "Open the Logs", click: () => shell.openPath(path.join(app.getPath("userData"), "logs")) },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function start() {
  createWindow();
  await mainWindow.loadURL(pages.loading());
  let installed;
  try {
    ({ root: runtimeRoot, python: pythonPath, installed } = await runtime.prepare(app, showStatus));
  } catch (error) {
    mainWindow.loadURL(pages.stopped("MiningCat couldn't be installed.", String(error.stack || error)));
    lastLines.push(String(error.stack || error));
    smokeEnd(1, "MiningCat couldn't be installed.");
    return;
  }
  if (installed === "first" && !SMOKE) await offerImport();
  port = await choosePort();
  writeSettings({ port });
  startServer();
  await openWhenReady(`${origin()}/`);
  if (installed === "python" && !SMOKE) {
    dialog.showMessageBox(mainWindow, {
      type: "info",
      message: "MiningCat now runs on a newer Python.",
      detail:
        "Your data is all there. If you used components (Whisper, the OCR engines, translation...), install them again in Settings › Components.",
    });
  }
}

if (linuxSandboxBlocked()) app.commandLine.appendSwitch("no-sandbox");

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!mainWindow) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  });

  app.on("web-contents-created", (_event, contents) => guardContents(contents));

  app.whenReady().then(() => {
    if (process.platform === "darwin" && !app.isPackaged && fs.existsSync(LOGO)) app.dock.setIcon(LOGO);
    session.defaultSession.setPermissionRequestHandler((contents, permission, callback) => {
      callback(isMiningCat(contents.getURL()) && ALLOWED_PERMISSIONS.has(permission));
    });
    session.defaultSession.setPermissionCheckHandler((_contents, permission, requestingOrigin) => {
      return isMiningCat(requestingOrigin) && ALLOWED_PERMISSIONS.has(permission);
    });
    setMenu();
    if (SMOKE) setTimeout(() => smokeEnd(1, "MiningCat didn't start in time."), SMOKE_TIMEOUT_MS);
    start();
  });

  app.on("before-quit", () => {
    quitting = true;
    killServer();
  });
}
