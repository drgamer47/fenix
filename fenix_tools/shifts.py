"""Shift log and paycheck totals.

What actually happened on a day (clock times, sick hours, holiday pay) is saved in shifts.json; pay rules are saved
in pay.json. Totals are worked out here rather than by the model, using the log where there is one and the calendar's
work schedule (at the user's typical length) for days not logged yet.
"""
import datetime

from . import events, store

LOG = "shifts"
PAY = "pay"  # a one-item list, so it shares the store's file handling
DEFAULTS = {"hourly_rate": 0.0, "overtime_rate": 0.0, "overtime_after_hours": 0.0, "bonus_per_shift": 0.0,
            "holiday_hours": 0.0, "deduction_percent": 0.0, "typical_hours_low": 0.0, "typical_hours_high": 0.0,
            "period_start": "", "period_days": 14, "payday_days_after": 0, "sick_total": None}


def _settings() -> dict:
    saved = store.load(PAY)
    return {**DEFAULTS, **(saved[0] if saved else {})}


def entries() -> dict:
    """date -> what was logged for it."""
    return {e["date"]: e for e in store.load(LOG)}


def _minutes(hhmm: str) -> int:
    h, m = events._time(hhmm).split(":")
    return int(h) * 60 + int(m)


def paid_hours(clock_in: str, clock_out: str) -> float:
    """Length of a shift to the nearest 15 minutes; a clock-out earlier than the clock-in is the next day."""
    length = (_minutes(clock_out) - _minutes(clock_in)) % (24 * 60)
    return ((length + 7) // 15) * 0.25


def describe(e: dict) -> str:
    parts = []
    if e.get("clock_in") and e.get("clock_out"):
        parts.append(f"worked {events._clock(e['clock_in'])} to {events._clock(e['clock_out'])} "
                     f"({paid_hours(e['clock_in'], e['clock_out']):g} h)")
    elif e.get("clock_in"):
        parts.append(f"clocked in {events._clock(e['clock_in'])}")
    if e.get("sick_hours"):
        parts.append(f"{e['sick_hours']:g} sick hours")
    if e.get("holiday"):
        parts.append("holiday pay")
    if e.get("off"):
        parts.append("off, unpaid")
    return ", ".join(parts)


def log_shift(date: str, clock_in: str = "", clock_out: str = "", sick_hours: float = 0, holiday: bool = False,
              off: bool = False) -> str:
    """Record what happened on a day. Clock times add to what is already logged for that day.

    Args:
        date: YYYY-MM-DD the shift started.
        clock_in: HH:MM 24-hour.
        clock_out: HH:MM 24-hour.
        sick_hours: Sick hours used that day.
        holiday: The day pays holiday hours.
        off: Did not work and isn't paid (called off, traded away).
    """
    day = events._date(date).isoformat()
    sick_hours = float(sick_hours or 0)
    if not 0 <= sick_hours <= 24:
        return "Sick hours must be between 0 and 24."
    clock_in, clock_out = events._time(clock_in), events._time(clock_out)
    if not (clock_in or clock_out or sick_hours or holiday or off):
        return "Say what to log: clock times, sick hours, holiday or off."

    def save(items):
        old = next((e for e in items if e["date"] == day), {"date": day})
        new = dict(old)
        if off or (sick_hours and not (clock_in or clock_out)):  # a whole day off replaces worked times
            new.pop("clock_in", None)
            new.pop("clock_out", None)
            new["sick_hours"] = 0
        if clock_in or clock_out:
            new["off"] = False
        if off:
            new.update(off=True)
        elif sick_hours:
            new.update(sick_hours=sick_hours, off=False)
        if clock_in:
            new["clock_in"] = clock_in
        if clock_out:
            new["clock_out"] = clock_out
        if holiday:
            new["holiday"] = True
        items[:] = sorted([e for e in items if e["date"] != day] + [new], key=lambda e: e["date"])
        return new
    saved = store.update(LOG, save)
    note = ""
    if bool(saved.get("clock_in")) != bool(saved.get("clock_out")):
        note = " Clock-in and clock-out are both needed before it counts; until then the typical length is used."
    left = sick_left()
    if sick_hours and left is not None:
        note += f" Sick hours left: {left:g}."
    return f"Saved for {events._date(day):%A %b %d}: {describe(saved)}.{note}"


def clear_shift(date: str) -> str:
    """Delete what was logged for a day, going back to the schedule.

    Args:
        date: YYYY-MM-DD.
    """
    day = events._date(date).isoformat()

    def remove(items):
        n = len(items)
        items[:] = [e for e in items if e["date"] != day]
        return len(items) < n
    found = store.update(LOG, remove)
    return f"Cleared the log for {day}." if found else f"Nothing was logged for {day}."


def sick_left():
    total = _settings()["sick_total"]
    if total is None:
        return None
    return round(total - sum(e.get("sick_hours", 0) for e in store.load(LOG)), 2)


def set_pay(hourly_rate: float = -1, overtime_rate: float = -1, overtime_after_hours: float = -1,
            bonus_per_shift: float = -1, holiday_hours: float = -1, deduction_percent: float = -1,
            typical_hours_low: float = -1, typical_hours_high: float = -1, period_start: str = "",
            period_days: int = -1, payday_days_after: int = -1, sick_balance: float = -1) -> str:
    """Save or change the user's pay rules. Only the values given are changed.

    Args:
        hourly_rate: Regular pay per hour.
        overtime_rate: Pay per overtime hour.
        overtime_after_hours: Worked hours per pay period before overtime starts.
        bonus_per_shift: Extra paid for each shift clocked into.
        holiday_hours: Straight-time hours a holiday pays.
        deduction_percent: Share taken out for taxes and deductions.
        typical_hours_low: Usual shortest shift length, for days not logged yet.
        typical_hours_high: Usual longest shift length.
        period_start: First day of any one pay period, YYYY-MM-DD.
        period_days: Length of a pay period.
        payday_days_after: Days from the period's last day to payday.
        sick_balance: Sick hours available right now.
    """
    given = {"hourly_rate": hourly_rate, "overtime_rate": overtime_rate, "overtime_after_hours": overtime_after_hours,
             "bonus_per_shift": bonus_per_shift, "holiday_hours": holiday_hours,
             "deduction_percent": deduction_percent, "typical_hours_low": typical_hours_low,
             "typical_hours_high": typical_hours_high, "period_days": period_days,
             "payday_days_after": payday_days_after}
    changes = {k: v for k, v in given.items() if v >= 0}
    if period_start:
        changes["period_start"] = events._date(period_start).isoformat()
    if sick_balance >= 0:  # stored as the total before anything logged, so logging keeps it current
        changes["sick_total"] = sick_balance + sum(e.get("sick_hours", 0) for e in store.load(LOG))

    def save(items):
        items[:] = [{**(items[0] if items else {}), **changes}]
    store.update(PAY, save)
    return f"Pay settings saved ({len(changes)} changed)."


def _period(day: datetime.date, cfg: dict) -> tuple[datetime.date, datetime.date]:
    length = max(1, int(cfg["period_days"]))
    anchor = events._date(cfg["period_start"])
    start = day - datetime.timedelta(days=(day - anchor).days % length)
    return start, start + datetime.timedelta(days=length - 1)


def _totals(days: list, cfg: dict, typical: float) -> dict:
    worked = sick = holiday = bonus_count = 0
    for d in days:
        e = d["entry"]
        if e is None:
            if d["scheduled"]:
                worked += typical
                bonus_count += 1
            continue
        if e.get("holiday"):
            holiday += cfg["holiday_hours"]
        sick += e.get("sick_hours", 0)
        if e.get("clock_in") and e.get("clock_out"):
            worked += paid_hours(e["clock_in"], e["clock_out"])
            bonus_count += 1
        elif e.get("clock_in") or (d["scheduled"] and not (e.get("off") or e.get("sick_hours"))):
            worked += typical  # clocked in but not out yet, or a scheduled shift that only earns holiday pay too
            bonus_count += 1
    overtime = max(0, worked - cfg["overtime_after_hours"]) if cfg["overtime_after_hours"] else 0
    pay = {"regular": (worked - overtime) * cfg["hourly_rate"], "overtime": overtime * cfg["overtime_rate"],
           "bonus": bonus_count * cfg["bonus_per_shift"], "sick": sick * cfg["hourly_rate"],
           "holiday": holiday * cfg["hourly_rate"]}
    gross = sum(pay.values())
    return {"worked": worked, "overtime_hours": overtime, "sick_hours": sick, "holiday_hours": holiday,
            "shifts": bonus_count, **pay, "gross": gross, "take_home": gross * (1 - cfg["deduction_percent"] / 100)}


def pay_summary(date: str = "") -> str:
    """Hours and pay for the pay period containing a date, from the shift log and work schedule.

    Args:
        date: Any day in the wanted period, YYYY-MM-DD; empty = today.
    """
    cfg = _settings()
    if not (cfg["hourly_rate"] and cfg["period_start"]):
        return "Pay isn't set up. Ask for the hourly rate and a pay period start date, then use set_pay."
    start, end = _period(events._date(date) if date else datetime.date.today(), cfg)
    log, days = entries(), []
    scheduled = {o["date"] for o in events.between(start, end, with_log=False) if o["kind"] in ("work", "shift")}
    d = start
    while d <= end:
        iso = d.isoformat()
        if iso in log or iso in scheduled:
            days.append({"date": d, "entry": log.get(iso), "scheduled": iso in scheduled})
        d += datetime.timedelta(days=1)
    low = _totals(days, cfg, cfg["typical_hours_low"])
    high = _totals(days, cfg, cfg["typical_hours_high"] or cfg["typical_hours_low"])

    def span(key, money=False):
        fmt = (lambda v: f"${v:,.2f}") if money else (lambda v: f"{v:g}")
        return fmt(low[key]) if abs(low[key] - high[key]) < 0.005 else f"{fmt(low[key])} to {fmt(high[key])}"

    lines = [f"Pay period {start:%a %b %d} to {end:%a %b %d %Y}"
             + (f", payday {end + datetime.timedelta(days=cfg['payday_days_after']):%a %b %d}"
                if cfg["payday_days_after"] else "") + "."]
    for x in days:
        what = describe(x["entry"]) if x["entry"] else "scheduled, not logged yet (typical length assumed)"
        lines.append(f"  {x['date']:%a %b %d}: {what}")
    if not days:
        lines.append("  No shifts scheduled or logged. Is the work schedule set on the calendar?")
    lines += [f"Shifts worked: {span('shifts')}. Worked hours: {span('worked')} (overtime {span('overtime_hours')}). "
              f"Sick hours: {span('sick_hours')}. Holiday hours: {span('holiday_hours')}.",
              f"Regular {span('regular', True)}, overtime {span('overtime', True)}, bonuses {span('bonus', True)}, "
              f"sick {span('sick', True)}, holiday {span('holiday', True)}.",
              f"Gross {span('gross', True)}. Estimated take-home after {cfg['deduction_percent']:g}% deductions: "
              f"{span('take_home', True)}."]
    left = sick_left()
    if left is not None:
        lines.append(f"Sick hours left: {left:g}.")
    return "\n".join(lines)
