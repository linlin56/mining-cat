// MiningCat's desktop app: starts MiningCat's Python launcher (which runs the local server) and shows its pages in
// its own Chromium window. Closing the window quits the app, and the server with it: the launcher watches the pipe
// of its stdin (--watch-parent) and stops when this process is gone, however it went.

const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { app, BrowserWindow, session, shell } = require("electron");

const pages = require("./pages");
const runtime = require("./runtime");

const HOST = "127.0.0.1";
// The port MiningCat uses by default. The page's own data (localStorage) belongs to its origin, port included: the app
// keeps the port it found free the first time.
const PREFERRED_PORT = 5050;
const POLL_MS = 300;
const LOG_LINES = 80;
// What MiningCat's pages may ask the browser for.
const ALLOWED_PERMISSIONS = new Set(["clipboard-sanitized-write", "clipboard-read", "fullscreen", "media"]);
// MININGCAT_DESKTOP_SMOKE=1 (the CI): quit once MiningCat's home page has loaded, with code 0, or 1 when it can't.
const SMOKE = process.env.MININGCAT_DESKTOP_SMOKE === "1";
const SMOKE_TIMEOUT_MS = 5 * 60 * 1000;

const LOGO = app.isPackaged
  ? path.join(process.resourcesPath, "miningcat.png")
  : path.join(__dirname, "..", "docs", "assets", "logo", "miningcat.png");

let server = null; // the launcher's process
let port = null;
let mainWindow = null;
let quitting = false;
const lastLines = [];

// The app's own settings (not MiningCat's): the port and the window's place.
const settingsFile = () => path.join(app.getPath("userData"), "desktop.json");

function readSettings() {
  try {
    return JSON.parse(fs.readFileSync(settingsFile(), "utf8"));
  } catch {
    return {};
  }
}

function writeSettings(changes) {
  fs.mkdirSync(path.dirname(settingsFile()), { recursive: true });
  fs.writeFileSync(settingsFile(), JSON.stringify({ ...readSettings(), ...changes }, null, 2));
}

function portFree(candidate) {
  return new Promise((resolve) => {
    const probe = net.createServer();
    probe.once("error", () => resolve(false));
    probe.listen(candidate, HOST, () => probe.close(() => resolve(true)));
  });
}

async function choosePort() {
  const known = readSettings().port;
  for (const candidate of [known, PREFERRED_PORT].filter(Boolean)) {
    if (await portFree(candidate)) return candidate;
  }
  // Taken (another MiningCat runs there): any free port, kept for the next launches.
  const any = await new Promise((resolve) => {
    const probe = net.createServer();
    probe.listen(0, HOST, () => {
      const chosen = probe.address().port;
      probe.close(() => resolve(chosen));
    });
  });
  return any;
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
    return false;
  }
}

// Resolves once the server answers (any HTTP answer), rejects if the launcher stopped meanwhile.
function serverReady() {
  return new Promise((resolve, reject) => {
    const attempt = () => {
      if (server === null) {
        reject(new Error("stopped"));
        return;
      }
      const request = http.get(`${origin()}/`, (response) => {
        response.resume();
        resolve();
      });
      request.on("error", () => setTimeout(attempt, POLL_MS));
      request.setTimeout(2000, () => request.destroy());
    };
    attempt();
  });
}

function showStatus(text) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (!mainWindow.webContents.getURL().startsWith("data:")) return;
  mainWindow.webContents
    .executeJavaScript(`document.getElementById("status").textContent = ${JSON.stringify(text)};`)
    .catch(() => {});
}

function openLog() {
  const dir = path.join(app.getPath("userData"), "logs");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, "miningcat.log");
  if (fs.existsSync(file)) fs.renameSync(file, `${file}.old`);
  return fs.createWriteStream(file);
}

function record(chunk, log) {
  log.write(chunk);
  if (!app.isPackaged) process.stdout.write(chunk);
  for (const line of chunk.toString().split(/\r?\n/)) {
    if (!line.trim()) continue;
    lastLines.push(line);
    if (lastLines.length > LOG_LINES) lastLines.shift();
    showStatus(line.length > 160 ? `${line.slice(0, 160)}…` : line);
  }
}

// The CI's check: the exit code says whether MiningCat started.
function smokeEnd(code, why) {
  if (!SMOKE) return;
  console.log(`Smoke test: ${why}`);
  if (code !== 0) console.log(lastLines.join("\n"));
  quitting = true;
  if (server !== null) {
    server.stdin.end();
    server.kill();
  }
  app.exit(code);
}

// Ubuntu 24.04 and its derivatives forbid the unprivileged user namespaces Chromium's sandbox needs, and an AppImage
// can't ship the setuid helper that replaces them: without this, the app doesn't open at all there. The pages it shows
// are MiningCat's own (the rest of the web opens in the user's browser).
function linuxSandboxBlocked() {
  if (process.platform !== "linux") return false;
  try {
    return fs.readFileSync("/proc/sys/kernel/apparmor_restrict_unprivileged_userns", "utf8").trim() === "1";
  } catch {
    return false;
  }
}

function startServer(root, python) {
  const log = openLog();
  const [file, args] = runtime.command(python, port);
  // stdin stays a pipe: its end closing (this app gone) stops MiningCat.
  // windowsHide: no console window for Python, nor for the processes it starts (they share its hidden console).
  server = spawn(file, args, {
    cwd: root,
    env: runtime.environment(root),
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
  });
  server.stdout.on("data", (chunk) => record(chunk, log));
  server.stderr.on("data", (chunk) => record(chunk, log));
  server.on("exit", (code, signal) => {
    server = null;
    log.end();
    if (quitting) return;
    const reason = signal ? `It was stopped (${signal}).` : `It ended with code ${code}.`;
    smokeEnd(1, `MiningCat stopped. ${reason}`);
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.loadURL(pages.stopped(LOGO, reason, lastLines.join("\n")));
  });
}

// Shows the loading page until the server answers, then `url`.
async function openWhenReady(url) {
  if (!mainWindow) return;
  await mainWindow.loadURL(pages.loading(LOGO));
  try {
    await serverReady();
  } catch {
    return; // the launcher stopped: its exit handler shows why
  }
  // A failed load (the server restarting) goes through did-fail-load.
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.loadURL(url).catch(() => {});
}

function createWindow() {
  const bounds = readSettings().bounds ?? { width: 1280, height: 860 };
  mainWindow = new BrowserWindow({
    ...bounds,
    minWidth: 720,
    minHeight: 500,
    title: "MiningCat",
    // Windows and Linux: the window's icon, and the menu bar only when Alt is pressed (macOS has its own menu).
    ...(process.platform === "darwin" ? {} : { icon: LOGO, autoHideMenuBar: true }),
    show: !SMOKE,
    webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false },
  });
  mainWindow.on("close", () => writeSettings({ bounds: mainWindow.getBounds() }));
  // The main window is MiningCat: closing it quits, the game page's window too, on macOS as well.
  mainWindow.on("closed", () => {
    mainWindow = null;
    app.quit();
  });
  // The server restarts after an update made from the home page: a page loaded meanwhile fails. Wait, then load it.
  mainWindow.webContents.on("did-fail-load", (_event, code, _description, url, isMainFrame) => {
    if (isMainFrame && code !== -3 && isMiningCat(url) && server !== null) openWhenReady(url);
  });
  mainWindow.webContents.on("did-finish-load", () => {
    if (isMiningCat(mainWindow.webContents.getURL())) smokeEnd(0, "MiningCat's home page loaded.");
  });
}

// Every window: MiningCat's pages stay in the app (the game page opens in a second window), the rest of the web
// opens in the user's browser.
function guardContents(contents) {
  contents.setWindowOpenHandler(({ url }) => {
    if (isMiningCat(url)) {
      return {
        action: "allow",
        overrideBrowserWindowOptions: {
          width: 1100,
          height: 800,
          webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false },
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

async function start() {
  createWindow();
  await mainWindow.loadURL(pages.loading(LOGO));
  let root;
  let python;
  try {
    ({ root, python } = await runtime.prepare(app, showStatus));
  } catch (error) {
    mainWindow.loadURL(pages.stopped(LOGO, "MiningCat couldn't be installed.", String(error.stack || error)));
    lastLines.push(String(error.stack || error));
    smokeEnd(1, "MiningCat couldn't be installed.");
    return;
  }
  port = await choosePort();
  writeSettings({ port });
  startServer(root, python);
  await openWhenReady(`${origin()}/`);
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
    if (SMOKE) setTimeout(() => smokeEnd(1, "MiningCat didn't start in time."), SMOKE_TIMEOUT_MS);
    start();
  });

  app.on("before-quit", () => {
    quitting = true;
    if (server !== null) {
      server.stdin.end(); // the launcher sees its parent gone and stops the server
      server.kill("SIGTERM");
    }
  });
}
