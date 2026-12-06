"""Computer control: files, shell commands, opening apps/URLs, system status."""
import ctypes
import datetime
import os
import platform
import shutil
import subprocess
from pathlib import Path

# Run PowerShell without flashing a console window (apps it opens still appear normally).
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

MAX_READ_CHARS = 50_000
MAX_OUTPUT_CHARS = 20_000


def _path(p: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(p))).resolve()


def system_info() -> str:
    """Get the computer's status: local time, OS, uptime, and disk space."""
    uptime_s = ctypes.windll.kernel32.GetTickCount64() // 1000 if os.name == "nt" else 0
    h, m = divmod(uptime_s // 60, 60)
    total, used, free = shutil.disk_usage(Path.home().anchor)
    gb = 1024 ** 3
    return (
        f"Local time: {datetime.datetime.now().strftime('%A %B %d %Y, %I:%M %p')}\n"
        f"Computer: {platform.node()} running {platform.system()} {platform.release()} ({platform.version()})\n"
        f"Uptime: {h}h {m}m\n"
        f"Disk {Path.home().anchor}: {free / gb:.0f} GB free of {total / gb:.0f} GB\n"
        f"User folder: {Path.home()}"
    )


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
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=timeout_seconds, creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL,  # a command that waits for keyboard input fails instead of hanging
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
    expanded = os.path.expandvars(os.path.expanduser(target))
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", "Start-Process -FilePath $args[0]", expanded],
        check=True, capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW,
        stdin=subprocess.DEVNULL,
    )
    return f"Opened {target}"
