"""Artifacts: small interactive pages Fenix builds (trackers, calculators, games...), saved in the data folder.

The window shows each one in a sealed frame. A page keeps what the user does in `fenix.data` (saved with
`fenix.save(...)`), which Fenix can also read and change; that is how the two of them share one artifact.
"""
import datetime
import json
import re
import time
import uuid

from . import config, store

NAME = "artifacts"
MAX_HTML, MAX_DATA = 300_000, 200_000

notify = None  # (event dict) -> None, plugged in by app.py to open or refresh the artifact in the window


def _file(artifact_id: str):
    folder = config.DATA_DIR / "artifacts"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{artifact_id}.html"


def _find(items: list, which: str):
    """The artifact with this id, else the best title match; the most recent one if nothing is named."""
    which = (which or "").strip()
    if not which:
        return max(items, key=lambda a: a["updated"], default=None)
    match = next((a for a in items if a["id"] == which), None)
    if match:
        return match
    i = store.best_match(items, which, "title")
    return None if i is None else items[i]


def _show(artifact_id: str) -> None:
    if notify:
        notify({"type": "artifact", "id": artifact_id, "expires": time.time() + 30})


def _stamp() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _json(text: str):
    if len(text) > MAX_DATA:
        raise ValueError("That's too much data for an artifact.")
    try:
        return json.loads(text)
    except ValueError:
        raise ValueError("data_json isn't valid JSON.")


def create_artifact(title: str, html: str, data_json: str = "") -> str:
    """Build a new artifact and show it.

    Args:
        title: Short name.
        html: A complete self-contained page.
        data_json: Starting value of fenix.data, as JSON.
    """
    title = " ".join(title.split())[:80] or "Untitled"
    if not html.strip():
        return "The artifact has no content."
    if len(html) > MAX_HTML:
        return "That page is too big for an artifact."
    item = {"id": uuid.uuid4().hex[:8], "title": title, "updated": _stamp(),
            "data": _json(data_json) if data_json.strip() else None}
    _file(item["id"]).write_text(html, encoding="utf-8")
    store.update(NAME, lambda items: items.append(item))
    _show(item["id"])
    return f"Created and opened '{title}' (id {item['id']})."


def update_artifact(artifact: str, html: str = "", old_text: str = "", new_text: str = "") -> str:
    """Change an artifact's page; its saved data is kept.

    Args:
        artifact: Id or title; empty = most recent.
        html: A whole new page (leave empty to edit in place).
        old_text: Exact text in the current page to replace; must appear once.
        new_text: What to put there.
    """
    items = store.load(NAME)
    item = _find(items, artifact)
    if not item:
        return "No artifact like that."
    if not html:
        current = _file(item["id"]).read_text(encoding="utf-8")
        count = current.count(old_text) if old_text else 0
        if count != 1:
            return f"old_text must appear exactly once (it appears {count} times). Read the artifact and try again."
        html = current.replace(old_text, new_text)
    if len(html) > MAX_HTML:
        return "That page is too big for an artifact."
    _file(item["id"]).write_text(html, encoding="utf-8")
    _touch(item["id"])
    _show(item["id"])
    return f"Updated '{item['title']}'."


def _touch(artifact_id: str, **changes) -> bool:
    def apply(items):
        for it in items:
            if it["id"] == artifact_id:
                it.update(changes, updated=_stamp())
                return True
        return False
    return store.update(NAME, apply)


def set_artifact_data(artifact: str, data_json: str) -> str:
    """Replace an artifact's data (what the user sees in it) and show it.

    Args:
        artifact: Id or title; empty = most recent.
        data_json: The complete new fenix.data, as JSON. Read the artifact first so nothing is lost.
    """
    item = _find(store.load(NAME), artifact)
    if not item:
        return "No artifact like that."
    _touch(item["id"], data=_json(data_json))
    _show(item["id"])
    return f"'{item['title']}' updated on screen."


def read_artifact(artifact: str = "", include_html: bool = False) -> str:
    """See what is in an artifact right now, including the user's changes.

    Args:
        artifact: Id or title; empty = most recent.
        include_html: Also return the page's source (needed before editing it).
    """
    item = _find(store.load(NAME), artifact)
    if not item:
        return "No artifact like that."
    text = f"'{item['title']}' (id {item['id']}). fenix.data = {json.dumps(item['data'])}"
    if include_html:
        text += "\n\nPage source:\n" + _file(item["id"]).read_text(encoding="utf-8")
    return text


def show_artifact(artifact: str = "") -> str:
    """Open a saved artifact on screen.

    Args:
        artifact: Id or title; empty = most recent.
    """
    items = store.load(NAME)
    item = _find(items, artifact)
    if not item:
        return "Saved artifacts: " + (", ".join(a["title"] for a in items) or "none yet") + "."
    _show(item["id"])
    return f"Opened '{item['title']}'. All saved: " + ", ".join(a["title"] for a in items) + "."


# ---- used by the window ----
def listing() -> list[dict]:
    items = sorted(store.load(NAME), key=lambda a: a["updated"], reverse=True)
    return [{"id": a["id"], "title": a["title"]} for a in items]


def get(artifact_id: str):
    item = next((a for a in store.load(NAME) if a["id"] == artifact_id), None)
    if not item:
        return None
    return {"id": item["id"], "title": item["title"], "data": item["data"],
            "html": _file(item["id"]).read_text(encoding="utf-8")}


def save_data(artifact_id: str, data) -> bool:
    if len(json.dumps(data)) > MAX_DATA:
        return False
    return _touch(artifact_id, data=data)


def delete(artifact_id: str) -> bool:
    if not re.fullmatch(r"[0-9a-f]{8}", artifact_id):
        return False

    def remove(items):
        n = len(items)
        items[:] = [a for a in items if a["id"] != artifact_id]
        return len(items) < n
    found = store.update(NAME, remove)
    if found:
        _file(artifact_id).unlink(missing_ok=True)
    return found
