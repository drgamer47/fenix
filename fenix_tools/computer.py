"""Computer control: files, shell commands, opening apps/URLs, system status."""
import ctypes
import datetime
import logging
import os
import platform
import shutil
import subprocess
from pathlib import Path

from . import terminal

# Run PowerShell without flashing a console window (apps it opens still appear normally).
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MAX_READ_CHARS = 50_000
MAX_OUTPUT_CHARS = 20_000


# Where Windows really keeps these folders: OneDrive and others move them, so ~/Desktop may not be the desktop.
_SHELL_FOLDERS = {"desktop": "Desktop", "documents": "Personal", "pictures": "My Pictures",
                  "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}


def known_folders() -> dict:
    """{"desktop": real path, ...} from the registry; empty where unavailable."""
    found = {}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            for name, value in _SHELL_FOLDERS.items():
                try:
                    found[name] = os.path.expandvars(winreg.QueryValueEx(key, value)[0])
                except OSError:
                    pass
    except (ImportError, OSError):
        pass
    return found


def _expand(p: str) -> str:
    """Expand ~ and %VARIABLES%, sending ~/Desktop and friends to the folders Windows actually uses."""
    parts = p.replace("\\", "/").split("/", 2)
    if len(parts) > 1 and parts[0] == "~":
        real = known_folders().get(parts[1].lower())
        if real:
            return os.path.join(real, *parts[2:])
    return os.path.expandvars(os.path.expanduser(p))


def _path(p: str) -> Path:
    return Path(_expand(p)).resolve()


def drives() -> list:
    """One line per drive: letter, kind, size, used, free. A locked or empty drive is said to be so, never shown as 0."""
    if os.name != "nt":
        return []
    kinds = {2: "removable", 3: "internal", 4: "network", 5: "disc", 6: "RAM disk"}
    mask, gb, lines = ctypes.windll.kernel32.GetLogicalDrives(), 1024 ** 3, []
    for i in range(26):
        if not mask >> i & 1:
            continue
        root = f"{chr(65 + i)}:\\"
        kind = kinds.get(ctypes.windll.kernel32.GetDriveTypeW(root), "other")
        try:
            total, used, free = shutil.disk_usage(root)
        except OSError:
            total = 0
        if total <= 0:
            lines.append(f"Drive {root} ({kind}): not readable right now (locked, e.g. by BitLocker, or no media). "
                         "Its size and free space are unknown, NOT zero.")
        else:
            lines.append(f"Drive {root} ({kind}): {total / gb:.0f} GB total, {used / gb:.0f} GB used, "
                         f"{free / gb:.0f} GB free")
    return lines


def system_info() -> str:
    """Get the computer's status: local time, OS, uptime, and the size, used and free space of every drive."""
    uptime_s = ctypes.windll.kernel32.GetTickCount64() // 1000 if os.name == "nt" else 0
    h, m = divmod(uptime_s // 60, 60)
    return "\n".join([
        f"Local time: {datetime.datetime.now().strftime('%A %B %d %Y, %I:%M %p')}",
        f"Computer: {platform.node()} running {platform.system()} {platform.release()} ({platform.version()})",
        f"Uptime: {h}h {m}m",
        *drives(),
        f"User folder: {Path.home()}",
    ])


def list_directory(path: str = "~") -> str:
    """List the files and folders in a directory.

    Args:
        path: Folder path. Supports ~ for the user's home folder, e.g. "~/Downloads".
    """
    p = _path(path)
    entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    lines = [f"{p} ({len(entries)} items):"]
    for e in entries[:300]:
        try:
            info = "<dir>" if e.is_dir() else f"{e.stat().st_size:,} bytes"
        except OSError:
            info = "?"
        lines.append(f"  {e.name}  [{info}]")
    if len(entries) > 300:
        lines.append(f"  ... and {len(entries) - 300} more")
    return "\n".join(lines)


def read_file(path: str) -> str:
    """Read a text file.

    Args:
        path: File path. Supports ~ for the home folder.
    """
    text = _path(path).read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_READ_CHARS:
        return text[:MAX_READ_CHARS] + f"\n\n[truncated: file has {len(text):,} characters]"
    return text


def search_files(pattern: str, folder: str = "~", limit: int = 50) -> str:
    """Find files by name pattern, searching subfolders.

    Args:
        pattern: Glob pattern, e.g. "*.pdf" or "*resume*".
        folder: Folder to search in. Supports ~.
        limit: Maximum results.
    """
    root = _path(folder)
    results = []
    for p in root.rglob(pattern):
        results.append(str(p))
        if len(results) >= limit:
            break
    return "\n".join(results) if results else f"No files matching {pattern} under {root}."


def edit_file(path: str, old_text: str, new_text: str) -> str:
    """Replace one exact piece of text in a file. Asks the user first.

    Args:
        path: File path. Supports ~.
        old_text: Text to replace; it must appear exactly once.
        new_text: What to put there.
    """
    p = _path(path)
    with open(p, encoding="utf-8", newline="") as f:  # keep the file's own line endings
        text = f.read()
    if "\r\n" in text:
        old_text, new_text = (s.replace("\r\n", "\n").replace("\n", "\r\n") for s in (old_text, new_text))
    count = text.count(old_text) if old_text else 0
    if count != 1:
        return f"Nothing changed: old_text must appear exactly once (it appears {count} times). Read the file again."
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text.replace(old_text, new_text))
    return f"Changed {p}"


def write_file(path: str, content: str, append: bool = False) -> str:
    """Create or overwrite a text file (or append to it). Asks the user first.

    Args:
        path: File path. Supports ~.
        content: Text to write.
        append: If true, add to the end instead of overwriting.
    """
    p = _path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a" if append else "w", encoding="utf-8") as f:
        f.write(content)
    return f"Wrote {len(content):,} characters to {p}"


def run_command(command: str, timeout_seconds: int = 60) -> str:
    """Run a PowerShell command on this Windows PC and return its output. Asks the user first.

    Args:
        command: The PowerShell command to run.
        timeout_seconds: Give up after this many seconds.
    """
    timeout_seconds = max(1, min(int(timeout_seconds), 300))
    if terminal.available():  # in the desktop app it runs in the built-in terminal, where the user can watch
        try:
            return terminal.run(command, timeout_seconds)
        except Exception:
            logging.getLogger("fenix").exception("terminal run failed; running it hidden")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=timeout_seconds, creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL,  # a command that waits for keyboard input fails instead of hanging
            env=terminal.clean_env(),
        )
    except subprocess.TimeoutExpired:
        return f"The command was still running after {timeout_seconds} seconds and was stopped."
    out = (proc.stdout + ("\n[stderr]\n" + proc.stderr if proc.stderr.strip() else "")).strip()
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS] + "\n[output truncated]"
    return f"exit code {proc.returncode}\n{out or '(no output)'}"


def open_item(target: str) -> str:
    """Open an app, file, folder, or website, like double-clicking it.

    Args:
        target: A URL ("https://..."), a file or folder path, or an app name like "notepad", "calc", "spotify".
    """
    # os.startfile is Windows' own "double-click": the target is never turned into command text.
    # Web addresses are passed as written. They open without asking, so nothing in them is expanded
    # (a %VARIABLE% could otherwise carry a secret out to a website).
    target = target.strip()
    is_web = target.lower().startswith(("http://", "https://"))
    os.startfile(target if is_web else _expand(target))
    return f"Opened {target}"
