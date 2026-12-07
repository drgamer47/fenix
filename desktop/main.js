// Fenix desktop app: starts the Python backend, shows its window, and lives in the system tray.
const { app, BrowserWindow, Tray, Menu, globalShortcut, session, safeStorage, ipcMain, nativeImage, shell, dialog, Notification } = require("electron");
const { autoUpdater } = require("electron-updater");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const PORT = Number(process.env.FENIX_PORT || 47321);  // override only for testing (the backend reads it too)
const URL = `http://127.0.0.1:${PORT}/`;
const HOTKEY = "Control+Alt+Space";  // talk to Fenix from any app
const DATA_DIR = app.getPath("userData");  // %APPDATA%\Fenix: settings, log, encrypted keys
const KEYS_FILE = path.join(DATA_DIR, "keys.json");
const ICON = app.isPackaged ? path.join(process.resourcesPath, "phoenix.ico") : path.join(__dirname, "..", "web", "phoenix.ico");

let win = null, tray = null, backend = null, settingsWin = null, quitting = false;
let updateReady = null, updateStatus = "";  // version downloaded and waiting to install; last check result

// One Fenix at a time: a second launch just shows the existing window.
if (!app.requestSingleInstanceLock()) { app.quit(); }
app.on("second-instance", () => showWindow());

// ---------- keys (encrypted with your Windows account via safeStorage) ----------
function loadKeys() {
  try {
    const raw = JSON.parse(fs.readFileSync(KEYS_FILE, "utf8"));
    const out = {};
    for (const [k, v] of Object.entries(raw)) out[k] = safeStorage.decryptString(Buffer.from(v, "base64"));
    return out;
  } catch { return {}; }
}
function saveKeys(keys) {
  const raw = {};
  for (const [k, v] of Object.entries(keys)) if (v) raw[k] = safeStorage.encryptString(v).toString("base64");
  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.writeFileSync(KEYS_FILE, JSON.stringify(raw, null, 2));
}

// ---------- backend ----------
function backendCommand() {
  if (app.isPackaged) return { cmd: path.join(process.resourcesPath, "backend", "fenix-backend.exe"), args: ["--managed"] };
  const src = path.join(__dirname, "..");  // running from source: use the project's virtualenv
  return { cmd: path.join(src, ".venv", "Scripts", "python.exe"), args: [path.join(src, "app.py"), "--managed"] };
}

function startBackend() {
  const keys = loadKeys();
  const env = { ...process.env, FENIX_DATA_DIR: DATA_DIR, FENIX_PARENT_PID: String(process.pid) };
  if (keys.anthropic) env.ANTHROPIC_API_KEY = keys.anthropic;
  if (keys.aerodatabox) env.AERODATABOX_API_KEY = keys.aerodatabox;
  if (keys.haUrl) env.HA_URL = keys.haUrl;
  if (keys.haToken) env.HA_TOKEN = keys.haToken;
  const { cmd, args } = backendCommand();
  backend = spawn(cmd, args, { env, windowsHide: true, stdio: "ignore" });
  backend.on("exit", (code) => {
    backend = null;
    if (!quitting) dialog.showErrorBox("Fenix stopped", `The Fenix backend exited (code ${code}). Details are in ${path.join(DATA_DIR, "fenix.log")}.`);
  });
}

function stopBackend() {
  if (backend) { backend.kill(); backend = null; }
}

function getJSON(p, timeout = 2000) {
  return new Promise((resolve, reject) => {
    const req = http.get(URL + p, { timeout }, (res) => {
      let body = ""; res.on("data", (c) => (body += c));
      res.on("end", () => { try { resolve(JSON.parse(body)); } catch (e) { reject(e); } });
    });
    req.on("error", reject); req.on("timeout", () => req.destroy(new Error("timeout")));
  });
}

async function waitForBackend(seconds = 60) {
  const end = Date.now() + seconds * 1000;
  while (Date.now() < end) {
    try { return await getJSON("api/setup"); } catch { await new Promise((r) => setTimeout(r, 300)); }
  }
  throw new Error("The Fenix backend didn't start.");
}

async function restartBackend() {
  quitting = true; stopBackend(); quitting = false;
  await new Promise((r) => setTimeout(r, 800));
  startBackend();
  await waitForBackend();
  if (win) win.loadURL(URL);
}

// ---------- windows ----------
function createWindow() {
  // Full screen with no title bar (so no minimize/close buttons). Alt+F4 hides Fenix to the tray;
  // Alt+Tab or the Windows key switches away; Ctrl+Alt+Space or the tray icon brings it back.
  win = new BrowserWindow({
    fullscreen: true, frame: false, minimizable: false, maximizable: false,
    title: "Fenix", icon: ICON, backgroundColor: "#0e0907", autoHideMenuBar: true, show: false,
    // backgroundThrottling off keeps the "Fenix"/"Captain" listener running while the window is hidden
    webPreferences: { backgroundThrottling: false, contextIsolation: true, preload: path.join(__dirname, "main-preload.js") },
  });
  win.loadURL(URL);
  win.once("ready-to-show", () => win.show());
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  win.on("close", (e) => {  // closing hides to the tray so the hotkey keeps working; Quit is in the tray menu
    if (!quitting) { e.preventDefault(); win.hide(); }
  });
  win.on("hide", () => setTimeout(installUpdateIfIdle, 3000));  // a waiting update installs once you're done
}

// ---------- automatic updates (GitHub Releases) ----------
const UPDATE_LOG = path.join(DATA_DIR, "updater.log");
function updateLog(...parts) {
  try { fs.appendFileSync(UPDATE_LOG, `${new Date().toISOString()} ${parts.join(" ")}\n`); } catch {}
}

function setupUpdates() {
  if (!app.isPackaged) return;  // running from source: nothing to update
  autoUpdater.logger = { info: (m) => updateLog("INFO", m), warn: (m) => updateLog("WARN", m), error: (m) => updateLog("ERROR", m), debug: () => {} };
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;  // quitting Fenix also installs a waiting update
  autoUpdater.on("update-not-available", () => { updateStatus = "Fenix is up to date"; updateTray(); });
  autoUpdater.on("download-progress", (p) => { updateStatus = `Downloading update... ${Math.round(p.percent)}%`; updateTray(); });
  autoUpdater.on("error", (e) => { updateStatus = "Update check failed"; updateTray(); updateLog("ERROR", e && e.message); });
  autoUpdater.on("update-downloaded", (info) => {
    updateReady = info.version; updateStatus = ""; updateTray();
    if (!installUpdateIfIdle() && Notification.isSupported()) {
      new Notification({ title: "Fenix update ready", icon: ICON,
        body: `Version ${info.version} installs when Fenix is hidden (Alt+F4) or idle for 10 minutes, or choose "Restart to update" in the tray.` }).show();
    }
  });
  checkForUpdates();
  setInterval(checkForUpdates, 60 * 60 * 1000);  // hourly
}

function checkForUpdates() {
  if (!app.isPackaged || updateReady) return;
  updateStatus = "Checking for updates..."; updateTray();
  autoUpdater.checkForUpdates().catch(() => {});
}

// Install now if Fenix isn't in use: hidden, or not the active window for 10 minutes
// (so it never restarts mid-conversation). Returns true if installing.
let lastUsed = Date.now();
app.on("browser-window-blur", () => (lastUsed = Date.now()));
app.on("browser-window-focus", () => (lastUsed = Date.now()));
setInterval(() => installUpdateIfIdle(), 60 * 1000);
function installUpdateIfIdle() {
  if (!updateReady) return false;
  const inUse = win && win.isVisible() && (win.isFocused() || Date.now() - lastUsed < 10 * 60 * 1000);
  if (inUse) return false;
  installUpdate();
  return true;
}

function installUpdate() {
  updateLog("INFO", `installing ${updateReady} and restarting`);
  quitting = true;
  stopBackend();
  autoUpdater.quitAndInstall(true, true);  // silent install, then start the new version
}

function showWindow() {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  if (!win.isFullScreen()) win.setFullScreen(true);
  win.focus();
}

function openSettings() {
  if (settingsWin) { settingsWin.focus(); return; }
  settingsWin = new BrowserWindow({
    width: 540, height: 760, resizable: false, title: "Fenix setup", icon: ICON, backgroundColor: "#0e0907",
    autoHideMenuBar: true, parent: win || undefined,
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true },
  });
  settingsWin.loadFile(path.join(__dirname, "settings.html"));
  settingsWin.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  settingsWin.on("closed", () => (settingsWin = null));
}

ipcMain.handle("settings:get", async () => {
  const keys = loadKeys();
  let status = {};
  try { status = await getJSON("api/setup?check_ha=1", 12000); } catch {}
  return {
    hasAnthropic: !!keys.anthropic, hasAerodatabox: !!keys.aerodatabox,
    claudeReady: !!status.claude, dataDir: DATA_DIR,
    haUrl: keys.haUrl || "", homeAssistant: status.home_assistant,
    startWithWindows: app.getLoginItemSettings().openAtLogin,
  };
});
ipcMain.handle("settings:save", async (_e, form) => {
  const keys = loadKeys();
  if (form.anthropic !== undefined) keys.anthropic = form.anthropic.trim();
  if (form.aerodatabox !== undefined) keys.aerodatabox = form.aerodatabox.trim();
  if (form.haUrl !== undefined) keys.haUrl = form.haUrl.trim();
  if (form.haToken !== undefined) keys.haToken = form.haToken.trim();
  saveKeys(keys);
  app.setLoginItemSettings({ openAtLogin: !!form.startWithWindows });
  await restartBackend();
  updateTray();
  return true;
});
ipcMain.handle("settings:openData", () => shell.openPath(DATA_DIR));
ipcMain.on("window:show", (e) => { if (win && e.sender === win.webContents) showWindow(); });

// ---------- tray ----------
function updateTray() {
  if (!tray) return;
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: "Open Fenix", click: showWindow },
    { label: "Talk to Fenix  (Ctrl+Alt+Space)", click: talk },
    { type: "separator" },
    { label: "Setup && keys...", click: openSettings },
    { label: "Start with Windows", type: "checkbox", checked: app.getLoginItemSettings().openAtLogin,
      click: (item) => app.setLoginItemSettings({ openAtLogin: item.checked }) },
    { label: "Open data folder", click: () => shell.openPath(DATA_DIR) },
    { type: "separator" },
    updateReady
      ? { label: `Restart to update (v${updateReady})`, click: installUpdate }
      : { label: "Check for updates", enabled: app.isPackaged, click: checkForUpdates },
    { label: `Fenix v${app.getVersion()}${updateStatus ? "  ·  " + updateStatus : ""}`, enabled: false },
    { label: "Quit Fenix", click: () => { quitting = true; app.quit(); } },
  ]));
  tray.setToolTip(updateReady ? `Fenix (update v${updateReady} ready)` : "Fenix");
}

function talk() {
  showWindow();
  win.webContents.executeJavaScript("window.fenixToggleMic && window.fenixToggleMic()").catch(() => {});
}

// ---------- start ----------
app.whenReady().then(async () => {
  // Allow the microphone (for talking to Fenix) only for Fenix's own page.
  session.defaultSession.setPermissionRequestHandler((wc, permission, cb, details) => {
    cb(permission === "media" && (details.requestingUrl || "").startsWith(URL));
  });
  session.defaultSession.setPermissionCheckHandler((wc, permission, origin) =>
    permission === "media" && (origin || "").startsWith(URL.slice(0, -1)));

  tray = new Tray(nativeImage.createFromPath(ICON));
  tray.setToolTip("Fenix");
  tray.on("click", showWindow);
  updateTray();

  startBackend();
  let status;
  try { status = await waitForBackend(); }
  catch (e) { dialog.showErrorBox("Fenix", `${e.message}\nDetails are in ${path.join(DATA_DIR, "fenix.log")}.`); quitting = true; app.quit(); return; }

  createWindow();
  if (!status.claude) openSettings();  // first run on a new PC: ask for the Claude key

  if (!globalShortcut.register(HOTKEY, talk)) console.warn("Hotkey already in use:", HOTKEY);
  setupUpdates();
});

app.on("window-all-closed", (e) => e.preventDefault());  // keep running in the tray
app.on("before-quit", () => { quitting = true; });
app.on("will-quit", () => { globalShortcut.unregisterAll(); stopBackend(); });
