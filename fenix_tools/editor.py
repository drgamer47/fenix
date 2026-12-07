"""What the user has open in the code editor, as reported by the desktop app."""
_state = {"folder": "", "file": "", "line": 0, "selection": "", "unsaved": []}
_visible = False  # is the code panel on screen


def report(folder: str = "", file: str = "", line: int = 0, selection: str = "", unsaved: list | None = None) -> None:
    _state.update(folder=str(folder), file=str(file), line=int(line or 0), selection=str(selection)[:4000],
                  unsaved=[str(u) for u in (unsaved or [])][:50])


def show(visible: bool) -> None:
    global _visible
    _visible = bool(visible)


def hint() -> str:
    """A note sent with each message while the panel is open, so "how does this work" means the code."""
    if not (_visible and _state["file"]):
        return ""
    name = _state["file"].replace("\\", "/").rsplit("/", 1)[-1]
    marked = " with some of it highlighted" if _state["selection"] else ""
    return (f"[The code editor is open on screen showing {name}{marked}. A question or request about \"this\" with "
            "no other subject means that code: call editor_status. Ignore this note if they are talking about "
            "something else.]\n")


def editor_status() -> str:
    """The file open in Fenix's code editor, the highlighted text, and which files have unsaved edits."""
    if not _state["folder"]:
        return "The code editor hasn't been opened."
    if not _state["file"]:
        return f"The editor is showing the folder {_state['folder']} with no file open."
    lines = [f"Open file: {_state['file']} (cursor on line {_state['line']}). Read it with read_file."]
    if _state["unsaved"]:
        lines.append(f"Unsaved edits in: {', '.join(_state['unsaved'])}. The copy on disk is older than what the user "
                     "sees; ask them to save before reading or changing those.")
    if _state["selection"]:
        lines.append(f"Highlighted text:\n{_state['selection']}")
    return "\n".join(lines)
