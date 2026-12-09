"""Home Assistant: list devices, read their state, and control them through HA's REST API.

Needs the Home Assistant address and a long-lived access token (HA: your profile -> Security -> Long-lived access
tokens). The desktop app's setup screen stores both encrypted and passes them in HA_URL and HA_TOKEN.
"""
import json
import os
import time
import urllib.error
import urllib.request

from . import config

# Entity types worth showing to Fenix (skips internal helpers like updates, zones, device trackers by default).
USEFUL = ("light", "switch", "fan", "climate", "cover", "lock", "media_player", "scene", "script", "vacuum",
          "alarm_control_panel", "humidifier", "input_boolean", "button", "sensor", "binary_sensor", "water_heater",
          "valve", "siren", "remote", "number", "select", "camera", "weather", "person")
CONTROLLABLE = ("light", "switch", "fan", "climate", "cover", "lock", "media_player", "scene", "script", "vacuum",
                "alarm_control_panel", "humidifier", "input_boolean", "button", "water_heater", "valve", "siren", "remote")


LOCAL_URL = "http://localhost:8123"  # Home Assistant on this same PC (e.g. Docker Desktop)


def _settings() -> tuple[str, str]:
    cfg = config.load()
    # No address set: assume Home Assistant runs on this PC, which works whatever the PC's network IP is.
    url = (os.environ.get("HA_URL") or cfg.get("home_assistant_url") or LOCAL_URL).strip().rstrip("/")
    token = (os.environ.get("HA_TOKEN") or cfg.get("home_assistant_token") or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "http://" + url
    return url, token


def configured() -> bool:
    url, token = _settings()
    return bool(url and token)


def _api(method: str, path: str, body=None, timeout: float = 15):
    url, token = _settings()
    if not (url and token):
        raise RuntimeError("Home Assistant isn't set up. Add its address and a long-lived access token in "
                           "Fenix's setup screen (tray icon > Setup & keys).")
    req = urllib.request.Request(f"{url}/api/{path.lstrip('/')}", method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        if e.code == 401:
            raise RuntimeError("Home Assistant rejected the access token (401). Create a new long-lived token.")
        raise RuntimeError(f"Home Assistant error {e.code}: {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Can't reach Home Assistant at {url}: {e.reason}")
    try:
        return json.loads(raw)
    except ValueError:
        return raw


# One template call returns entity id -> area name for every entity (the REST API has no areas endpoint).
AREA_TEMPLATE = "{% set ns = namespace(d={}) %}{% for s in states %}{% set a = area_name(s.entity_id) %}" \
                "{% if a %}{% set ns.d = dict(ns.d, **{s.entity_id: a}) %}{% endif %}{% endfor %}{{ ns.d | tojson }}"


def _areas() -> dict:
    try:
        result = _api("POST", "template", {"template": AREA_TEMPLATE})
        return result if isinstance(result, dict) else json.loads(result)
    except Exception:
        return {}


def _name(s: dict) -> str:
    return s.get("attributes", {}).get("friendly_name") or s["entity_id"]


def _brief_state(s: dict) -> str:
    """'on, 80% brightness' / '72°F' / 'heat, set to 70, currently 68'."""
    a, st = s.get("attributes", {}), s.get("state", "")
    domain = s["entity_id"].split(".")[0]
    unit = a.get("unit_of_measurement") or ""
    if domain in ("scene", "script", "button"):
        return f"{domain} (activate with {'press' if domain == 'button' else 'turn_on'})"
    if domain == "light" and st == "on" and a.get("brightness") is not None:
        return f"on, {round(a['brightness'] / 255 * 100)}% brightness"
    if domain == "climate":
        parts = [st]
        if a.get("temperature") is not None:
            parts.append(f"set to {a['temperature']}")
        if a.get("current_temperature") is not None:
            parts.append(f"currently {a['current_temperature']}")
        return ", ".join(parts)
    if domain == "cover" and a.get("current_position") is not None:
        return f"{st}, {a['current_position']}% open"
    if domain == "media_player" and a.get("media_title"):
        return f"{st}: {a['media_title']}" + (f" by {a['media_artist']}" if a.get("media_artist") else "")
    return f"{st}{(' ' + unit) if unit else ''}"


def home_devices(search: str = "", kind: str = "") -> str:
    """List Home Assistant devices with their current state and room, optionally filtered.

    Args:
        search: Words to match in the name, entity id or room, e.g. "kitchen", "lamp", "garage".
        kind: Entity type to show, e.g. "light", "climate", "sensor", "lock" (empty = all useful types).
    """
    states = _api("GET", "states")
    areas = _areas()
    words = [w for w in search.lower().split() if w]
    rows = []
    for s in states:
        eid = s["entity_id"]
        domain = eid.split(".")[0]
        if kind and domain != kind.strip().lower():
            continue
        if not kind and domain not in USEFUL:
            continue
        if s.get("state") == "unavailable" and not words:
            continue
        hay = f"{eid} {_name(s)} {areas.get(eid, '')}".lower()
        if words and not all(w in hay for w in words):
            continue
        rows.append((areas.get(eid, "~"), domain, f"{_name(s)} [{eid}]: {_brief_state(s)}"))
    if not rows:
        return f"No Home Assistant devices match '{search or kind}'." if (search or kind) else "No devices found."
    rows.sort()
    limit = 80
    lines, room = [], None
    for area, _, text in rows[:limit]:
        if area != room:
            room = area
            lines.append(f"{area if area != '~' else 'No room'}:")
        lines.append(f"  {text}")
    if len(rows) > limit:
        lines.append(f"... and {len(rows) - limit} more; search to narrow it down.")
    return "\n".join(lines)


def home_state(entity_id: str) -> str:
    """Full details of one Home Assistant device: state and all attributes (brightness, temperatures, modes...).

    Args:
        entity_id: e.g. "light.kitchen" or "climate.living_room".
    """
    s = _api("GET", f"states/{entity_id.strip()}")
    attrs = {k: v for k, v in s.get("attributes", {}).items() if k not in ("friendly_name", "icon", "entity_picture")}
    return f"{_name(s)} [{s['entity_id']}]: {s['state']} (last changed {s.get('last_changed', '?')[:16]})\n" + \
        json.dumps(attrs, default=str)[:3000]


# A TV app takes a while to load and ignores buttons until it has (Roku doesn't say when it's ready).
APP_LOAD_SECONDS = 10
CLEAR_PRESSES = 60  # a TV has no "clear" key, so backspace this many times before typing
_app_opened = float("-inf")  # time.monotonic() of the last app launch


def _app_in_front(remote_id: str) -> str:
    """The app a Roku TV is showing, "" if unknown. Matters because apps such as YouTube treat backspace as Back."""
    player = "media_player." + remote_id.split(".", 1)[1]
    try:
        _api("POST", "services/homeassistant/update_entity", {"entity_id": player})  # the TV may have moved on
        return _api("GET", f"states/{player}")["attributes"].get("app_name") or ""
    except Exception:
        return ""


def home_control(entity_id: str, service: str, data_json: str = "") -> str:
    """Control a Home Assistant device by calling a service on it.

    Args:
        entity_id: e.g. "light.kitchen". For scenes/scripts use the scene/script entity.
        service: e.g. turn_on, turn_off, toggle, open_cover, close_cover, lock, unlock, set_temperature,
            set_hvac_mode, media_play_pause, volume_set, start (vacuum), alarm_arm_away, press (button),
            send_command (TV remote buttons and typing, on a remote.* entity), search (Roku search, media_player).
        data_json: Optional extra service data as JSON, e.g. {"brightness_pct": 40}, {"color_name": "blue"},
            {"temperature": 70}, {"hvac_mode": "heat"}, {"volume_level": 0.3}, {"position": 50}.
            For remote buttons: {"command": "select"} (the OK button), or several in order:
            {"command": ["right", "right", "select"]}. Buttons: up, down, left, right, select, back, home, backspace
            (delete one character; add "num_repeats" for more).
            To type into an open text box: {"text": "a320 landings"}. For search: {"keyword": "top gun"}.
    """
    entity_id = entity_id.strip()
    domain = entity_id.split(".")[0]
    if domain not in CONTROLLABLE:
        return f"{entity_id} isn't something Fenix can control (type {domain})."
    try:
        extra = json.loads(data_json) if data_json.strip() else {}
        if not isinstance(extra, dict):
            raise ValueError
    except ValueError:
        return "data_json must be a JSON object, e.g. {\"brightness_pct\": 40}."
    # Scenes and scripts are activated with turn_on; buttons with press.
    service = service.strip()
    global _app_opened
    if domain == "remote":
        time.sleep(max(0, _app_opened + APP_LOAD_SECONDS - time.monotonic()))
    if domain == "remote" and "text" in extra:
        text = str(extra["text"])
        if not text:
            return "There's no text to type."
        clear = _app_in_front(entity_id).startswith("Roku")  # only Roku's own screens; elsewhere it exits the app
        if clear:
            _api("POST", "services/remote/send_command",
                 {"entity_id": entity_id, "command": "backspace", "num_repeats": CLEAR_PRESSES}, timeout=40)
        _api("POST", "services/remote/send_command", {"entity_id": entity_id, "command": "Lit_" + text}, timeout=40)
        done = "Cleared the box and typed" if clear else "Typed (without clearing: inside an app, backspace goes back)"
        return f"{done} '{text}'. The TV doesn't report whether a box was open to receive it."
    if domain == "remote" and "backspace" in str(extra.get("command", "")).lower():
        app = _app_in_front(entity_id)
        if not app.startswith("Roku"):
            return (f"Not pressed: in {app or 'this app'}, backspace may act as Back and leave the app. Delete "
                    "with the delete key on the app's on-screen keyboard (arrows and OK) instead.")
    # "search" on a TV is the Roku integration's own action, not a media_player one
    api_domain = "roku" if (domain, service) == ("media_player", "search") else domain
    _api("POST", f"services/{api_domain}/{service}", {"entity_id": entity_id, **extra})
    if service == "select_source" and extra.get("source") != "Home":
        _app_opened = time.monotonic()
    if domain in ("script", "scene", "button"):
        # HA only says it started this; whether the steps inside worked (an Echo, a plug...) is not reported back.
        return (f"Started {entity_id}. Home Assistant doesn't report whether its steps worked, so the result isn't "
                "confirmed: say you ran it, and ask the user to tell you if nothing happened.")
    try:
        after = _api("GET", f"states/{entity_id}")
        return f"Done. {_name(after)} is now {_brief_state(after)}."
    except Exception:
        return "Done."


def home_status() -> str:
    """Quick check that Home Assistant is reachable: version, location name and number of devices."""
    cfg = _api("GET", "config")
    n = len(_api("GET", "states"))
    return f"Connected to Home Assistant {cfg.get('version', '?')} ('{cfg.get('location_name', 'Home')}'), {n} entities."
