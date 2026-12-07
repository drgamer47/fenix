"""Small JSON lists saved in Fenix's data folder (%APPDATA%\\Fenix when installed): memory, reminders, watches."""
import json
import threading

from . import config

_lock = threading.RLock()


def _path(name: str):
    return config.DATA_DIR / f"{name}.json"


def load(name: str) -> list:
    with _lock:
        p = _path(name)
        if not p.exists():
            return []
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []


def save(name: str, items: list) -> None:
    with _lock:
        p = _path(name)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
        tmp.replace(p)  # atomic: a crash never leaves a half-written file


def update(name: str, fn):
    """Load, change and save in one locked step. fn(items) edits the list in place and may return a value."""
    with _lock:
        items = load(name)
        before = json.dumps(items)
        result = fn(items)
        if json.dumps(items) != before:  # only touch the disk when something changed
            save(name, items)
        return result


def best_match(items: list, text: str, key: str):
    """Index of the item whose `key` best matches `text` (substring first, then most shared words), or None."""
    t = text.strip().lower()
    if not t:
        return None
    for i, it in enumerate(items):
        if t in str(it.get(key, "")).lower():
            return i
    words = set(t.split())
    scored = [(len(words & set(str(it.get(key, "")).lower().split())), i) for i, it in enumerate(items)]
    scored = [s for s in scored if s[0] > 0]
    return max(scored)[1] if scored else None
