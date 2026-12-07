"""Side income and card payoff: delivery earnings, what went to the card, and how far each goal has to go.

Entries are saved in dash.json; the card's goals and auto-pay rates in card.json. The sums are done here rather than
by the model.
"""
import datetime
import uuid
from decimal import ROUND_HALF_UP, Decimal

from . import bank, events, shifts, store

LOG = "dash"
CARD = "card"  # a one-item list, so it shares the store's file handling
PAYMENT = "Card payment"
APPS = ["DoorDash", "Uber Eats"]


def _cents(value) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def _settings() -> dict:
    saved = store.load(CARD)
    return {"name": "", "last4": "", "since": "", "autopay": {}, "minimum_due": 0, "minimum_date": "", "payoff_goal": 0,
            **(saved[0] if saved else {})}


def _day(date: str) -> str:
    return (events._date(date) if date else datetime.date.today()).isoformat()


def _sum(entries: list, key: str) -> float:
    return _cents(sum(e[key] for e in entries))


def _minimum(cfg: dict, entries: list):
    """(paid toward the current minimum, still needed) or None. Counts the month leading up to the due date."""
    if not (cfg["minimum_due"] and cfg["minimum_date"]):
        return None
    due = events._date(cfg["minimum_date"])
    since = (due - datetime.timedelta(days=31)).isoformat()
    paid = _sum([e for e in entries if since < e["date"] <= due.isoformat()], "to_card")
    return paid, _cents(max(0, cfg["minimum_due"] - paid))


def _bank(cfg: dict, entries: list):
    """Real figures for the card when it is linked: what posted, and what was logged but hasn't shown up yet."""
    linked = bank.card(cfg["last4"]) if cfg["last4"] else None
    if not linked:
        return None
    posted = [p for p in linked["payments"] if not p["pending"]]
    unused = list(linked["payments"])
    waiting = []
    for e in entries:
        if not e["to_card"]:
            continue
        match = next((p for p in unused if abs(p["amount"] - e["to_card"]) < 0.005 and
                      abs((events._date(p["date"]) - events._date(e["date"])).days) <= 6), None)
        if match:
            unused.remove(match)
        else:
            waiting.append(e)
    since = cfg["since"]
    out = {"balance": linked["balance"], "as_of": linked["as_of"], "waiting": _sum(waiting, "to_card"),
           "sent": _cents(sum(p["amount"] for p in posted if p["date"] >= since))}
    due, minimum, issued = (linked.get(k) for k in
                            ("next_payment_due_date", "minimum_payment_amount", "last_statement_issue_date"))
    if due and minimum is not None and issued:
        paid = _cents(sum(p["amount"] for p in posted if p["date"] >= issued))
        out.update(minimum_due=minimum, minimum_date=due, minimum_paid=paid, minimum_left=_cents(max(0, minimum - paid)))
    return out


def status() -> dict | None:
    """The card line for the side panel; None until there is something to show."""
    cfg, entries = _settings(), store.load(LOG)
    if not (entries or cfg["payoff_goal"] or cfg["minimum_due"]):
        return None
    real = _bank(cfg, entries)
    if real:
        return {"name": cfg["name"], "linked": True, "to_card": real["sent"], "payoff_goal": cfg["payoff_goal"],
                "balance": real["balance"], "payoff_left": real["balance"], "minimum_due": real.get("minimum_due"),
                "minimum_date": real.get("minimum_date"), "minimum_left": real.get("minimum_left")}
    total = _sum(entries, "to_card")
    hand = bank.manual_account(cfg["last4"])
    out = {"balance": hand["balance"] if hand else None, "name": cfg["name"], "to_card": total, "payoff_goal": cfg["payoff_goal"],
           "payoff_left": _cents(max(0, cfg["payoff_goal"] - total)) if cfg["payoff_goal"] else None}
    minimum = _minimum(cfg, entries)
    if minimum:
        out.update(minimum_due=cfg["minimum_due"], minimum_date=cfg["minimum_date"], minimum_left=minimum[1])
    return out


def _goal_lines(cfg: dict, entries: list) -> list[str]:
    real = _bank(cfg, entries)
    if real:  # the bank's numbers replace what was only logged
        balance = "unknown" if real["balance"] is None else f"${real['balance']:,.2f}"
        lines = [f"From the linked card. {real['as_of']}", f"Card balance now (what is left to pay off): {balance}.",
                 f"Payments posted since tracking began: ${real['sent']:,.2f}."]
        if "minimum_left" in real:
            lines.append(f"Statement minimum ${real['minimum_due']:,.2f} due {real['minimum_date']}: "
                         f"${real['minimum_paid']:,.2f} paid since the statement, ${real['minimum_left']:,.2f} still needed.")
        else:
            lines.append("The bank doesn't report this card's minimum or due date.")
        if real["waiting"]:
            lines.append(f"Logged but not showing at the bank yet (not counted above): ${real['waiting']:,.2f}.")
        return lines
    total = _sum(entries, "to_card")
    lines = [f"Total sent to the card so far: ${total:,.2f}."]
    hand = bank.manual_account(cfg["last4"])
    if hand:
        lines.append(f"Card balance ${hand['balance']:,.2f}: the figure typed in on {hand['updated']} less payments "
                     "logged since. Not live, so interest and new charges are missing.")
    minimum = _minimum(cfg, entries)
    if minimum:
        due = events._date(cfg["minimum_date"])
        when = f"{due:%a %b %d}"
        if due < datetime.date.today():
            lines.append(f"The ${cfg['minimum_due']:,.2f} minimum was due {when} (${minimum[0]:,.2f} logged toward "
                         "it). Ask the user for the next minimum and its date.")
        elif minimum[1]:
            lines.append(f"Minimum ${cfg['minimum_due']:,.2f} due {when}: ${minimum[0]:,.2f} counted, "
                         f"${minimum[1]:,.2f} still needed.")
        else:
            lines.append(f"Minimum ${cfg['minimum_due']:,.2f} due {when}: reached (${minimum[0]:,.2f} counted).")
    if cfg["payoff_goal"]:
        left = _cents(max(0, cfg["payoff_goal"] - total))
        lines.append(f"Payoff goal ${cfg['payoff_goal']:,.2f}: ${left:,.2f} to go.")
    return lines


def _add(app: str, date: str, earned: float, to_card: float) -> str:
    cfg = _settings()
    before = _minimum(cfg, store.load(LOG))
    entry = {"id": uuid.uuid4().hex[:8], "date": _day(date), "app": app, "earned": _cents(earned),
             "to_card": _cents(to_card)}
    if entry["to_card"]:
        off = bank.pay_manual(cfg["last4"], entry["to_card"], entry["date"])
        if off is not None:
            entry["off_balance"] = off
    store.update(LOG, lambda items: items.append(entry))
    entries = store.load(LOG)
    after = _minimum(cfg, entries)
    said = (f"Logged ${entry['to_card']:,.2f} to the card" if app == PAYMENT else
            f"Logged ${entry['earned']:,.2f} from {app}, ${entry['to_card']:,.2f} of it to the card")
    lines = [f"{said}, dated {entry['date']}."]
    if before and after and before[1] and not after[1]:
        lines.append("This payment just reached the minimum: tell the user.")
    return "\n".join(lines + _goal_lines(cfg, entries))


def log_dash(app: str, earned: float, date: str = "", to_card: float = -1) -> str:
    """Record delivery earnings.

    Args:
        app: "DoorDash" or "Uber Eats".
        earned: Dollars earned.
        date: YYYY-MM-DD; empty = today.
        to_card: Dollars of it that went to the card; -1 = that app's auto-pay share (nothing if it has none).
    """
    if app not in APPS or not 0 < earned < 100_000:
        return "Need the app (DoorDash or Uber Eats) and an amount above zero."
    if to_card < 0:
        to_card = _cents(Decimal(str(earned)) * Decimal(str(_settings()["autopay"].get(app, 0))) / 100)
    return _add(app, date, earned, to_card)


def log_card_payment(amount: float, date: str = "") -> str:
    """Record a one-time payment to the card, from any money.

    Args:
        amount: Dollars paid.
        date: YYYY-MM-DD; empty = today.
    """
    if not 0 < amount < 1_000_000:
        return "Need an amount above zero."
    return _add(PAYMENT, date, 0, amount)


def remove_card_entry(amount: float = -1, date: str = "") -> str:
    """Delete a mistaken earning or payment: the latest one matching, else the latest one.

    Args:
        amount: Its earned or paid amount; -1 = any.
        date: YYYY-MM-DD; empty = any.
    """
    wanted = _day(date) if date else ""

    def remove(items):
        for i in range(len(items) - 1, -1, -1):
            e = items[i]
            if (not wanted or e["date"] == wanted) and (amount < 0 or _cents(amount) in (e["earned"], e["to_card"])):
                return items.pop(i)
        return None
    gone = store.update(LOG, remove)
    if not gone:
        return "Nothing logged matches that."
    if "off_balance" in gone:
        bank.unpay_manual(_settings()["last4"], gone["to_card"], gone["off_balance"])
    return "\n".join([f"Removed {gone['app']} on {gone['date']} (earned ${gone['earned']:,.2f}, "
                      f"${gone['to_card']:,.2f} to the card)."] + _goal_lines(_settings(), store.load(LOG)))


def card_summary(period: str = "all", start: str = "", end: str = "") -> str:
    """Earnings and card payments, and how far each goal has to go.

    Args:
        period: "all", "week" (Sunday to Saturday, this week) or "pay_period" (the current one).
        start: YYYY-MM-DD, for any other range.
        end: YYYY-MM-DD.
    """
    entries, today = store.load(LOG), datetime.date.today()
    first, last, label = "", "9999-12-31", "since tracking began"
    if start or end:
        first, last = _day(start) if start else "", _day(end) if end else last
        label = f"from {first or 'the start'} to {end or 'now'}"
    elif period == "week":
        sunday = today - datetime.timedelta(days=(today.weekday() + 1) % 7)
        first, last, label = sunday.isoformat(), (sunday + datetime.timedelta(days=6)).isoformat(), "this week"
    elif period == "pay_period":
        cfg = shifts._settings()
        if not cfg["period_start"]:
            return "No pay period is set up; ask for dates instead."
        a, b = shifts._period(today, cfg)
        first, last, label = a.isoformat(), b.isoformat(), f"this pay period ({a:%b %d} to {b:%b %d})"
    chosen = [e for e in entries if first <= e["date"] <= last]
    by_app = {app: [e for e in chosen if e["app"] == app] for app in APPS}
    one_time = [e for e in chosen if e["app"] == PAYMENT]
    earned = ", ".join(f"{app} ${_sum(es, 'earned'):,.2f}" for app, es in by_app.items())
    paid = ", ".join(f"from {app} ${_sum(es, 'to_card'):,.2f}" for app, es in by_app.items())
    lines = [f"Delivery earnings {label}: ${_sum(chosen, 'earned'):,.2f} ({earned}).",
             f"To the card {label}: ${_sum(chosen, 'to_card'):,.2f} "
             f"({paid}, one-time payments ${_sum(one_time, 'to_card'):,.2f})."]
    return "\n".join(lines + _goal_lines(_settings(), entries))


def set_card_goals(name: str = "", minimum_due: float = -1, minimum_date: str = "", payoff_goal: float = -1,
                   autopay_app: str = "", autopay_percent: float = -1, card_last4: str = "") -> str:
    """Save or change the card's goals. Only the values given are changed.

    Args:
        name: What to call the card.
        minimum_due: Current minimum payment.
        minimum_date: When it is due, YYYY-MM-DD.
        payoff_goal: Total to pay off.
        autopay_app: "DoorDash" or "Uber Eats", with autopay_percent.
        autopay_percent: Share of that app's earnings sent to the card automatically.
        card_last4: Last four digits, to match the linked card.
    """
    changes = {k: v for k, v in (("minimum_due", minimum_due), ("payoff_goal", payoff_goal)) if v >= 0}
    if name:
        changes["name"] = name
    if minimum_date:
        changes["minimum_date"] = _day(minimum_date)

    if card_last4:
        changes["last4"] = card_last4[-4:]

    def save(items):
        cfg = {"since": datetime.date.today().isoformat(), **(items[0] if items else {}), **changes}
        if autopay_app in APPS and 0 <= autopay_percent <= 100:
            cfg["autopay"] = {**cfg.get("autopay", {}), autopay_app: autopay_percent}
        items[:] = [cfg]
    store.update(CARD, save)
    return "\n".join(["Card settings saved."] + _goal_lines(_settings(), store.load(LOG)))
