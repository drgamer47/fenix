"""Watching and recognizing: is it the user in front of the camera, someone else, or nobody?

Everything is off until the user switches it on in the camera panel, and only that panel can change the settings
(Claude has no tool for it). It runs on this PC. The user's face is stored as numbers, encrypted with their Windows
account; other faces are compared and thrown away, and no picture is kept. A photo can fool a webcam, so a match
never unlocks or reveals anything: it only greets, and its absence only hides and locks.
"""
import base64
import datetime
import json
import logging
import threading
import time
from pathlib import Path

from . import config, homeassistant, library
from .bank import _dpapi

log = logging.getLogger("fenix")
MODELS = Path(__file__).resolve().parent.parent / "models"
SAME = 0.363  # cosine similarity the model's authors give for "same person"
DIFFERENT = 0.30  # below this it is clearly someone else; between the two is "not sure"
COOLDOWN = 600  # seconds between greetings, and between phone alerts
DEFAULTS = {"on": False, "greet": False, "alert": False, "hide": False, "away": 60}

# Tools that must not answer while the screen is hidden.
GUARDED = {"bank_balances", "bank_transactions", "card_summary", "log_card_payment", "remove_card_entry",
           "set_card_goals", "set_manual_account", "remove_manual_account", "log_dash", "pay_summary", "set_pay",
           "export_pay", "library_list", "library_open"}

_lock = threading.RLock()
_engine = None
hidden = False  # the privacy cover is up; only the user's Show button clears it
announce = None  # (text, kind) -> None, plugged in by app.py
cover = None  # () -> None, puts the cover up


# ---------- settings and the saved face ----------
def _settings_file():
    return config.DATA_DIR / "presence.json"


def _face_file():
    return config.DATA_DIR / "face.dat"


def settings() -> dict:
    try:
        saved = json.loads(_settings_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def change(wanted: dict) -> dict:
    current = settings()
    for key in ("on", "greet", "alert", "hide"):
        if key in wanted:
            current[key] = wanted[key] is True
    if wanted.get("away") in (30, 60, 120, 300):
        current["away"] = wanted["away"]
    if current["on"] and not _face_file().exists():
        current["on"] = False
    _settings_file().write_text(json.dumps(current), encoding="utf-8")
    if "on" in wanted:
        _reset()
    return state()


def state() -> dict:
    return {**settings(), "learned": _face_file().exists(), "phone": homeassistant.configured(), "hidden": hidden}


def forget() -> dict:
    _face_file().unlink(missing_ok=True)
    _settings_file().unlink(missing_ok=True)
    _reset()
    return state()


# ---------- seeing ----------
def _models():
    global _engine
    if _engine is None:
        import cv2
        _engine = (cv2.FaceDetectorYN.create(str(MODELS / "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.8),
                   cv2.FaceRecognizerSF.create(str(MODELS / "face_recognition_sface_2021dec_int8.onnx"), ""))
    return _engine


def _faces(picture: str) -> list:
    """The faces in a base64 JPEG, each as a unit-length list of numbers describing it."""
    import cv2
    import numpy as np
    image = cv2.imdecode(np.frombuffer(base64.b64decode(picture), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return []
    with _lock:
        detector, recognizer = _models()
        detector.setInputSize((image.shape[1], image.shape[0]))
        _, found = detector.detect(image)
        out = []
        for face in found if found is not None else []:
            if face[2] < image.shape[1] * 0.07:  # too small or far to judge
                continue
            numbers = recognizer.feature(recognizer.alignCrop(image, face))[0]
            out.append(numbers / (np.linalg.norm(numbers) or 1))
    return out


def learn(pictures: list) -> dict:
    """Save the user's face from several stills, each showing only them."""
    import numpy as np
    kept = []
    for picture in pictures[:12]:
        found = _faces(str(picture))
        if len(found) > 1:
            raise ValueError("I saw more than one face. Make sure it's only you, then try again.")
        kept += found
    if len(kept) < 5:
        raise ValueError("I couldn't see your face well enough. Face the camera in decent light and try again.")
    if min(float(np.dot(kept[0], other)) for other in kept) < DIFFERENT:
        raise ValueError("The pictures didn't match each other. Stay in view and try again.")
    data = json.dumps([[float(x) for x in f] for f in kept]).encode()
    _face_file().write_bytes(_dpapi(data, True))
    _reset()
    return state()


def _mine():
    import numpy as np
    return np.array(json.loads(_dpapi(_face_file().read_bytes(), False)), dtype="float32")


# ---------- deciding ----------
_seen = {}


def _reset() -> None:
    _seen.clear()


def decide(me: bool, stranger: bool, now: float) -> list:
    """What to do given who is in this frame. Returns any of "greet", "hide", "alert"."""
    want = settings()
    if not _seen or now - _seen["frame"] > 15:  # just started, or the camera was off
        _seen.update(me=now, frame=now, strangers=0, greeted=_seen.get("greeted", 0), alerted=_seen.get("alerted", 0),
                     fresh=True)
    _seen["frame"] = now
    actions = []
    gone = now - _seen["me"]
    _seen["strangers"] = _seen["strangers"] + 1 if stranger else 0
    if me:
        returned = _seen["fresh"] or gone > max(want["away"], 300)
        if want["greet"] and returned and not stranger and now - _seen["greeted"] > COOLDOWN:
            actions.append("greet")
            _seen["greeted"] = now
        _seen.update(me=now, fresh=False, saw_me=now)
        return actions
    if want["hide"] and gone >= want["away"] and not hidden:
        actions.append("hide")
    # several frames in a row, and you not seen for a while: a visitor beside you is not an alarm
    if want["alert"] and _seen["strangers"] >= 3 and gone >= 20 and now - _seen["alerted"] > COOLDOWN:
        actions.append("alert")
        _seen["alerted"] = now
    return actions


def _greeting() -> str:
    from . import events, reminders
    today = datetime.date.today()
    lines = ["Welcome back, Captain."]
    on_today = [o["title"] + (f" at {events._clock(o['time'])}" if o["time"] else "")
                for o in events.between(today, today)]
    if on_today:
        lines.append("Today: " + ", ".join(on_today) + ".")
    due = [r["message"] for r in reminders.upcoming() if r.get("due", "").startswith(today.isoformat())]
    if due:
        lines.append("Reminders: " + ", ".join(due[:3]) + ".")
    return " ".join(lines)


def alert_phone(message: str = "") -> str:
    """Send a notification to the Home Assistant app on the user's phone."""
    services = homeassistant._api("GET", "services")
    phones = [name for s in services if s.get("domain") == "notify" for name in s.get("services", {})
              if name.startswith("mobile_app_")]
    if not phones:
        raise RuntimeError("Home Assistant has no phone yet. Install the Home Assistant app on it and sign in.")
    message = message or f"Someone who isn't you is at your computer ({time.strftime('%I:%M %p').lstrip('0')})."
    for phone in phones:
        homeassistant._api("POST", f"services/notify/{phone}", {"title": "Fenix", "message": message})
    return "Sent to your phone."


def _send_alert() -> None:
    try:
        alert_phone()
    except Exception as e:
        log.info("phone alert failed: %s", e)
        if announce:
            announce("I couldn't send the alert to your phone.", "presence")


def look(picture: str) -> dict:
    """One frame while watching. Returns who is there and whether to cover the screen."""
    global hidden
    if not settings()["on"] or not _face_file().exists():
        return {"watching": False}
    import numpy as np
    mine = _mine()
    scores = [float(np.max(mine @ face)) for face in _faces(picture)]
    me = any(s >= SAME for s in scores)
    stranger = any(s < DIFFERENT for s in scores)
    with _lock:
        actions = decide(me, stranger, time.time())
    if "hide" in actions:
        hidden = True
        library.lock()
        if cover:
            cover()
    if "greet" in actions and announce and not hidden:
        announce(_greeting(), "presence")
    if "alert" in actions:
        threading.Thread(target=_send_alert, daemon=True).start()
    who = "you" if me else "someone else" if stranger else "not sure who" if scores else "nobody"
    return {"watching": True, "who": who, "hide": "hide" in actions}


SIGNS = {"Thumb_Up": "thumbs up", "Thumb_Down": "thumbs down", "Open_Palm": "open palm", "Closed_Fist": "fist",
         "Victory": "peace sign", "Pointing_Up": "pointing finger", "ILoveYou": "love-you sign"}


def hand_sign(sign: str) -> dict:
    """A hand sign was seen. It counts only if watching saw the user themself moments ago."""
    name = SIGNS.get(sign)
    if not name:
        return {"counted": False}
    now = time.time()
    with _lock:
        if not settings()["on"] or hidden or now - _seen.get("saw_me", 0) > 5:
            return {"counted": False, "note": f"I see a {name}, but not that it's you."}
        answered = _seen.setdefault("signs", {})
        if now - answered.get(sign, 0) < 8:
            return {"counted": False}
        answered[sign] = now
    if announce:
        announce(f"I see your {name}, Captain.", "sign")
    return {"counted": True, "note": f"{name.capitalize()} from you."}


def show() -> None:
    global hidden
    hidden = False
    _reset()
