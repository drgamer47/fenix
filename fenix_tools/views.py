"""Opening and closing Fenix's own panels, since the top bar only shows New chat.

This only shows or hides things. Opening a panel never unlocks, runs or sends anything.
"""
from . import presence

NAMES = {"camera": "camera", "code": "code editor", "terminal": "terminal", "library": "library",
         "calendar": "calendar", "artifacts": "artifacts", "side_panel": "side panel", "listening": "listening",
         "voice": "voice", "car": "car dashboard"}

change = None  # (view, open) -> None, plugged in by app.py


def show_view(view: str, open: bool = True) -> str:
    """Open or close one of Fenix's panels.

    Args:
        view: Which one.
        open: True to open or turn on, False to close or turn off.
    """
    if view not in NAMES:
        return f"There's no '{view}' view."
    if change is None:
        return "That only works in the Fenix app."
    if open and presence.hidden and view in ("library", "terminal", "code"):
        return "The screen is hidden because the user stepped away. They need to press Show first."
    change(view, bool(open))
    if view == "listening":
        return "Listening is on." if open else "Listening is off."
    if view == "voice":
        return "Your replies are spoken again." if open else "You are muted: replies show as text until asked to speak again."
    return f"{'Opened' if open else 'Closed'} the {NAMES[view]}."
