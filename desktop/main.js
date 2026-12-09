// Fenix desktop app: starts the Python backend, shows its window, and lives in the system tray.
const { app, BrowserWindow, protocol, WebContentsView, clipboard, Tray, Menu, globalShortcut, session, safeStorage, ipcMain, nativeImage, shell, dialog, Notification, desktopCapturer, screen } = require("electron");
const { autoUpdater } = require("electron-updater");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const PORT = Number(process.env.FENIX_PORT || 47321);  // override only for testing (the backend reads it too)
const URL = `http://127.0.0.1:${PORT}/`;
const HOTKEY = "Control+Alt+Space";  // bring Fenix up from any app (doesn't start the mic)
const DATA_DIR = app.getPath("userData");  // %APPDATA%\Fenix: settings, log, encrypted keys
const KEYS_FILE = path.join(DATA_DIR, "keys.json");
const ICON = app.isPackaged ? path.join(process.resourcesPath, "phoenix.ico") : path.join(__dirname, "..", "web", "phoenix.ico");

let win = null, tray = null, backend = null, settingsWin = null, quitting = false;
let updateReady = null, updateStatus = "";  // version downloaded and waiting to install; last check result

// One Fenix at a time: a second launch just shows the existing window.
const firstInstance = app.requestSingleInstanceLock();
if (!firstInstance) { app.quit(); }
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

let lastRevival = 0;

// Known only to this process and the backend: the web page can't use the terminal.
const TERM_KEY = require("crypto").randomBytes(24).toString("hex");

function startBackend() {
  const keys = loadKeys();
  const env = { ...process.env, FENIX_TERM_KEY: TERM_KEY, FENIX_DATA_DIR: DATA_DIR, FENIX_PARENT_PID: String(process.pid) };
  if (keys.anthropic) env.ANTHROPIC_API_KEY = keys.anthropic;
  if (keys.aerodatabox) env.AERODATABOX_API_KEY = keys.aerodatabox;
  if (keys.haUrl) env.HA_URL = keys.haUrl;
  if (keys.haToken) env.HA_TOKEN = keys.haToken;
  if (keys.plaidId) env.PLAID_CLIENT_ID = keys.plaidId;
  if (keys.plaidSecret) env.PLAID_SECRET = keys.plaidSecret;
  // keys added here (not ones already in Windows) are kept out of the terminal
  env.FENIX_INJECTED = [["anthropic", "ANTHROPIC_API_KEY"], ["aerodatabox", "AERODATABOX_API_KEY"], ["haUrl", "HA_URL"]]
    .filter(([k]) => keys[k]).map(([, name]) => name).join(",");
  const { cmd, args } = backendCommand();
  backend = spawn(cmd, args, { env, windowsHide: true, stdio: "ignore" });
  backend.on("exit", (code) => {
    backend = null;
    if (quitting) return;
    if (Date.now() - lastRevival > 60000) {  // e.g. another copy of Fenix took over: bring ours back once
      lastRevival = Date.now();
      setTimeout(() => { if (!backend && !quitting) restartBackend().catch(() => {}); }, 3000);
      return;
    }
    dialog.showErrorBox("Fenix stopped", `The Fenix backend exited (code ${code}). Details are in ${path.join(DATA_DIR, "fenix.log")}.`);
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
  win.webContents.on("before-input-event", panelKeys);
  win.webContents.on("did-finish-load", () => { layoutCss = null; if (termOpen || editOpen || libOpen || camOpen) layout(); });
  win.on("resize", () => (termOpen || editOpen || libOpen || camOpen) && layout());
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  win.on("close", (e) => {  // closing hides to the tray so the hotkey keeps working; Quit is in the tray menu
    if (!quitting) { e.preventDefault(); win.hide(); }
  });
  win.on("hide", () => toggleCamera(false));  // out of sight means camera off
  win.on("minimize", () => toggleCamera(false));
  win.on("hide", () => setTimeout(installUpdateIfIdle, 3000));  // a waiting update installs once you're done
}

// ---------- built-in terminal: its own view along the bottom, separate from the Fenix page ----------
let termView = null, termOpen = false, editView = null, editOpen = false, libView = null, libOpen = false, camView = null, camOpen = false, layoutCss = null, editorDirty = false;
const files = require("./editor-main")(DATA_DIR);

function panelKeys(event, input) {  // Ctrl+` shows the terminal, Ctrl+E the code editor
  if (input.type !== "keyDown" || !input.control || input.alt) return;
  if (input.code === "Backquote") { event.preventDefault(); toggleTerminal(); }
  if (input.code === "KeyE") { event.preventDefault(); toggleEditor(); }
}

// The panels are separate views laid over the window; the Fenix page is squeezed into the space left.
async function layout() {
  const { width, height } = win.getContentBounds();
  const th = termOpen ? Math.min(380, Math.round(height * 0.45)) : 0;
  const ew = editOpen || libOpen || camOpen ? Math.max(480, Math.round(width * 0.55)) : 0;  // one side panel at a time
  if (termOpen) termView.setBounds({ x: 0, y: height - th, width, height: th });
  if (editOpen) editView.setBounds({ x: width - ew, y: 0, width: ew, height: height - th });
  if (libOpen) libView.setBounds({ x: width - ew, y: 0, width: ew, height: height - th });
  if (camOpen) camView.setBounds({ x: width - ew, y: 0, width: ew, height: height - th });
  let css = "";
  if (th) css += `html { overflow: hidden } body { height: calc(100vh - ${th}px) !important }`;
  if (ew) css += `html { overflow: hidden } body { width: calc(100vw - ${ew}px) !important; grid-template-columns: 1fr !important }
    body.art-open { grid-template-columns: minmax(220px, 2fr) 3fr !important } aside { display: none !important }
    header { flex-wrap: wrap }`;
  const old = layoutCss;
  layoutCss = css ? await win.webContents.insertCSS(css) : null;
  if (old) win.webContents.removeInsertedCSS(old).catch(() => {});
}

function panelView(page, preload) {
  const view = new WebContentsView({ webPreferences: { preload: path.join(__dirname, preload), contextIsolation: true, sandbox: true,
                                                     backgroundThrottling: page !== "camera.html" } });
  view.setBackgroundColor("#0b0705");
  if (page === "camera.html") view.webContents.loadURL("fenixcam://app/camera.html");
  else view.webContents.loadFile(path.join(__dirname, page));
  view.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  view.webContents.on("will-navigate", (e) => e.preventDefault());
  view.webContents.on("before-input-event", (e, input) => {
    if (page !== "terminal.html" || input.code === "Backquote") panelKeys(e, input);  // Ctrl+E belongs to the shell there
  });
  return view;
}

function setPanel(view, open) {
  if (open) { win.contentView.addChildView(view); layout(); view.webContents.focus(); }
  else { win.contentView.removeChildView(view); layout(); win.webContents.focus(); }  // it keeps its state
}

function toggleTerminal(open = !termOpen) {
  if (!win || open === termOpen) return;
  termView = termView || panelView("terminal.html", "terminal-preload.js");
  termOpen = open;
  setPanel(termView, open);
}

function toggleEditor(open = !editOpen) {
  if (!win || open === editOpen) return;
  if (open) { toggleLibrary(false); toggleCamera(false); }
  editView = editView || panelView("editor.html", "editor-preload.js");
  editOpen = open;
  setPanel(editView, open);
  tellBackend("api/editor", { visible: open }).catch(() => {});
}

function toggleLibrary(open = !libOpen) {
  if (!win || open === libOpen) return;
  if (open) { toggleEditor(false); toggleCamera(false); }
  libView = libView || panelView("library.html", "library-preload.js");
  libOpen = open;
  setPanel(libView, open);
}

// The camera view is destroyed when closed, so the camera cannot stay on behind a hidden panel.
function toggleCamera(open = !camOpen) {
  if (!win || open === camOpen) return;
  camOpen = open;
  if (open) {
    toggleEditor(false);
    toggleLibrary(false);
    camView = panelView("camera.html", "camera-preload.js");
    setPanel(camView, true);
  } else {
    const view = camView;
    camView = null;
    setPanel(view, false);
    view.webContents.close();
  }
}

const fromCamera = (e) => camView && e.sender === camView.webContents;
const fromLibrary = (e) => libView && e.sender === libView.webContents;
const fromEditor = (e) => editView && e.sender === editView.webContents;
const fromMain = (e) => win && e.sender === win.webContents;

async function tellBackend(route, body) {
  const res = await fetch(URL + route, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Fenix-Term": TERM_KEY }, body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error("Fenix isn't answering.");
  return res.json();
}

// ---------- the camera panel ----------
ipcMain.on("camera:toggle", (e, open) => {
  if (fromCamera(e) || fromMain(e)) toggleCamera(typeof open === "boolean" ? open : undefined);
});
let watching = false;  // face watching is on: keep the camera view awake and hold updates
ipcMain.handle("camera:presence", async (e, body) => {
  if (!fromCamera(e)) throw new Error("not allowed");
  const result = await tellBackend("api/presence", body);
  if (typeof result.on === "boolean") watching = result.on;
  if (result.watching) watching = true;
  if (result.hide) { toggleTerminal(false); toggleLibrary(false); if (libView) { libView.webContents.close(); libView = null; } }
  return result;
});
ipcMain.handle("camera:attach", async (e, image) => {  // "Ask about this" in the panel
  if (!fromCamera(e)) throw new Error("not allowed");
  const result = await tellBackend("api/camera", { image: String(image) });
  if (!result.error) win.webContents.focus();
  return result;
});
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

// Open the camera panel for Fenix if it is closed: never out of sight, so bring Fenix up first.
function cameraForFenix() {
  const opening = !camOpen;
  if (opening) {
    if (win.isMinimized()) win.restore();
    win.show();
    toggleCamera(true);
  }
  return { view: camView, opening };
}

ipcMain.handle("camera:frame", async (e) => {  // Fenix was asked to look
  if (!fromMain(e)) throw new Error("not allowed");
  const { view, opening } = cameraForFenix();
  const still = () => view.webContents.executeJavaScript("window.snapshot ? snapshot(true) : ''");
  let image = "";
  for (let i = 0; i < 40 && camView === view && !image; i++) {
    image = await still();
    if (!image) await pause(250);
  }
  if (image && opening) {  // the first frames are dark while the camera adjusts, and you need a moment to get in view
    await pause(2000);
    image = camView === view ? await still() : "";
  }
  if (!image) throw new Error("The camera didn't give a picture. Check the camera panel for the reason.");
  return image;
});

// "track this phone": a kind of thing, or {name, area} for anything else; empty stops
ipcMain.handle("camera:track", async (e, label) => {
  if (!fromMain(e)) throw new Error("not allowed");
  if (!label) {
    if (camOpen) await camView.webContents.executeJavaScript("window.stopTracking?.()");
    return "stopped";
  }
  const { view } = cameraForFenix();
  for (let i = 0; i < 40 && camView === view; i++) {
    if (await view.webContents.executeJavaScript("typeof window.track === 'function' && typeof window.snapshot === 'function'")) {
      return view.webContents.executeJavaScript(typeof label === "object"
        ? `window.trackRegion(${JSON.stringify(String(label.name))}, ${JSON.stringify(label.area)})`
        : `window.track(${JSON.stringify(String(label))})`);
    }
    await pause(250);
  }
  throw new Error("The tracker didn't start.");
});

// The camera page and the tracker's files are served from the app itself (a plain file page can't load them).
const CAMERA_FILES = /^(gesture\.js|presence\.js|follow\.js|camera\.html|camera\.js|tracker\.js|models\/[\w.-]+\.(tflite|task)|node_modules\/@mediapipe\/tasks-vision\/[\w./-]+)$/;
const FILE_TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm" };

async function serveCamera(request) {
  const wanted = decodeURIComponent(new (require("url").URL)(request.url).pathname).slice(1);
  if (!CAMERA_FILES.test(wanted) || wanted.includes("..")) return new Response("not found", { status: 404 });
  try {
    const body = await fs.promises.readFile(path.join(__dirname, wanted));
    return new Response(body, { headers: { "Content-Type": FILE_TYPES[path.extname(wanted)] || "application/octet-stream" } });
  } catch {
    return new Response("not found", { status: 404 });
  }
}
protocol.registerSchemesAsPrivileged([{ scheme: "fenixcam", privileges: { standard: true, secure: true, supportFetchAPI: true } }]);

// ---------- the file library panel ----------
ipcMain.on("library:toggle", (e, open) => {
  if (fromLibrary(e) || fromMain(e)) toggleLibrary(typeof open === "boolean" ? open : undefined);
});
ipcMain.handle("library:call", async (e, q) => {
  if (!fromLibrary(e)) throw new Error("not allowed");
  const result = await tellBackend("api/library", q);
  if (q.op === "export" && result.data) {
    const where = await dialog.showSaveDialog(win, { title: "Save a copy", defaultPath: path.join(app.getPath("documents"), path.basename(result.name)) });
    if (!where.canceled) fs.writeFileSync(where.filePath, Buffer.from(result.data, "base64"));
    return {};
  }
  if (q.op === "ask" && !result.error) win.webContents.focus();
  return result;
});
ipcMain.handle("library:add", async (e, { name, id, bytes }) => {
  if (!fromLibrary(e)) throw new Error("not allowed");
  const query = id ? "?id=" + encodeURIComponent(id) : "?name=" + encodeURIComponent(name);
  const res = await fetch(URL + "api/library/add" + query, { method: "POST", headers: { "X-Fenix-Term": TERM_KEY }, body: Buffer.from(bytes) });
  return res.ok ? res.json() : { error: "Fenix isn't answering." };
});

ipcMain.on("editor:toggle", (e, open) => {
  if (fromEditor(e) || fromMain(e)) toggleEditor(typeof open === "boolean" ? open : undefined);
});
ipcMain.on("editor:edited", (e, file) => {  // Fenix changed a file: show it if it's in the open folder
  const rel = fromMain(e) && editOpen ? files.relative(String(file)) : "";
  if (rel) editView.webContents.send("editor:show", rel);
});
ipcMain.handle("editor:call", async (e, q) => {
  if (!fromEditor(e)) throw new Error("not allowed");
  try {
    if (q.op === "state") return files.state();
    if (q.op === "choose") {
      const picked = await dialog.showOpenDialog(win, { title: "Open a folder in Fenix", properties: ["openDirectory"] });
      return picked.canceled ? null : files.use(picked.filePaths[0]);
    }
    if (q.op === "use") return files.use(String(q.path));
    if (q.op === "artifacts") return files.artifacts();
    if (q.op === "list") return files.list(q.rel);
    if (q.op === "read") return files.read(q.rel);
    if (q.op === "stat") return files.stat(q.rel);
    if (q.op === "save") {
      const result = files.save(q.rel, q.text, q.mtime, q.force);
      if (files.state().artifacts && result.mtime) {  // an artifact on screen redraws with the new code
        const id = path.basename(String(q.rel), ".html");
        if (/^[0-9a-f]{8}$/.test(id)) win.webContents.executeJavaScript(`window.fenixArtifacts?.refresh(${JSON.stringify(id)})`);
      }
      return result;
    }
    if (q.op === "report") {
      editorDirty = q.unsaved.length > 0;
      await tellBackend("api/editor", { folder: files.state().path, file: files.absolute(q.rel), line: q.line,
                                        selection: q.selection, unsaved: q.unsaved });
      return {};
    }
    return { error: "Unknown request." };
  } catch (err) {
    return { error: err.code === "ENOENT" ? "That file is gone." : err.message };
  }
});
app.on("before-quit", (e) => {  // don't lose unsaved code
  if (!editorDirty) return;
  const choice = dialog.showMessageBoxSync({ type: "warning", message: "The code editor has unsaved changes.",
    buttons: ["Keep Fenix open", "Quit and lose them"], defaultId: 0, cancelId: 0 });
  if (choice === 0) { e.preventDefault(); quitting = false; } else editorDirty = false;
});

const fromTerminal = (e) => termView && e.sender === termView.webContents;

ipcMain.on("terminal:toggle", (e, open) => {
  if (fromTerminal(e) || (win && e.sender === win.webContents)) toggleTerminal(typeof open === "boolean" ? open : undefined);
});
ipcMain.handle("terminal:call", async (e, request) => {
  if (!fromTerminal(e)) throw new Error("not allowed");
  const res = await fetch(URL + "api/terminal", {
    method: "POST", headers: { "Content-Type": "application/json", "X-Fenix-Term": TERM_KEY }, body: JSON.stringify(request),
  });
  if (!res.ok) throw new Error("terminal unavailable");
  return res.json();
});
ipcMain.on("terminal:copy", (e, text) => { if (fromTerminal(e)) clipboard.writeText(String(text)); });
ipcMain.handle("terminal:paste", (e) => (fromTerminal(e) ? clipboard.readText() : ""));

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
  if (!updateReady || (camOpen && watching)) return false;  // don't restart in the middle of watching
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

// One picture of the monitor the mouse is on, without Fenix in it. Returns base64 JPEG.
async function captureScreen() {
  const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
  const width = display.size.width * display.scaleFactor, height = display.size.height * display.scaleFactor;
  const scale = Math.min(1, 1568 / Math.max(width, height));  // enough to read text without a huge upload
  const inShot = win.isVisible() && !win.isMinimized();
  try {
    if (inShot) { win.setOpacity(0); await new Promise((r) => setTimeout(r, 350)); }
    const sources = await desktopCapturer.getSources({
      types: ["screen"], thumbnailSize: { width: Math.round(width * scale), height: Math.round(height * scale) },
    });
    const source = sources.find((s) => s.display_id === String(display.id)) || (sources.length === 1 && sources[0]);
    if (!source || source.thumbnail.isEmpty()) throw new Error("Windows did not give a picture of that screen.");
    return source.thumbnail.toJPEG(85).toString("base64");
  } finally {
    if (inShot) win.setOpacity(1);
  }
}
ipcMain.handle("screen:capture", (e) => {
  if (!win || e.sender !== win.webContents) throw new Error("not allowed");
  return captureScreen();
});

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
    haUrl: keys.haUrl || "", homeAssistant: status.home_assistant, hasPlaid: !!(keys.plaidId && keys.plaidSecret),
    startWithWindows: app.getLoginItemSettings().openAtLogin,
  };
});
ipcMain.handle("settings:save", async (_e, form) => {
  const keys = loadKeys();
  if (form.anthropic !== undefined) keys.anthropic = form.anthropic.trim();
  if (form.aerodatabox !== undefined) keys.aerodatabox = form.aerodatabox.trim();
  if (form.haUrl !== undefined) keys.haUrl = form.haUrl.trim();
  if (form.haToken !== undefined) keys.haToken = form.haToken.trim();
  if (form.plaidId !== undefined) keys.plaidId = form.plaidId.trim();
  if (form.plaidSecret !== undefined) keys.plaidSecret = form.plaidSecret.trim();
  saveKeys(keys);
  app.setLoginItemSettings({ openAtLogin: !!form.startWithWindows });
  await restartBackend();
  updateTray();
  return true;
});
ipcMain.handle("settings:openData", () => shell.openPath(DATA_DIR));
ipcMain.on("window:show", (e) => { if (win && e.sender === win.webContents) showWindow(); });
// Fenix opened something: it is full screen, so minimize if it is covering it. Ctrl+Alt+Space brings it back.
ipcMain.on("window:step-aside", (e) => { if (win && e.sender === win.webContents && win.isFocused()) win.minimize(); });

// ---------- tray ----------
function updateTray() {
  if (!tray) return;
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: "Open Fenix  (Ctrl+Alt+Space)", click: showWindow },
    { label: "Talk to Fenix", click: talk },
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
  if (!firstInstance) return;  // quit() is not immediate; a second copy must not start (and replace) the backend
  protocol.handle("fenixcam", serveCamera);
  // The microphone only for Fenix's own page, and video only for the camera panel.
  const isCamera = (wc) => !!camView && wc === camView.webContents;
  session.defaultSession.setPermissionRequestHandler((wc, permission, cb, details) => {
    const kinds = details.mediaTypes || [];
    cb(permission === "media" && (isCamera(wc) ? !kinds.includes("audio")
      : (details.requestingUrl || "").startsWith(URL) && !kinds.includes("video")));
  });
  session.defaultSession.setPermissionCheckHandler((wc, permission, origin, details) =>
    permission === "media" && (isCamera(wc) ? details.mediaType !== "audio"
      : (origin || "").startsWith(URL.slice(0, -1)) && details.mediaType !== "video"));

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

  if (!globalShortcut.register(HOTKEY, showWindow)) console.warn("Hotkey already in use:", HOTKEY);
  setupUpdates();
});

app.on("window-all-closed", (e) => e.preventDefault());  // keep running in the tray
app.on("before-quit", (e) => { if (!e.defaultPrevented) quitting = true; });
app.on("will-quit", () => { globalShortcut.unregisterAll(); stopBackend(); });
