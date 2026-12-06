"""Renders the phoenix emblem from web/index.html into web/fenix.ico (and fenix.png) using headless Edge.

Run after changing the emblem:  .venv\\Scripts\\python.exe make_icon.py
"""
import os
import re
import struct
import subprocess
import tempfile
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def edge() -> str:
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        p = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if p.is_file():
            return str(p)
    raise SystemExit("Microsoft Edge not found")


def emblem_svg() -> str:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    defs = re.search(r"<defs>.*?</defs>", html, re.S).group(0)
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%">{defs}<use href="#emblem"/></svg>'


def render(size: int, tmp: Path) -> bytes:
    page = tmp / f"icon{size}.html"
    page.write_text(f"<html><body style='margin:0;background:transparent;overflow:hidden'>"
                    f"<div style='width:{size}px;height:{size}px'>{emblem_svg()}</div></body></html>", encoding="utf-8")
    out = tmp / f"icon{size}.png"
    subprocess.run([edge(), "--headless", "--disable-gpu", "--hide-scrollbars", f"--screenshot={out}",
                    f"--window-size={size},{size}", "--default-background-color=00000000",
                    f"--user-data-dir={tmp / 'profile'}", page.as_uri()],
                   check=True, capture_output=True, timeout=60)
    return out.read_bytes()


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        images = [render(s, tmp) for s in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for s, data in zip(SIZES, images):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    # Windows caches shortcut icons by file name, so a changed icon gets a new name (phoenix.ico).
    (WEB / "phoenix.ico").write_bytes(header + entries + b"".join(images))
    (WEB / "phoenix.png").write_bytes(images[-1])  # also the window/taskbar icon (served at /icon.png)
    print(f"Wrote {WEB / 'phoenix.ico'} ({', '.join(map(str, SIZES))} px)")


if __name__ == "__main__":
    main()
