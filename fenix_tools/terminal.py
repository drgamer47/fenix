"""The built-in terminal: real PowerShell and CMD sessions on this PC, shown by the desktop app.

The user types into them freely. Fenix only writes to the PowerShell one through run_command, which the user approves
each time. PowerShell is set up to mark where each command starts and ends, so Fenix can read just its output.
"""
import os
import re
import tempfile
import threading
import time
import uuid

SHELLS = ("powershell", "cmd")
KEEP = 400_000  # characters of scrollback kept per shell
MAX_OUTPUT = 20_000
# Fenix's own secrets are not handed to the shells (so a command's output can't contain them).
SECRETS = ("FENIX_TERM_KEY", "FENIX_PARENT_PID", "FENIX_INJECTED", "FENIX_PORT", "FENIX_DATA_DIR", "HA_TOKEN",
           "PLAID_CLIENT_ID", "PLAID_SECRET")

START, END = "\x1b]633;C\x07", re.compile(r"\x1b\]633;D;(True|False)\x07")
SETUP = (
    "function global:prompt { $ok = $?; \"$([char]27)]633;D;$ok$([char]7)PS $($PWD.Path)> \" };"
    "if (Get-Command PSConsoleHostReadLine -ErrorAction SilentlyContinue) {"
    " function global:PSConsoleHostReadLine {"
    # Which PSReadLine a Windows PowerShell loads depends on the PC (PowerShell 7's installer puts its newer one on the
    # system module path), and its ReadLine takes 2 or 3 arguments. Try the new form, then the old one; if neither
    # works, pause so a failure can never turn into a flood of empty prompts.
    " $ok = $?; $rl = [Microsoft.PowerShell.PSConsoleReadLine];"
    " try { $line = $rl::ReadLine($Host.Runspace, $ExecutionContext, $ok) }"
    " catch { try { $line = $rl::ReadLine($Host.Runspace, $ExecutionContext) }"
    " catch { Start-Sleep -Milliseconds 500; $line = '' } };"
    " [Console]::Write(\"$([char]27)]633;C$([char]7)\"); $line } }"
)

_sessions: dict = {}
_lock = threading.Lock()


def available() -> bool:
    """Only inside the desktop app, which is what can show it."""
    return bool(os.environ.get("FENIX_TERM_KEY"))


def clean_env() -> dict:
    hidden = set(SECRETS) | set(filter(None, os.environ.get("FENIX_INJECTED", "").split(",")))
    return {k: v for k, v in os.environ.items() if k.upper() not in hidden}


def plain(text: str) -> str:
    """Terminal output as ordinary text."""
    text = re.sub(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)", "", text)  # titles and markers
    text = re.sub(r"\x1b\[(\d*)C", lambda m: " " * int(m[1] or 1), text)  # cursor moved right = spaces
    text = re.sub(r"\x1b\[\d*(;\d*)?H", "\n", text)  # cursor moved elsewhere = new line
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[()][A-Z0-9]|\x1b.", "", text)
    lines = [line.rstrip("\r").split("\r")[-1].rstrip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class Session:
    def __init__(self, shell: str, cols: int = 120, rows: int = 20):
        from winpty import PtyProcess
        command = ["powershell.exe", "-NoLogo", "-NoExit", "-Command", SETUP] if shell == "powershell" else ["cmd.exe"]
        home = os.path.expanduser("~")
        self.proc = PtyProcess.spawn(command, cwd=home, env=clean_env(), dimensions=(rows, cols))
        self.id = uuid.uuid4().hex[:8]
        self.data, self.base = "", 0  # base = how many characters have been dropped from the front
        self.running = shell == "powershell"  # until its first prompt appears
        self.ran = False
        self.cond = threading.Condition()
        self.typing = threading.Lock()  # one writer of a Fenix command at a time
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while True:
                chunk = self.proc.read(8192)
                with self.cond:
                    tail = self.data[-32:] + chunk
                    started, ended = tail.rfind(START), max((m.start() for m in END.finditer(tail)), default=-1)
                    if max(started, ended) >= 0:
                        self.running = started > ended
                    self.data += chunk
                    if len(self.data) > KEEP:
                        self.base += len(self.data) - KEEP
                        self.data = self.data[-KEEP:]
                    self.cond.notify_all()
        except (EOFError, OSError):
            pass
        with self.cond:
            self.cond.notify_all()

    def alive(self) -> bool:
        return self.proc.isalive()

    def since(self, offset: int) -> str:
        return self.data[max(0, offset - self.base):]

    def end(self) -> int:
        return self.base + len(self.data)


def session(shell: str = "powershell", **size) -> Session:
    if shell not in SHELLS:
        raise ValueError("Unknown shell.")
    with _lock:
        current = _sessions.get(shell)
        if not current or not current.alive():
            current = _sessions[shell] = Session(shell, **size)
        return current


# ---------- the window ----------
def window(op: str, shell: str = "powershell", data: str = "", offset: int = 0, known: str = "", cols: int = 120,
           rows: int = 20) -> dict:
    cols, rows = max(20, min(int(cols), 400)), max(4, min(int(rows), 200))
    if op == "restart":
        with _lock:
            old = _sessions.pop(shell, None)
        if old and old.alive():
            old.proc.terminate(force=True)
    s = session(shell, cols=cols, rows=rows)
    if op == "write":
        s.proc.write(data)
    elif op == "resize":
        s.proc.setwinsize(rows, cols)
    elif op == "read":  # waits a while for something new, so output appears as it happens
        fresh = known != s.id
        offset = 0 if fresh else int(offset)
        with s.cond:
            if not fresh and offset >= s.end() and s.alive():
                s.cond.wait(timeout=15)
            return {"id": s.id, "fresh": fresh, "data": s.since(offset), "offset": s.end(), "alive": s.alive()}
    return {"id": s.id}


# ---------- Fenix ----------
def run(command: str, timeout_seconds: int = 60) -> str:
    """Type an approved command into the PowerShell session and return what it printed."""
    s = session()
    deadline = time.time() + 15
    while s.running and not s.ran and time.time() < deadline:  # a brand new shell is still starting
        time.sleep(0.2)
    with s.typing:
        if s.running:
            return ("The terminal is busy with something that is still running, so the command was not run. "
                    "Use terminal_output to see it.")
        text = command.replace("\r\n", "\n").strip().replace("\t", "    ")
        if "\n" in text or len(text) > 1500 or any(ord(c) < 32 for c in text):
            path = os.path.join(tempfile.gettempdir(), f"fenix-command-{uuid.uuid4().hex[:8]}.ps1")
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(text)
            text = f"Invoke-Expression ([IO.File]::ReadAllText('{path.replace(chr(39), chr(39) * 2)}'))"
        s.proc.write("\x1b")  # clear anything half-typed on the line
        time.sleep(0.2)
        mark = s.end()
        s.ran = True
        s.proc.write(text + "\r")
        deadline = time.time() + timeout_seconds
        while time.time() < deadline and s.alive():
            with s.cond:
                new = s.since(mark)
                done = END.search(new)
                if done:
                    break
                s.cond.wait(timeout=0.5)
        new = s.since(mark)
    done = END.search(new)
    body = new[:done.start()] if done else new
    body = body.split(START, 1)[1] if START in body else body.split("\r\n", 1)[-1]
    out = plain(body)
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT // 2] + "\n[...]\n" + out[-MAX_OUTPUT // 2:]
    if not done:
        return (f"Still running after {timeout_seconds} seconds; it was left running in the terminal. So far:\n"
                f"{out or '(nothing yet)'}")
    return f"{'succeeded' if done[1] == 'True' else 'failed'}\n{out or '(no output)'}"


def terminal_output(lines: int = 60, shell: str = "powershell") -> str:
    """The last lines shown in the built-in terminal.

    Args:
        lines: How many (1-300).
        shell: "powershell" or "cmd".
    """
    current = _sessions.get(shell)
    if not current:
        return "That terminal hasn't been opened."
    text = "\n".join(plain(current.data[-60_000:]).split("\n")[-max(1, min(lines, 300)):])[-MAX_OUTPUT:]
    state = " (a command is still running)" if shell == "powershell" and current.running else ""
    return f"Terminal{state}:\n{text or '(empty)'}"
