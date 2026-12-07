"""Read-only bank and card data through Plaid, with the user's own Plaid keys.

Only the endpoints in ENDPOINTS are ever called, and none of them can move money. Access tokens, balances and
transactions are kept in bank.dat, encrypted with the user's Windows account (DPAPI), and are never logged.
"""
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

ENDPOINTS = {"/link/token/create", "/link/token/get", "/item/public_token/exchange", "/item/remove",
             "/accounts/get", "/transactions/sync", "/liabilities/get"}
HOSTS = {"production": "https://production.plaid.com", "sandbox": "https://sandbox.plaid.com"}
KEEP_DAYS = 120
SYNC_EVERY = 30 * 60

_lock = threading.RLock()  # guards bank.dat
_sync_lock = threading.Lock()  # one sync at a time
connecting = {"state": "", "message": ""}  # what the window shows while a bank is being linked


class BankError(Exception):
    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


# ---------- encrypted storage ----------
class _Blob(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    buffer = ctypes.create_string_buffer(data, len(data))
    source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    call = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):  # 1 = never show a prompt
        raise BankError("Windows couldn't encrypt or decrypt the bank data.")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


def _file():
    return config.DATA_DIR / "bank.dat"


def _load() -> dict:
    with _lock:
        if not _file().exists():
            return {"items": [], "low_balance": 100.0, "synced": 0}
        return json.loads(_dpapi(_file().read_bytes(), False))


def _save(data: dict) -> None:
    with _lock:
        temp = _file().with_suffix(".tmp")
        temp.write_bytes(_dpapi(json.dumps(data).encode(), True))
        os.replace(temp, _file())


def _change(fn):
    with _lock:
        data = _load()
        result = fn(data)
        _save(data)
        return result


# ---------- Plaid ----------
def configured() -> bool:
    return bool(os.environ.get("PLAID_CLIENT_ID") and os.environ.get("PLAID_SECRET"))


def _post(path: str, body: dict) -> dict:
    if path not in ENDPOINTS:
        raise BankError(f"{path} is not something Fenix is allowed to call.")
    if not configured():
        raise BankError("Plaid keys aren't set up (tray icon → Setup & keys).")
    host = HOSTS.get(os.environ.get("PLAID_ENV", ""), HOSTS["production"])
    payload = {"client_id": os.environ["PLAID_CLIENT_ID"], "secret": os.environ["PLAID_SECRET"], **body}
    request = urllib.request.Request(host + path, json.dumps(payload).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "fenix-assistant/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read())
        except ValueError:
            detail = {}
        raise BankError(detail.get("display_message") or detail.get("error_message") or f"Plaid error {e.code}",
                        detail.get("error_code", ""))
    except OSError:
        raise BankError("Can't reach Plaid. Check your internet connection.")


# ---------- connecting ----------
def start_connect(open_url, reconnect: str = "") -> None:
    """Open Plaid's own sign-in page in the browser and wait (in the background) for it to finish."""
    body = {"client_name": "Fenix", "user": {"client_user_id": "fenix-owner"}, "country_codes": ["US"],
            "language": "en", "hosted_link": {}}
    if reconnect:  # signing in again reuses the same connection (new ones count against Plaid's limit)
        item = next((i for i in _load()["items"] if i["id"] == reconnect), None)
        if not item:
            raise BankError("That bank isn't connected.")
        body["access_token"] = item["token"]
        body["update"] = {"account_selection_enabled": True}  # lets the user add or remove accounts too
    else:
        body.update(products=["transactions"], optional_products=["liabilities"],
                    transactions={"days_requested": 90})
    made = _post("/link/token/create", body)
    url = made.get("hosted_link_url", "")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".plaid.com"):
        raise BankError("Plaid didn't return a sign-in page.")
    connecting.update(state="waiting", message="Finish signing in on the Plaid page in your browser.")
    open_url(url)
    threading.Thread(target=_wait_for_link, args=(made["link_token"], reconnect), daemon=True).start()


def _link_result(info: dict):
    """(public_token, bank name) once the sign-in page reports success; (None, None) before that."""
    for session in info.get("link_sessions") or []:
        for result in (session.get("results") or {}).get("item_add_results") or []:
            return result.get("public_token"), (result.get("institution") or {}).get("name")
        success = session.get("on_success")
        if success:
            return success.get("public_token"), ((success.get("metadata") or {}).get("institution") or {}).get("name")
    return None, None


def _wait_for_link(link_token: str, reconnect: str, tries: int = 450, pause: float = 4) -> None:
    for _ in range(tries):
        time.sleep(pause)
        try:
            info = _post("/link/token/get", {"link_token": link_token})
            public_token, name = _link_result(info)
            if reconnect:
                if any(s.get("finished_at") for s in info.get("link_sessions") or []):
                    _change(lambda d: [i.update(error="") for i in d["items"] if i["id"] == reconnect])
                    break
                continue
            if not public_token:
                continue
            made = _post("/item/public_token/exchange", {"public_token": public_token})
            item = {"id": made["item_id"], "token": made["access_token"], "bank": name or "Bank", "cursor": "",
                    "primed": False, "accounts": [], "transactions": {}, "cards": {}, "error": ""}
            _change(lambda d: d["items"].append(item))
            break
        except BankError as e:
            connecting.update(state="error", message=str(e))
            return
    else:
        connecting.update(state="error", message="The bank sign-in wasn't finished. Try again.")
        return
    connecting.update(state="", message="")
    sync(force=True)


def disconnect(item_id: str) -> bool:
    item = next((i for i in _load()["items"] if i["id"] == item_id), None)
    if not item:
        return False
    try:
        _post("/item/remove", {"access_token": item["token"]})
    except BankError as e:  # forget it here regardless
        logging.warning("Plaid item removal failed: %s", e.code or "no code")
    _change(lambda d: d.update(items=[i for i in d["items"] if i["id"] != item_id]))
    return True


# ---------- syncing ----------
def _card_payment(t: dict) -> bool:
    words = f"{t.get('name', '')} {t.get('merchant', '')}".lower()
    return t["amount"] < 0 and (t["category"] == "LOAN_PAYMENTS" or bool(re.search(r"payment|pymt|autopay|paydown", words)))


def _from_doordash(t: dict) -> bool:
    return t["amount"] < 0 and bool(re.search(r"doordash|dasher", f"{t['name']} {t['merchant']}", re.I))


def _transaction(raw: dict) -> dict:
    return {"id": raw["transaction_id"], "account": raw["account_id"], "date": raw.get("date", ""),
            "name": (raw.get("name") or "")[:80], "merchant": (raw.get("merchant_name") or "")[:60],
            "amount": raw.get("amount", 0), "pending": bool(raw.get("pending")),
            "category": (raw.get("personal_finance_category") or {}).get("primary", "")}


def _sync_item(item: dict) -> list:
    """Update one bank in place; returns the transactions that are new."""
    token = {"access_token": item["token"]}
    accounts = _post("/accounts/get", token)["accounts"]
    item["accounts"] = [{"id": a["account_id"], "name": a.get("name", ""), "mask": a.get("mask") or "",
                         "type": a.get("type", ""), "subtype": a.get("subtype", ""),
                         "current": a["balances"].get("current"), "available": a["balances"].get("available"),
                         "low": next((o.get("low", False) for o in item["accounts"] if o["id"] == a["account_id"]), False)}
                        for a in accounts]
    cursor, changed, removed, status = item["cursor"], [], [], ""
    while True:
        page = _post("/transactions/sync", {**token, "count": 500, **({"cursor": cursor} if cursor else {})})
        changed += page.get("added", []) + page.get("modified", [])
        removed += [r["transaction_id"] for r in page.get("removed", [])]
        cursor, status = page.get("next_cursor", ""), page.get("transactions_update_status", "")
        if not page.get("has_more"):
            break
    new = []
    for raw in changed:
        t = _transaction(raw)
        before = item["transactions"].get(t["id"])
        item["transactions"][t["id"]] = t
        if not before and not t["pending"]:
            new.append(t)
    for gone in removed:
        item["transactions"].pop(gone, None)
    oldest = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    item["transactions"] = {k: v for k, v in item["transactions"].items() if v["date"] >= oldest}
    item["cursor"] = cursor
    if any(a["type"] == "credit" for a in item["accounts"]):
        try:
            for card in _post("/liabilities/get", token)["liabilities"].get("credit") or []:
                item["cards"][card["account_id"]] = {k: card.get(k) for k in (
                    "minimum_payment_amount", "next_payment_due_date", "last_payment_amount", "last_payment_date",
                    "last_statement_balance", "last_statement_issue_date")}
        except BankError as e:  # not every card reports these
            logging.info("card details unavailable: %s", e.code)
    ready = status in ("HISTORICAL_UPDATE_COMPLETE", "") and bool(cursor)
    item["error"] = ""
    item["was_primed"], item["primed"] = item["primed"], item["primed"] or ready
    return new


def _alerts(item: dict, new: list, threshold: float) -> list[str]:
    said, kinds = [], {a["id"]: a for a in item["accounts"]}
    recent = (datetime.date.today() - datetime.timedelta(days=5)).isoformat()
    for t in new if item.get("was_primed") else []:  # never announce the history loaded when first connected
        account = kinds.get(t["account"], {})
        if t["date"] < recent:
            continue
        if account.get("type") == "credit" and _card_payment(t):
            said.append(f"Your {item['bank']} card payment posted.")
        elif account.get("type") == "depository" and _from_doordash(t):
            said.append("A DoorDash deposit landed.")
    for a in item["accounts"]:
        if a["type"] != "depository" or a["subtype"] != "checking":
            continue
        balance = a["available"] if a["available"] is not None else a["current"]
        low = balance is not None and balance < threshold
        if low and not a["low"]:
            said.append(f"Your {item['bank']} checking dropped below ${threshold:,.0f}.")
        a["low"] = low
    return list(dict.fromkeys(said))


def sync(force: bool = False) -> list[str]:
    """Refresh every connected bank when due. Returns announcements."""
    if not configured() or not _file().exists():
        return []
    with _sync_lock:
        data = _load()
        wait = SYNC_EVERY if all(i["primed"] for i in data["items"]) else 60
        if not data["items"] or (not force and time.time() - data["synced"] < wait):
            return []
        said, updated = [], {}
        for item in data["items"]:
            try:
                new = _sync_item(item)
                said += _alerts(item, new, data["low_balance"])
            except BankError as e:
                item["error"] = "Sign in again" if e.code == "ITEM_LOGIN_REQUIRED" else str(e)[:120]
            updated[item["id"]] = item

        def apply(d):  # banks connected or removed while syncing are left as they are
            d["items"] = [updated.get(i["id"], i) for i in d["items"]]
            d["synced"] = time.time()
        _change(apply)
        return said


# ---------- accounts entered by hand (ones the bank won't share) ----------
def _manual() -> list:
    return _load().get("manual", []) if _file().exists() else []


def manual_account(last4: str) -> dict | None:
    return next((m for m in _manual() if m["mask"] == last4), None)


def pay_manual(last4: str, amount: float, date: str) -> str | None:
    """Take a logged payment off a hand-kept card balance. Returns which hand entry it came off, or None.

    A payment dated before the balance was typed in is already part of it.
    """
    if not manual_account(last4):
        return None

    def apply(d):
        m = next((m for m in d.get("manual", []) if m["mask"] == last4 and m["owed"]), None)
        if not m or date < m["updated"]:
            return None
        m["balance"] = round(m["balance"] - amount, 2)
        return m.get("set", "")
    return _change(apply)


def unpay_manual(last4: str, amount: float, entry: str) -> None:
    """Put a removed payment back, unless the balance has been typed in again since."""
    if not manual_account(last4):
        return

    def apply(d):
        for m in d.get("manual", []):
            if m["mask"] == last4 and m.get("set", "") == entry:
                m["balance"] = round(m["balance"] + amount, 2)
    _change(apply)


def set_manual_account(last4: str, balance: float, bank_name: str = "", name: str = "", owed: bool = True) -> str:
    """Add or update an account the user keeps by hand.

    Args:
        last4: Last four digits.
        balance: Balance now, in dollars.
        bank_name: Bank, e.g. "Ally" (needed when adding).
        name: Account name, e.g. "Platinum".
        owed: True for a credit card or loan (money owed).
    """
    last4 = re.sub(r"\D", "", last4)[-4:]
    if len(last4) != 4:
        return "Need the last four digits."
    if any(a["mask"] == last4 for i in _items() for a in i["accounts"]):
        return "That account is linked to the bank, so its balance updates by itself."

    def apply(d):
        accounts = d.setdefault("manual", [])
        old = next((m for m in accounts if m["mask"] == last4), None)
        if not old and not bank_name:
            return "Which bank is it?"
        new = {**(old or {"mask": last4, "bank": bank_name, "name": name or "Account", "owed": owed}),
               "balance": round(float(balance), 2), "updated": datetime.date.today().isoformat(),
               "set": os.urandom(4).hex()}  # which hand entry this is, for undoing payments
        if bank_name:
            new["bank"] = bank_name
        if name:
            new["name"] = name
        d["manual"] = [m for m in accounts if m["mask"] != last4] + [new]
        return f"Saved {new['bank']} {new['name']} ending {last4}: ${new['balance']:,.2f}{' owed' if new['owed'] else ''}."
    return _change(apply)


def remove_manual_account(last4: str) -> str:
    """Delete a hand-entered account.

    Args:
        last4: Last four digits.
    """
    def apply(d):
        before = d.get("manual", [])
        d["manual"] = [m for m in before if m["mask"] != last4]
        return "Removed." if len(d["manual"]) < len(before) else "No hand-entered account ends in that."
    return _change(apply)


# ---------- what the rest of Fenix reads ----------
def _items() -> list:
    return _load()["items"] if _file().exists() else []


def _money(value) -> str:
    return "unknown" if value is None else f"${value:,.2f}"


def _age() -> str:
    synced = _load()["synced"]
    if not synced:
        return "Not synced yet."
    return f"As of {datetime.datetime.fromtimestamp(synced):%a %I:%M %p}; banks can take a day to report new activity."


def panel() -> dict | None:
    if not configured() and not _file().exists():
        return None
    banks = [
        {"id": i["id"], "bank": i["bank"], "error": i["error"], "accounts": [
            {"name": a["name"], "mask": a["mask"], "owed": a["type"] == "credit",
             "amount": a["current"] if a["type"] == "credit" or a["available"] is None else a["available"]}
            for a in i["accounts"]]} for i in _items()]
    for m in _manual():  # shown under the same bank as its linked accounts, if there is one
        group = next((g for g in banks if g["bank"].lower() == m["bank"].lower()), None)
        if not group:
            group = {"id": "", "bank": m["bank"], "error": "", "accounts": []}
            banks.append(group)
        group["accounts"].append({"name": m["name"], "mask": m["mask"], "owed": m["owed"], "amount": m["balance"],
                                  "manual": m["updated"]})
    return {"connecting": dict(connecting), "banks": banks}


def card(mask: str) -> dict | None:
    """The linked credit card ending in `mask`: balance, statement details and its payments."""
    for item in _items():
        for a in item["accounts"]:
            if a["type"] == "credit" and mask and a["mask"] == mask:
                payments = sorted((t for t in item["transactions"].values()
                                   if t["account"] == a["id"] and _card_payment(t)), key=lambda t: t["date"])
                return {"balance": a["current"], **item["cards"].get(a["id"], {}), "as_of": _age(),
                        "payments": [{"date": t["date"], "amount": round(-t["amount"], 2), "pending": t["pending"]}
                                     for t in payments]}
    return None


def bank_balances() -> str:
    """Balances of every connected account, with card minimums and due dates."""
    sync()
    items = _items()
    if not items and not _manual():
        return "No bank is connected. The user can connect one under Money in the side panel."
    lines = [_age()]
    for item in items:
        if item["error"]:
            lines.append(f"{item['bank']}: problem ({item['error']}); numbers may be old.")
        for a in item["accounts"]:
            label = f"{item['bank']} {a['name']} (ending {a['mask']})"
            if a["type"] == "credit":
                d = item["cards"].get(a["id"], {})
                extra = "".join([
                    f", minimum {_money(d['minimum_payment_amount'])}" if d.get("minimum_payment_amount") is not None else "",
                    f" due {d['next_payment_due_date']}" if d.get("next_payment_due_date") else "",
                    f", last payment {_money(d['last_payment_amount'])} on {d['last_payment_date']}" if d.get("last_payment_date") else ""])
                lines.append(f"{label}: owes {_money(a['current'])}{extra}.")
            else:
                lines.append(f"{label}: available {_money(a['available'])}, current {_money(a['current'])}.")
    for m in _manual():
        lines.append(f"{m['bank']} {m['name']} (ending {m['mask']}): {'owes ' if m['owed'] else ''}{_money(m['balance'])}, "
                     f"entered by hand on {m['updated']}; it does not update by itself.")
    return "\n".join(lines)


def bank_transactions(search: str = "", days: int = 14, category: str = "", account: str = "") -> str:
    """Recent transactions, with totals.

    Args:
        search: Words in the merchant or description, or an amount such as "58".
        days: How far back (1-120).
        category: Plaid category such as FOOD_AND_DRINK or TRANSPORTATION.
        account: Bank name or last four digits.
    """
    sync()
    since = (datetime.date.today() - datetime.timedelta(days=max(1, min(days, KEEP_DAYS)) - 1)).isoformat()
    wanted = search.strip().lstrip("$").lower()
    amount = float(wanted.replace(",", "")) if re.fullmatch(r"[\d,]+(\.\d+)?", wanted) else None
    found = []
    for item in _items():
        names = {a["id"]: f"{item['bank']} {a['mask']}" for a in item["accounts"]}
        for t in item["transactions"].values():
            label = names.get(t["account"], item["bank"])
            if t["date"] < since or (account and account.lower() not in label.lower()):
                continue
            if category and t["category"] != category.upper():
                continue
            if amount is not None:
                if not (abs(abs(t["amount"]) - amount) < 0.005 or (wanted.isdigit() and int(abs(t["amount"])) == int(amount))):
                    continue
            elif wanted and wanted not in f"{t['name']} {t['merchant']}".lower():
                continue
            found.append((t, label))
    if not found:
        return f"No matching transactions since {since}. {_age()}" if _items() else "No bank is connected."
    found.sort(key=lambda x: x[0]["date"], reverse=True)
    spent = sum(t["amount"] for t, _ in found if t["amount"] > 0 and t["category"] not in ("TRANSFER_OUT", "LOAN_PAYMENTS"))
    received = -sum(t["amount"] for t, _ in found if t["amount"] < 0)
    lines = [f"{len(found)} transactions since {since}. Spent ${spent:,.2f} (not counting transfers and loan payments); "
             f"money in ${received:,.2f}. {_age()}"]
    for t, label in found[:40]:
        way = "out" if t["amount"] > 0 else "in"
        lines.append(f"{t['date']} {label}: ${abs(t['amount']):,.2f} {way}, {t['merchant'] or t['name']}"
                     f"{' (pending)' if t['pending'] else ''} [{t['category'] or 'uncategorized'}]")
    if len(found) > 40:
        lines.append(f"...and {len(found) - 40} older ones.")
    return "\n".join(lines)


def set_low_balance_alert(amount: float) -> str:
    """Change the checking balance below which Fenix speaks up.

    Args:
        amount: Dollars.
    """
    _change(lambda d: d.update(low_balance=max(0.0, float(amount))))
    return f"Low-balance alert set to ${max(0.0, float(amount)):,.2f}."
