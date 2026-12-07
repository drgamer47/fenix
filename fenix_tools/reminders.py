"""Reminders and timers. The backend's background loop announces them out loud when they're due."""
import datetime
import uuid

from . import store

NAME = "reminders"
FMT = "%Y-%m-%d %H:%M"


def _when(it: dict) -> datetime.datetime:
    return datetime.datetime.fromisoformat(it["due"])


def _say(dt: datetime.datetime) -> str:
    today = datetime.date.today()
    day = "today" if dt.date() == today else "tomorrow" if dt.date() == today + datetime.timedelta(days=1) \
        else dt.strftime("%a %b %d").replace(" 0", " ")
    return f"{dt.strftime('%I:%M %p').lstrip('0')} {day}"


def set_reminder(message: str, at_local_time: str, repeat: str = "none") -> str:
    """Set a reminder or timer that Fenix will announce out loud.

    Args:
        message: What to remind the user about, e.g. "check the oven".
        at_local_time: When, in local time, formatted "YYYY-MM-DD HH:MM" (convert "in 20 minutes" using the
            current local time).
        repeat: "none" or "daily".
    """
    try:
        due = datetime.datetime.strptime(at_local_time.strip(), FMT)
    except ValueError:
        return f"Couldn't read the time '{at_local_time}'. Use YYYY-MM-DD HH:MM."
    now = datetime.datetime.now()
    if due <= now - datetime.timedelta(minutes=1):
        if repeat == "daily":
            while due <= now:
                due += datetime.timedelta(days=1)
        else:
            return f"{at_local_time} is in the past."
    item = {"id": uuid.uuid4().hex[:8], "message": message.strip(), "due": due.isoformat(timespec="minutes"),
            "repeat": "daily" if repeat == "daily" else "none"}
    store.update(NAME, lambda items: items.append(item))
    return f"Reminder set for {_say(due)}{' (every day)' if item['repeat'] == 'daily' else ''}: {item['message']}"


def upcoming() -> list[dict]:
    return sorted(store.load(NAME), key=_when)


def list_reminders() -> str:
    """List the user's upcoming reminders and timers."""
    items = upcoming()
    if not items:
        return "No reminders set."
    return "\n".join(f"- {_say(_when(it))}{' (daily)' if it['repeat'] == 'daily' else ''}: {it['message']}"
                     for it in items)


def cancel_reminder(text: str) -> str:
    """Cancel a reminder.

    Args:
        text: Words from the reminder's message (or "all" to cancel every reminder).
    """
    def remove(items):
        if text.strip().lower() == "all":
            n = len(items); items.clear()
            return f"Cancelled all {n} reminders."
        i = store.best_match(items, text, "message")
        if i is None:
            return f"No reminder matching '{text}'."
        return f"Cancelled: {items.pop(i)['message']}"
    return store.update(NAME, remove)


def due_now(startup: bool = False) -> list[str]:
    """Pop reminders that are due and return what to announce. Daily ones move to tomorrow."""
    now = datetime.datetime.now()

    def take(items):
        out = []
        for it in list(items):
            due = _when(it)
            if due > now:
                continue
            late = now - due > datetime.timedelta(minutes=5)
            msg = f"Captain, {'a reminder you missed earlier' if late and startup else 'reminder'}: {it['message']}"
            out.append(msg)
            if it["repeat"] == "daily":
                while due <= now:
                    due += datetime.timedelta(days=1)
                it["due"] = due.isoformat(timespec="minutes")
            else:
                items.remove(it)
        return out
    return store.update(NAME, take)
