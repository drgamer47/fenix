"""FENIX backend: a local web server (this PC only) that the window talks to.

Two ways to run:
- Desktop app (Electron, desktop/): starts this with --managed; the app owns the window and lifetime.
- From source:  .venv\\Scripts\\pythonw.exe app.py  opens an Edge app window and shuts down
  shortly after that window is closed.
"""
import base64
import hashlib
import json
import logging
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fenix_tools import config as fenix_config

RESOURCES = fenix_config.RESOURCE_DIR  # web/ and code (read-only when installed)
DATA = fenix_config.DATA_DIR           # config.json and fenix.log (writable)
os.chdir(DATA)
logging.basicConfig(filename=DATA / "fenix.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

MANAGED = "--managed" in sys.argv  # started by the desktop app
PORT = int(os.environ.get("FENIX_PORT", "47321"))  # override only for testing
HOST = "127.0.0.1"
URL = f"http://{HOST}:{PORT}/"
IDLE_SHUTDOWN_SECONDS = 45
SCREEN_WAIT_SECONDS = 10
MAX_AUDIO_BYTES = 16000 * 2 * 60  # 60 seconds of 16 kHz 16-bit audio


def load_user_env() -> None:
    """Shortcuts started by Explorer may miss recently set user variables; read them from the registry."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            for name in ("ANTHROPIC_API_KEY", "AERODATABOX_API_KEY"):
                if name not in os.environ:
                    try:
                        os.environ[name] = winreg.QueryValueEx(k, name)[0]
                    except FileNotFoundError:
                        pass
    except OSError:
        pass


def open_window() -> None:
    edge_paths = [Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe"
                  for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for edge in edge_paths:
        if edge.is_file():
            subprocess.Popen([str(edge), f"--app={URL}", "--window-size=1280,860"])
            return
    webbrowser.open(URL)


def server_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def code_version() -> str:
    """Changes whenever any of Fenix's Python files change, so an outdated running copy can be detected."""
    if getattr(sys, "frozen", False):
        files = [Path(sys.executable)]
    else:
        files = sorted(list(RESOURCES.glob("*.py")) + list((RESOURCES / "fenix_tools").glob("*.py")))
    return hashlib.sha1("".join(f"{f.name}:{f.stat().st_mtime_ns}:{f.stat().st_size}" for f in files).encode()).hexdigest()[:12]


CODE_VERSION = code_version()


def running_version() -> str | None:
    try:
        with urllib.request.urlopen(f"{URL}api/version", timeout=3) as r:
            return json.load(r).get("version")
    except Exception:
        return None  # versions before this check had no /api/version


def stop_running_server() -> None:
    """Stop the copy of Fenix that is listening on our port (used when it's running outdated code)."""
    ps = (f"Get-NetTCPConnection -LocalAddress {HOST} -LocalPort {PORT} -State Listen -ErrorAction SilentlyContinue | "
          "ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                   timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL)
    for _ in range(50):
        if not server_running():
            return
        time.sleep(0.2)


def claude_credentials_present() -> bool:
    """An API key, or a sign-in from `ant auth login` (which the Anthropic SDK reads automatically)."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    creds = Path(os.environ.get("APPDATA", "")) / "Anthropic" / "credentials"
    return creds.is_dir() and any(creds.glob("*.json"))


def exit_with_parent(pid: int) -> None:
    """When the desktop app that started us exits (even if it crashes), exit too."""
    import ctypes
    SYNCHRONIZE, INFINITE = 0x00100000, 0xFFFFFFFF
    handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        logging.warning("Parent process %s not found; exiting.", pid)
        os._exit(0)
    ctypes.windll.kernel32.WaitForSingleObject(handle, INFINITE)
    logging.info("Desktop app closed; backend exiting.")
    os._exit(0)


class EventLog:
    """Every event gets a sequence number and is kept, so each window reads at its own pace and
    a dropped connection never loses a message (the browser resumes from the last id it saw)."""

    def __init__(self):
        self.items: list[dict] = []
        self.cond = threading.Condition()

    def put(self, event: dict) -> None:
        with self.cond:
            event = {**event, "seq": len(self.items)}
            self.items.append(event)
            self.cond.notify_all()
        # money matters are never written to the log
        logging.info("event %s", f"{event.get('type')} (private)" if event.get("private") else json.dumps(event)[:300])

    def read_from(self, cursor: int, timeout: float) -> list[dict]:
        with self.cond:
            if cursor >= len(self.items):
                self.cond.wait(timeout)
            return self.items[cursor:]


class State:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.events = EventLog()
        self.busy = threading.Lock()
        self.approvals: dict[str, dict] = {}
        self.captures: dict[str, dict] = {}  # screenshots being waited for
        self.uploads: dict[str, dict] = {}  # files attached but not sent yet; in memory only
        self.last_ping = time.time()
        self.status_cache: dict = {"at": 0, "value": None}
        self.radar_cache: dict = {"at": 0, "value": None}
        self.windows = 0  # connected windows; announcements wait until someone can hear them
        self.fenix = None
        self.ready = threading.Event()
        # Loading the Claude library takes a few seconds; do it in the background so the window opens at once.
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        from agent import Fenix
        from fenix_tools import artifacts, camera, screen
        from fenix_tools import carpin, presence, views
        screen.capture = self.capture_screen
        camera.capture = lambda: self.capture_screen("camera")
        camera.track = lambda thing: self.capture_screen("track", label=thing)
        camera.untrack = lambda: self.events.put({"type": "track_off", "expires": time.time() + 10})
        carpin.show = lambda has_pin: self.events.put({"type": "carpin", "has_pin": has_pin, "private": True})
        views.change = lambda view, open: self.events.put({"type": "view", "view": view, "open": open,
                                                          "expires": time.time() + 10})
        artifacts.notify = self.events.put
        presence.announce = lambda text, kind: self.events.put({"type": "announce", "kind": kind, "text": text, "private": True})
        presence.cover = lambda: self.events.put({"type": "privacy", "hidden": True})
        self.fenix = Fenix(self.events.put, self.approve)
        self.ready.set()
        try:  # warm up Whisper so the first voice request is quick
            import voice
            voice.get_model()
        except Exception:
            logging.exception("Whisper failed to load")

    def approve(self, name: str, args: dict, pin: bool = False) -> bool:
        approval_id = uuid.uuid4().hex
        waiter = {"event": threading.Event(), "allow": False, "pin": pin}
        self.approvals[approval_id] = waiter
        self.events.put({"type": "approval", "id": approval_id, "name": name, "args": args, "pin": pin,
                         **({"private": True} if self.fenix.private else {})})
        waiter["event"].wait(timeout=300)  # no answer in 5 minutes = declined
        self.approvals.pop(approval_id, None)
        return waiter["allow"]

    def capture_screen(self, source: str = "screen", **extra) -> str:
        """Ask the desktop window for a screenshot or camera still (base64 JPEG). Nothing is saved or logged."""
        capture_id = uuid.uuid4().hex
        waiter = {"event": threading.Event(), "image": "", "error": ""}
        self.captures[capture_id] = waiter
        # "expires" stops a reloaded window from acting on an old request
        wait = SCREEN_WAIT_SECONDS * (1 if source == "screen" else 2)  # a camera may have to start up
        self.events.put({"type": source, "id": capture_id, "expires": time.time() + wait, **extra})
        waiter["event"].wait(timeout=wait)
        self.captures.pop(capture_id, None)
        if not waiter["image"]:
            raise RuntimeError(waiter["error"] or "The Fenix window didn't send a picture in time.")
        return waiter["image"]

    def chat(self, text: str, files: list = ()) -> None:
        with self.busy:
            try:
                self.ready.wait(60)
                from fenix_tools import bank
                logging.info("turn start: %s", "(private)" if files or self.fenix.private or bank.configured() else text[:200])
                self.fenix.ask(text, files)
            except Exception:
                logging.exception("turn crashed")
                self.events.put({"type": "error", "text": "Something went wrong; details are in fenix.log."})
            finally:
                logging.info("turn end")
                self.events.put({"type": "done"})

    def stop(self) -> None:
        if self.fenix:
            self.fenix.cancel()
        for waiter in list(self.approvals.values()):  # stopping also declines any pending approval
            waiter["allow"] = False
            waiter["event"].set()
        for waiter in list(self.captures.values()):
            waiter["error"] = "Stopped by the user."
            waiter["event"].set()

    def status(self) -> dict:
        if self.status_cache["value"] and time.time() - self.status_cache["at"] < 120:
            return self.status_cache["value"]
        from fenix_tools import flights, location, weather
        value = {}
        for key, fn in (("location", location.get_location),
                        ("weather", lambda: weather.get_weather(days=2)),
                        ("planes", lambda: flights.flights_nearby(radius_miles=20, limit=5))):
            try:
                value[key] = fn()
            except Exception as e:
                value[key] = f"Unavailable: {e}"
        self.status_cache.update(at=time.time(), value=value)
        return value

    def radar(self) -> dict:
        """Aircraft around the user for the live map (shared by all windows, refreshed at most every 4 s)."""
        if self.radar_cache["value"] and time.time() - self.radar_cache["at"] < 4:
            return self.radar_cache["value"]
        from fenix_tools.flights import API
        from fenix_tools.location import locate
        from fenix_tools.net import get_json
        from fenix_tools.watches import TYPE_NAMES
        here = locate()
        ac = get_json(f"{API}/point/{here['lat']:.4f}/{here['lon']:.4f}/40", timeout=10).get("ac", [])
        planes = [{"hex": a.get("hex"), "cs": (a.get("flight") or "").strip(), "type": a.get("t") or "",
                   "desc": TYPE_NAMES.get(a.get("t") or "") or a.get("desc") or "", "reg": a.get("r") or "",
                   "lat": a["lat"], "lon": a["lon"],
                   "alt": a.get("alt_baro"), "gs": a.get("gs"), "track": a.get("track") or a.get("true_heading") or 0,
                   "mil": bool((a.get("dbFlags") or 0) & 1)}
                  for a in ac if a.get("lat") is not None]
        value = {"here": {"lat": here["lat"], "lon": here["lon"]}, "planes": planes,
                 "imperial": fenix_config.load()["units"] == "imperial"}
        self.radar_cache.update(at=time.time(), value=value)
        return value

    def announce(self, text: str, kind: str) -> None:
        self.events.put({"type": "announce", "kind": kind, "text": text})


def reminder_loop() -> None:
    """Announce reminders when due (checked every 5 s), but only while a window is connected to hear them."""
    from fenix_tools import reminders
    first = True
    while True:
        time.sleep(5)
        if STATE.windows <= 0:
            continue
        try:
            for msg in reminders.due_now(startup=first):
                STATE.announce(msg, "reminder")
        except Exception:
            logging.exception("reminder check failed")
        first = False


def watch_loop() -> None:
    """Check flight and sky watches about once a minute."""
    from fenix_tools import watches
    while True:
        time.sleep(60)
        if STATE.windows <= 0:
            continue
        try:
            for msg in watches.check():
                STATE.announce(msg, "flight")
        except Exception:
            logging.exception("watch check failed")


STATE: State | None = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _allowed(self, need_token: bool) -> bool:
        # Only this PC's own page may talk to Fenix: block other hosts (DNS rebinding) and other websites.
        if self.headers.get("Host") not in (f"{HOST}:{PORT}", f"localhost:{PORT}"):
            self.send_error(403)
            return False
        if need_token and self.headers.get("X-Fenix-Token") != STATE.token:
            self.send_error(403)
            return False
        return True

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path == "/":
            if not self._allowed(False):
                return
            html = (RESOURCES / "web" / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", STATE.token)
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/api/events"):
            if not self._allowed(False) or self.path.split("token=")[-1] != STATE.token:
                return self.send_error(403)  # EventSource can't send headers, so the token is in the URL
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            # A reconnecting window resumes after the last event it saw; a new window starts from now.
            last = self.headers.get("Last-Event-ID")
            cursor = int(last) + 1 if last and last.isdigit() else len(STATE.events.items)
            STATE.windows += 1
            try:
                while True:
                    batch = STATE.events.read_from(cursor, timeout=15)
                    for event in batch:
                        self.wfile.write(f"id: {event['seq']}\ndata: {json.dumps(event)}\n\n".encode())
                    if not batch:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    cursor += len(batch)
                    STATE.last_ping = time.time()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return
            finally:
                STATE.windows -= 1
        elif self.path.startswith("/leaflet/"):  # map library, bundled with Fenix (no CDN)
            if not self._allowed(False):
                return
            name = self.path.split("?")[0][len("/leaflet/"):]
            types = {".js": "application/javascript", ".css": "text/css", ".png": "image/png"}
            file = (RESOURCES / "web" / "leaflet" / name).resolve()
            if (file.parent != (RESOURCES / "web" / "leaflet").resolve() and
                    file.parent != (RESOURCES / "web" / "leaflet" / "images").resolve()) or \
                    file.suffix not in types or not file.is_file():
                return self.send_error(404)
            body = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", types[file.suffix])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/radar":
            if self._allowed(True):
                try:
                    self._json(STATE.radar())
                except Exception as e:
                    self._json({"error": str(e)}, 502)
        elif self.path.split("?")[0] == "/api/artifacts":
            if self._allowed(True):
                from fenix_tools import artifacts
                wanted = self.path.partition("?id=")[2]
                if wanted:
                    self._json(artifacts.get(wanted) or {"error": "not found"})
                else:
                    self._json({"items": artifacts.listing()})
        elif self.path == "/api/car":  # the car dashboard: read-only diagnostics from Home Assistant
            if self._allowed(True):
                from fenix_tools import car
                try:
                    self._json(car.readings())
                except Exception as e:
                    self._json({"error": str(e)[:200]}, 502)
        elif self.path.split("?")[0] == "/api/calendar":
            if self._allowed(True):
                from fenix_tools import events
                month = self.path.partition("month=")[2][:7]
                try:
                    self._json(events.view(month))
                except ValueError as e:
                    self._json({"error": str(e)}, 400)
        elif self.path == "/api/lists":  # memory, reminders and watches for the side panel
            if self._allowed(True):
                from fenix_tools import bank, dash, memory, reminders, store, watches
                self._json({"memory": memory.facts(),
                            "bank": bank.panel(),
                            "card": dash.status(),
                            "reminders": [{"message": r["message"], "due": r["due"], "repeat": r["repeat"]}
                                          for r in reminders.upcoming()[:5]],
                            "watches": [watches._describe_watch(w) for w in store.load("watches")]})
        elif self.path in ("/charts.js", "/artifacts.js"):
            if self._allowed(False):
                body = (RESOURCES / "web" / self.path[1:]).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(body)
        elif self.path == "/icon.png":  # window and taskbar icon
            if self._allowed(False):
                body = (RESOURCES / "web" / "phoenix.png").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                self.wfile.write(body)
        elif self.path == "/api/version":
            if self._allowed(False):
                self._json({"version": CODE_VERSION})
        elif self.path.split("?")[0] == "/api/setup":  # used by the desktop app (first-run check, setup screen)
            if self._allowed(False):
                from fenix_tools import homeassistant
                ha = None  # None = not set up, True = connected, text = what's wrong
                if "check_ha=1" in self.path and homeassistant.configured():
                    try:
                        homeassistant._api("GET", "", timeout=6)
                        ha = True
                    except Exception as e:
                        ha = str(e)[:160]
                self._json({"claude": claude_credentials_present(),
                            "aerodatabox": bool(os.environ.get("AERODATABOX_API_KEY")),
                            "home_assistant": ha, "data_dir": str(DATA)})
        elif self.path == "/api/status":
            if self._allowed(True):
                self._json(STATE.status())
        else:
            self.send_error(404)

    def _terminal(self):
        """Only the desktop app's terminal view may use this: it has a key the web page never sees."""
        key = os.environ.get("FENIX_TERM_KEY", "")
        given = self.headers.get("X-Fenix-Term", "")
        if not key or self.headers.get("Host") != f"{HOST}:{PORT}" or not secrets.compare_digest(given.encode(), key.encode()):
            return self._json({"error": "forbidden"}, 403)
        if self.path.startswith("/api/library"):
            return self._library()
        if self.path == "/api/presence":  # the Watch section of the camera panel
            from fenix_tools import presence
            data = self._body()
            try:
                if "frame" in data:
                    return self._json(presence.look(str(data["frame"])))
                if "learn" in data:
                    return self._json(presence.learn(list(data["learn"])))
                if "sign" in data:
                    return self._json(presence.hand_sign(str(data["sign"])))
                if data.get("forget"):
                    return self._json(presence.forget())
                if data.get("test"):
                    return self._json({"sent": presence.alert_phone("Test alert from Fenix.")})
                if "set" in data:
                    return self._json(presence.change(dict(data["set"])))
                return self._json(presence.state())
            except (ValueError, RuntimeError) as e:
                return self._json({"error": str(e)})
            except Exception:
                log.exception("watching failed")
                return self._json({"error": "Watching hit a problem; details are in fenix.log."})
        if self.path == "/api/camera":  # a still the user chose to ask about
            from fenix_tools import attachments
            try:
                picture = base64.b64decode(str(self._body().get("image", "")))
                prepared = attachments.prepare("camera picture.jpg", picture)
            except ValueError as e:
                return self._json({"error": str(e)})
            upload_id = uuid.uuid4().hex
            STATE.uploads[upload_id] = prepared
            STATE.events.put({"type": "attached", "id": upload_id, "name": prepared["name"], "note": "",
                              "expires": time.time() + 30, "private": True})
            return self._json({})
        from fenix_tools import editor, terminal
        data = self._body()
        if self.path == "/api/editor":
            if "visible" in data:
                editor.show(data["visible"])
                return self._json({"ok": True})
            editor.report(**{k: data[k] for k in ("folder", "file", "line", "selection", "unsaved") if k in data})
            return self._json({"ok": True})
        try:
            self._json(terminal.window(**{k: data[k] for k in ("op", "shell", "data", "offset", "known", "cols", "rows") if k in data}))
        except Exception as e:
            logging.warning("terminal request failed: %s", type(e).__name__)
            self._json({"error": str(e)}, 500)

    def _library(self):
        """The library panel (its key already checked). Passwords and file contents are never logged."""
        from fenix_tools import attachments, library
        route, _, query = self.path.partition("?")
        try:
            if route == "/api/library/add":
                n = int(self.headers.get("Content-Length") or 0)
                if n > library.MAX_FILE:
                    self.close_connection = True
                    return self._json({"error": "That file is too big for the library (25 MB at most)."})
                wanted = urllib.parse.parse_qs(query)
                body = self.rfile.read(n)
                if "id" in wanted:
                    library.add_small(wanted["id"][0], body)
                    return self._json({})
                return self._json({"id": library.add(wanted.get("name", ["file"])[0], body)["id"]})
            data = self._body()
            op, file_id = data.get("op"), str(data.get("id", ""))
            if op == "state":
                return self._json(library.state())
            if op == "ask":
                prepared = attachments.prepare(*library.read(file_id, for_claude=True))
                upload_id = uuid.uuid4().hex
                STATE.uploads[upload_id] = prepared
                STATE.events.put({"type": "attached", "id": upload_id, "name": prepared["name"],
                                  "note": prepared["note"], "expires": time.time() + 30, "private": True})
                return self._json({})
            if op == "export":
                name, content = library.read(file_id)
                return self._json({"name": name, "data": base64.b64encode(content).decode()})
            actions = {
                "create": lambda: library.create(str(data.get("password", ""))),
                "unlock": lambda: library.unlock(str(data.get("password", ""))),
                "change_password": lambda: library.change_password(str(data.get("password", ""))),
                "lock": library.lock, "remove": lambda: library.remove(file_id),
                "key_add": lambda: library.add_security_key(bool(data.get("pin"))),
                "key_unlock": library.unlock_with_key, "key_remove": library.remove_security_keys,
            }
            actions[op]()
            self._json({})
        except ValueError as e:
            self._json({"error": str(e)})
        except Exception as e:
            logging.warning("library request failed: %s", type(e).__name__)
            self._json({"error": "That didn't work."})

    def do_POST(self):
        if self.path.partition("?")[0] in ("/api/terminal", "/api/editor", "/api/library", "/api/library/add", "/api/camera", "/api/presence"):
            return self._terminal()
        if not self._allowed(True):
            return
        route, _, query = self.path.partition("?")
        if route == "/api/privacy":  # the Show button on the cover
            from fenix_tools import presence
            if self._body().get("show") is True:
                presence.show()
            return self._json({"hidden": presence.hidden})
        if route in ("/api/transcribe", "/api/listen"):  # body: raw 16 kHz mono 16-bit PCM from the microphone
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_AUDIO_BYTES:
                return self._json({"ok": False, "error": "Recording too long (60 seconds max)."}, 413)
            try:
                import voice
                pcm = self.rfile.read(n)
                if route == "/api/listen":  # always-on listening: only speech addressed to Fenix comes back
                    mode = "followup" if "followup=1" in query else "barge" if "barge=1" in query else "wake"
                    return self._json({"ok": True, **voice.listen(pcm, mode)})
                return self._json({"ok": True, "text": voice.transcribe(pcm)})
            except Exception as e:
                logging.exception("transcription failed")
                return self._json({"ok": False, "error": f"Speech recognition failed: {e}"}, 500)
        if route == "/api/upload":  # body: one attached file
            from fenix_tools import attachments
            n = int(self.headers.get("Content-Length") or 0)
            if n > attachments.MAX_BYTES:
                self.close_connection = True
                return self._json({"ok": False, "error": "That file is too big (12 MB at most)."}, 413)
            try:
                name = urllib.parse.parse_qs(query).get("name", ["file"])[0]
                prepared = attachments.prepare(name, self.rfile.read(n))
            except ValueError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            upload_id = uuid.uuid4().hex
            STATE.uploads[upload_id] = prepared
            while len(STATE.uploads) > 8:  # forget the oldest unsent ones
                STATE.uploads.pop(next(iter(STATE.uploads)))
            return self._json({"ok": True, "id": upload_id, "name": prepared["name"], "note": prepared["note"]})
        data = self._body()
        if self.path == "/api/tts":  # Fenix's spoken voice: text in, MP3 out
            text = (data.get("text") or "").strip()[:5000]
            if not text:
                return self._json({"ok": False, "error": "empty"}, 400)
            try:
                import voice
                audio = voice.synthesize(text)
            except Exception as e:
                logging.warning("speech synthesis failed: %s", e)
                return self._json({"ok": False, "error": str(e)}, 502)
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(audio)))
            self.end_headers()
            self.wfile.write(audio)
            return
        if self.path == "/api/chat":
            text = (data.get("text") or "").strip()
            if not text:
                return self._json({"ok": False, "error": "empty"}, 400)
            if STATE.busy.locked():
                return self._json({"ok": False, "error": "busy"}, 409)
            wanted = [str(i) for i in (data.get("files") or [])][:5]
            if any(i not in STATE.uploads for i in wanted):
                return self._json({"ok": False, "error": "files"}, 400)
            files = [STATE.uploads.pop(i) for i in wanted]
            threading.Thread(target=STATE.chat, args=(text, files), daemon=True).start()
            self._json({"ok": True})
        elif self.path == "/api/approve":
            waiter = STATE.approvals.get(data.get("id"))
            if waiter and waiter["pin"] and data.get("allow"):  # the car: checked here, so the PIN never leaves this PC
                from fenix_tools import carpin
                result = carpin.check(str(data.get("pin") or ""))
                if not result["ok"]:
                    if "left" not in result:  # locked: give up on this request
                        waiter["event"].set()
                    return self._json({"ok": True, "wrong": True, **{k: v for k, v in result.items() if k in ("left", "locked")}})
            if waiter:
                waiter["allow"] = bool(data.get("allow"))
                waiter["event"].set()
            self._json({"ok": bool(waiter)})
        elif self.path == "/api/carpin":  # the PIN box: set or change the car PIN
            from fenix_tools import carpin
            self._json(carpin.set_pin(str(data.get("new") or ""), str(data.get("again") or ""), str(data.get("old") or "")))
        elif self.path == "/api/screen":  # the desktop window answering a screenshot request
            waiter = STATE.captures.get(data.get("id"))
            if waiter:
                waiter["image"] = str(data.get("image") or "")
                waiter["error"] = str(data.get("error") or "")[:200]
                waiter["event"].set()
            self._json({"ok": bool(waiter)})
        elif self.path == "/api/stop":
            STATE.stop()
            self._json({"ok": True})
        elif self.path == "/api/reset":
            if STATE.busy.locked():
                return self._json({"ok": False, "error": "busy"}, 409)
            if STATE.fenix:
                STATE.fenix.reset()
            self._json({"ok": True})
        elif self.path in ("/api/artifacts/data", "/api/artifacts/delete"):
            from fenix_tools import artifacts
            wanted = str(data.get("id", ""))
            ok = artifacts.save_data(wanted, data.get("data")) if self.path.endswith("data") else artifacts.delete(wanted)
            self._json({"ok": ok})
        elif self.path in ("/api/bank/connect", "/api/bank/disconnect", "/api/bank/refresh"):
            from fenix_tools import bank
            try:
                if self.path.endswith("disconnect"):
                    bank.disconnect(str(data.get("id", "")))
                elif self.path.endswith("refresh"):
                    threading.Thread(target=bank.sync, args=(True,), daemon=True).start()
                else:
                    def show(url):  # Plaid's page opens in the browser; the full-screen window steps aside
                        os.startfile(url)
                        STATE.events.put({"type": "opened", "expires": time.time() + 10})
                    bank.start_connect(show, str(data.get("id", "")))
                self._json({"ok": True})
            except bank.BankError as e:
                self._json({"ok": False, "error": str(e)})
        elif self.path == "/api/calendar/log":
            from fenix_tools import shifts
            try:
                message = shifts.log_shift(data.get("date", ""), data.get("clock_in", ""), data.get("clock_out", ""),
                                           data.get("sick_hours") or 0, bool(data.get("holiday")), bool(data.get("off")))
                self._json({"ok": message.startswith("Saved"), "message": message})
            except ValueError as e:
                self._json({"ok": False, "message": str(e)})
        elif self.path in ("/api/calendar/add", "/api/calendar/delete", "/api/calendar/work"):
            from fenix_tools import events
            try:
                if self.path.endswith("add"):
                    message = events.add_event(str(data.get("title", "")), data.get("date", ""), data.get("time", ""),
                                               data.get("end", ""), data.get("repeat", "none"),
                                               bool(data.get("shift")))
                elif self.path.endswith("work"):
                    message = events.set_work_schedule(list(data.get("dates") or []), data.get("time", ""),
                                                       data.get("end", ""))
                else:
                    events.delete_id(str(data.get("id", "")), str(data.get("date", "")))
                    message = ""
                self._json({"ok": True, "message": message})
            except ValueError as e:
                self._json({"ok": False, "message": str(e)})
        elif self.path == "/api/memory/delete":
            from fenix_tools import memory
            self._json({"ok": memory.forget_id(str(data.get("id", "")))})
        elif self.path == "/api/ping":
            STATE.last_ping = time.time()
            self._json({"ok": True})
        else:
            self.send_error(404)


def bank_loop() -> None:
    from fenix_tools import bank
    while True:
        time.sleep(20)
        try:
            if STATE.windows:  # so announcements are heard
                for text in bank.sync():
                    STATE.events.put({"type": "announce", "kind": "bank", "text": text, "private": True})
        except Exception as e:
            logging.warning("bank sync failed: %s", type(e).__name__)  # no details: they could hold account data


def watchdog(server: ThreadingHTTPServer) -> None:
    while True:
        time.sleep(5)
        if time.time() - STATE.last_ping > IDLE_SHUTDOWN_SECONDS and not STATE.busy.locked():
            logging.info("Window closed; shutting down.")
            server.shutdown()
            return


def main() -> None:
    global STATE
    fenix_config.ensure_file()
    if server_running():
        if MANAGED:  # the desktop app always gets a fresh backend of its own
            logging.info("Another Fenix backend is running; replacing it.")
            stop_running_server()
        elif running_version() == CODE_VERSION:  # already open and up to date: just bring up another window
            open_window()
            return
        else:
            logging.info("Running copy is outdated; restarting it.")
            stop_running_server()
    load_user_env()
    STATE = State()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    if MANAGED:
        parent = os.environ.get("FENIX_PARENT_PID")
        if parent and parent.isdigit():
            threading.Thread(target=exit_with_parent, args=(int(parent),), daemon=True).start()
    else:
        threading.Thread(target=watchdog, args=(server,), daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    threading.Thread(target=watch_loop, daemon=True).start()
    threading.Thread(target=bank_loop, daemon=True).start()
    logging.info("Fenix backend started on %s (%s, data in %s)", URL, "desktop app" if MANAGED else "browser window", DATA)
    if not MANAGED and "--no-window" not in sys.argv:
        open_window()
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Fenix app crashed")
        raise
