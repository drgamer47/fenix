"""A 4-digit PIN in front of the car's controls (start, lock, unlock, horn...). Reading the car's diagnostics stays free.

The PIN is typed only into a box in the Fenix window. It never goes through the chat, so Claude never sees it, and
only a salted hash is kept on this PC. Wrong guesses lock the controls for a while. With no PIN set, the controls
stay locked.
"""
import hashlib
import hmac
import json
import os
import re
import time

from . import config, homeassistant

FILE = config.DATA_DIR / "carpin.json"
TRIES = 3  # wrong PINs in a row before the lock
LOCK_SECONDS = 600
ITERATIONS = 200_000
# Words that mark a Home Assistant device as a car: general ones and the common makes. More can go in config "car_words".
WORDS = ("car", "vehicle", "truck", "suv", "onstar", "chevrolet", "chevy", "gmc", "buick", "cadillac", "ford", "toyota",
         "lexus", "honda", "acura", "nissan", "infiniti", "hyundai", "kia", "genesis", "mazda", "subaru", "volkswagen",
         "audi", "bmw", "mercedes", "tesla", "jeep", "dodge", "chrysler", "volvo")
ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")

show = None  # (has_pin) -> None, plugged in by app.py: opens the PIN box in the chat window


def _read() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(d: dict) -> None:
    FILE.write_text(json.dumps(d), encoding="utf-8")
    try:
        os.chmod(FILE, 0o600)
    except OSError:
        pass


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, ITERATIONS).hex()


def has_pin() -> bool:
    return bool(_read().get("hash"))


def locked_for() -> int:
    """Seconds left on the lock, or 0."""
    return max(0, int(_read().get("locked_until", 0) - time.time()))


def check(pin: str) -> dict:
    """Try a PIN. {"ok": True}, or {"ok": False, "left": tries left} or {"ok": False, "locked": seconds}."""
    d = _read()
    if not d.get("hash"):
        return {"ok": False, "error": "No car PIN is set yet."}
    if locked_for():
        return {"ok": False, "locked": locked_for()}
    if re.fullmatch(r"\d{4}", pin or "") and hmac.compare_digest(_hash(pin, bytes.fromhex(d["salt"])), d["hash"]):
        d["fails"] = 0
        _write(d)
        return {"ok": True}
    d["fails"] = d.get("fails", 0) + 1
    if d["fails"] >= TRIES:
        d.update(fails=0, locked_until=time.time() + LOCK_SECONDS)
        _write(d)
        return {"ok": False, "locked": LOCK_SECONDS}
    _write(d)
    return {"ok": False, "left": TRIES - d["fails"]}


def set_pin(new: str, again: str, old: str = "") -> dict:
    if has_pin():
        result = check(old)
        if not result["ok"]:
            return {"ok": False, "error": "The current PIN is wrong." if "left" in result else "Locked for now. Try later.",
                    **{k: v for k, v in result.items() if k in ("left", "locked")}}
    if not re.fullmatch(r"\d{4}", new or ""):
        return {"ok": False, "error": "The PIN must be exactly 4 digits."}
    if new != again:
        return {"ok": False, "error": "The two PINs don't match."}
    if len(set(new)) == 1 or new in ("1234", "4321", "0123", "2580"):
        return {"ok": False, "error": "That one is too easy to guess. Pick another."}
    salt = os.urandom(16)
    _write({"salt": salt.hex(), "hash": _hash(new, salt), "fails": 0, "locked_until": 0})
    return {"ok": True, "guarded": guarded_names()}


def _words() -> re.Pattern:
    extra = [str(w).strip().lower() for w in config.load().get("car_words", []) if str(w).strip()]
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in (*WORDS, *extra)) + r")\b")


def _controls(only: str = "") -> dict:
    """entity_id -> friendly name and device details, for the controllable entities (just one if `only`)."""
    domains = json.dumps(list(homeassistant.CONTROLLABLE))
    pick = "s.entity_id == '" + only + "'" if only else "true"
    template = (
        "{% set ns = namespace(r={}) %}{% for s in states if s.domain in " + domains + " and " + pick + " %}"
        "{% set t = [s.name, device_attr(s.entity_id, 'name'), device_attr(s.entity_id, 'manufacturer'), "
        "device_attr(s.entity_id, 'model')] | select | join(' ') %}"
        "{% set ns.r = dict(ns.r, **{s.entity_id: t}) %}{% endfor %}{{ ns.r | tojson }}")
    result = homeassistant._api("POST", "template", {"template": template})
    return result if isinstance(result, dict) else json.loads(result)


def _is_car(entity_id: str, details: str) -> bool:
    return _words().search(re.sub(r"[_.\-]+", " ", f"{entity_id} {details}").lower()) is not None


def is_car_control(entity_id: str) -> bool:
    """True if this device is one of the car's. If Home Assistant can't be asked, assume yes."""
    entity_id = entity_id.strip().lower()
    if not ENTITY.match(entity_id):
        return True
    try:
        return _is_car(entity_id, _controls(entity_id).get(entity_id, ""))
    except Exception:
        return True


def guarded_names() -> list:
    try:
        return sorted(n for e, n in ((e, d or e) for e, d in _controls().items() if _is_car(e, d)))
    except Exception:
        return []


def controls() -> str:
    """The car's control buttons (start, lock, unlock...) with their entity ids. Using one needs the car PIN."""
    found = sorted((e, d or e) for e, d in _controls().items() if _is_car(e, d))
    if not found:
        return "No car controls found in Home Assistant."
    lines = [f"{e}: {d}" for e, d in found]
    lines.append("Press a button with home_control (service press). The user is asked for the PIN.")
    return "\n".join(lines)


def setup() -> str:
    """Open the box where the user sets or changes the car PIN. (Fenix never sees the PIN.)"""
    if show is None:
        return "That only works in the Fenix app."
    show(has_pin())
    return ("The car PIN box is open in the chat window. The user types the PIN there; it never comes to you. "
            "Never ask for it, and never use one typed into the chat.")
