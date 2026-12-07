"""The calendar: one-off and repeating events, plus a work schedule that repeats every 14 days.

Saved in events.json in Fenix's data folder. The work schedule is whichever days of one 14-day stretch are worked,
which covers any two-week rotation without having to name the pattern.
"""
import calendar as _cal
import datetime
import re
import uuid

from . import store

NAME = "events"
REPEATS = ("none", "daily", "weekly", "every_2_weeks", "monthly", "yearly")
CYCLE = 14


def _date(text: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(str(text).strip())
    except ValueError:
        raise ValueError(f"'{text}' isn't a date. Use YYYY-MM-DD.")


def _time(text: str) -> str:
    text = str(text or "").strip()
    if not text:
        return ""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError(f"'{text}' isn't a time. Use 24-hour HH:MM.")
    return f"{int(m[1]):02d}:{m[2]}"


def _clock(hhmm: str) -> str:
    return datetime.datetime.strptime(hhmm, "%H:%M").strftime("%I:%M %p").lstrip("0")


def _occurs(e: dict, d: datetime.date) -> bool:
    if d.isoformat() in e.get("skip", []):
        return False
    first = _date(e["date"])
    if e.get("kind") == "work":
        return d >= first and (d - first).days % CYCLE in e["offsets"]
    repeat = e.get("repeat", "none")
    if repeat == "none":
        return d == first
    if d < first:
        return False
    if repeat == "daily":
        return True
    if repeat in ("weekly", "every_2_weeks"):
        return (d - first).days % (7 if repeat == "weekly" else 14) == 0
    # monthly / yearly: a date a month doesn't have (the 31st, Feb 29) lands on its last day
    if repeat == "yearly" and d.month != first.month:
        return False
    return d.day == min(first.day, _cal.monthrange(d.year, d.month)[1])


def between(start: datetime.date, end: datetime.date, with_log: bool = True) -> list[dict]:
    """Every occurrence from start to end inclusive, in date and time order."""
    items = store.load(NAME)
    found = []
    d = start
    while d <= end:
        for e in items:
            if _occurs(e, d):
                found.append({"id": e["id"], "date": d.isoformat(), "title": e["title"], "time": e.get("time", ""),
                              "end": e.get("end", ""), "kind": e.get("kind", "event"),
                              "repeat": e.get("repeat", "none")})
        d += datetime.timedelta(days=1)
    if with_log:
        found = _apply_log(found, start, end)
    return sorted(found, key=lambda x: (x["date"], x["time"], x["title"]))


def _apply_log(found: list, start: datetime.date, end: datetime.date) -> list:
    """Show logged days (worked times, sick, holiday) instead of the shift that was only scheduled."""
    from . import shifts  # shifts builds on this module
    for day, entry in shifts.entries().items():
        if start.isoformat() <= day <= end.isoformat():
            found = [o for o in found if not (o["date"] == day and o["kind"] in ("work", "shift"))]
            text = shifts.describe(entry)
            found.append({"id": "log", "date": day, "title": text[:1].upper() + text[1:], "time": "", "end": "",
                          "kind": "shift", "repeat": "none"})
    return found


def _describe(o: dict) -> str:
    when = f"{_clock(o['time'])}" + (f" to {_clock(o['end'])}" if o["end"] else "") if o["time"] else "all day"
    repeat = "" if o["kind"] == "work" or o["repeat"] == "none" else f", repeats {o['repeat'].replace('_', ' ')}"
    return f"{o['title']} ({when}{repeat})"


def add_event(title: str, date: str, time: str = "", end_time: str = "", repeat: str = "none",
              extra_shift: bool = False) -> str:
    """Put something on the calendar.

    Args:
        title: What it is, e.g. "Dentist", "Mom's birthday", "Rent due".
        date: First date, YYYY-MM-DD.
        time: Start time HH:MM (24-hour), empty for all day.
        end_time: End time HH:MM, optional.
        repeat: none, daily, weekly, every_2_weeks, monthly or yearly.
        extra_shift: True for a work shift outside the normal schedule (overtime, a swap).
    """
    title = " ".join(title.split())
    if not title:
        return "The event needs a title."
    if repeat not in REPEATS:
        return f"repeat must be one of: {', '.join(REPEATS)}."
    event = {"id": uuid.uuid4().hex[:8], "title": title, "date": _date(date).isoformat(), "time": _time(time),
             "end": _time(end_time), "repeat": repeat, "kind": "shift" if extra_shift else "event"}

    def add(items):
        same = ("title", "date", "time", "repeat", "kind")
        if any(all(it.get(k) == event[k] for k in same) for it in items):
            return "That's already on the calendar."
        items.append(event)
        day = _date(event["date"]).strftime("%A, %B %d %Y")
        return f"Added for {day}: {_describe(event)}"
    return store.update(NAME, add)


def set_work_schedule(work_dates: list, start_time: str = "", end_time: str = "") -> str:
    """Set the repeating work schedule, replacing any earlier one.

    Args:
        work_dates: Every date worked within one 14-day stretch, YYYY-MM-DD. It then repeats every 14 days.
        start_time: Shift start HH:MM (24-hour).
        end_time: Shift end HH:MM.
    """
    days = sorted({_date(d) for d in work_dates})
    if not days:
        return "Give at least one work date."
    if (days[-1] - days[0]).days >= CYCLE:
        return "Those dates span more than 14 days. Give the dates for just one two-week stretch."
    work = {"id": "work", "kind": "work", "title": "Work", "date": days[0].isoformat(),
            "offsets": [(d - days[0]).days for d in days], "time": _time(start_time), "end": _time(end_time),
            "skip": []}

    def replace(items):
        items[:] = [it for it in items if it.get("kind") != "work"] + [work]
    store.update(NAME, replace)
    return (f"Work schedule saved: {len(days)} shifts every 14 days from {days[0]:%A %B %d}. "
            f"Next two weeks of shifts: " +
            ", ".join(_date(o["date"]).strftime("%a %b %d") for o in
                      between(days[0], days[0] + datetime.timedelta(days=CYCLE - 1)) if o["kind"] == "work"))


def list_events(start_date: str = "", days: int = 14) -> str:
    """What's on the calendar, including work shifts.

    Args:
        start_date: First day YYYY-MM-DD; empty = today.
        days: How many days to list, 1-92.
    """
    start = _date(start_date) if start_date else datetime.date.today()
    end = start + datetime.timedelta(days=max(1, min(int(days), 92)) - 1)
    found = between(start, end)
    has_work = any(e.get("kind") == "work" for e in store.load(NAME))
    note = "" if has_work else "\n(No work schedule has been set yet.)"
    span = f"{start:%a %b %d} to {end:%a %b %d %Y}"
    if not found:
        return f"Nothing on the calendar from {span}." + note
    lines, last = [f"Calendar, {span}:"], ""
    for o in found:
        if o["date"] != last:
            last = o["date"]
            lines.append(_date(last).strftime("%A %b %d:"))
        lines.append(f"  {_describe(o)}")
    return "\n".join(lines) + note


def remove_event(text: str, date: str = "") -> str:
    """Take something off the calendar.

    Args:
        text: Words from the title, or "work" for work shifts.
        date: YYYY-MM-DD to remove only that day's occurrence (e.g. a called-off shift); empty removes it entirely.
    """
    day = _date(date) if date else None

    def remove(items):
        pool = [it for it in items if day is None or _occurs(it, day)]
        i = store.best_match(pool, text, "title")
        if i is None:
            return f"Nothing matching '{text}'" + (f" on {day:%b %d}." if day else ".")
        return _delete(items, pool[i], day)
    return store.update(NAME, remove)


def delete_id(event_id: str, date: str = "") -> bool:
    day = _date(date) if date else None
    if event_id == "log" and day:
        from . import shifts
        shifts.clear_shift(day.isoformat())
        return True

    def remove(items):
        match = next((it for it in items if it["id"] == event_id), None)
        if match:
            _delete(items, match, day)
        return bool(match)
    return store.update(NAME, remove)


def _delete(items: list, e: dict, day) -> str:
    repeats = e.get("kind") == "work" or e.get("repeat", "none") != "none"
    if day and repeats:
        e.setdefault("skip", []).append(day.isoformat())
        return f"Removed {e['title']} on {day:%A %b %d} only; the rest stays."
    items.remove(e)
    return f"Removed {e['title']}" + (" (every occurrence)." if repeats else ".")


def view(month: str = "") -> dict:
    """What the calendar window shows: the weeks (Sunday first) around a month, and the coming days."""
    today = datetime.date.today()
    first = _date(f"{month}-01") if month else today.replace(day=1)
    start = first - datetime.timedelta(days=(first.weekday() + 1) % 7)
    end = start + datetime.timedelta(days=41)
    work = next((e for e in store.load(NAME) if e.get("kind") == "work"), None)
    return {"month": first.strftime("%Y-%m"), "label": first.strftime("%B %Y"), "today": today.isoformat(),
            "start": start.isoformat(), "items": between(start, end),
            "upcoming": between(today, today + datetime.timedelta(days=13))[:8],
            "work": {"time": work.get("time", ""), "end": work.get("end", "")} if work else None}
