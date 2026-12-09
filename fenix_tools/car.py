"""The car's diagnostics for the dashboard: read-only readings from Home Assistant, sorted into groups.

Nothing here can send a command. It only reads sensors, and never reads the vehicle's attributes (VIN, position).
"""
import json
import re

from . import carpin, homeassistant

DOMAINS = ("sensor", "binary_sensor", "device_tracker")
# First match wins, so the order matters.
GROUPS = (
    ("Fuel and range", r"fuel|range|econ|mpg|gallon"),
    ("Tires", r"tire|tyre|pressure"),
    ("Engine and oil", r"oil|engine|coolant|rpm|transmission|throttle"),
    ("Battery", r"battery|volt|charge"),
    ("Trips and mileage", r"odometer|mileage|distance|trip|mile"),
    ("Doors and security", r"door|lock|window|trunk|hood|tailgate|alarm|ignition"),
    ("Climate", r"temperature|temp\b|ambient|climate|heat|defrost"),
    ("Location", r"location|tracker|position"),
)
# Where each tire is, from the way the entity is named.
TIRES = {"FL": r"front left|left front|\blf\b|\bfl\b", "FR": r"front right|right front|\brf\b|\bfr\b",
         "RL": r"rear left|left rear|\blr\b|\brl\b", "RR": r"rear right|right rear|\brr\b"}
LOW_PSI = 28  # flagged when a tire reads under this (190 kPa)


def _template() -> str:
    domains = json.dumps(list(DOMAINS))
    return ("{% set ns = namespace(r={}) %}{% for s in states if s.domain in " + domains + " %}"
            "{% set t = [s.name, device_attr(s.entity_id, 'name'), device_attr(s.entity_id, 'manufacturer'), "
            "device_attr(s.entity_id, 'model')] | select | join(' ') %}"
            "{% set ns.r = dict(ns.r, **{s.entity_id: [t, device_attr(s.entity_id, 'name') or '']}) %}{% endfor %}"
            "{{ ns.r | tojson }}")


def _text_value(state: dict) -> str:
    st, a = state.get("state", ""), state.get("attributes", {})
    if st in ("unavailable", "unknown", "", None):
        return "-"
    domain = state["entity_id"].split(".")[0]
    kind = a.get("device_class", "")
    if domain == "binary_sensor":
        on = st == "on"
        return {"door": "Open" if on else "Closed", "window": "Open" if on else "Closed", "opening": "Open" if on else "Closed",
                "lock": "Unlocked" if on else "Locked", "problem": "Problem" if on else "OK"}.get(kind, "On" if on else "Off")
    if domain == "device_tracker":
        return {"home": "Home", "not_home": "Away"}.get(st, st)
    try:
        number = float(st)
        text = f"{number:,.0f}" if abs(number) >= 1000 or number == int(number) else f"{number:,.1f}"
    except ValueError:
        text = st
    return text


def _label(name: str, device: str) -> str:
    """The reading's own name, without the car's name in front of it."""
    if device and name.lower().startswith(device.lower()):
        name = name[len(device):]
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.strip())  # "FuelLevel" -> "Fuel Level"
    return name.strip(" :-") or device


def _tire(label: str):
    for spot, pattern in TIRES.items():
        if re.search(pattern, label.lower()):
            return spot
    return None


def _low(value: float, unit: str) -> bool:
    return value < LOW_PSI * (6.895 if unit.lower() == "kpa" else 1)


def readings() -> dict:
    """Everything the dashboard shows. Raises if Home Assistant can't be reached."""
    named = homeassistant._api("POST", "template", {"template": _template()})
    named = named if isinstance(named, dict) else json.loads(named)
    mine = {e: v for e, v in named.items() if carpin._is_car(e, v[0])}
    car = next((v[1] for v in mine.values() if v[1]), "Your car")
    groups, tires, updated, total = {}, {}, "", 0
    for state in homeassistant._api("GET", "states"):
        eid = state["entity_id"]
        if eid not in mine:
            continue
        label = _label(state.get("attributes", {}).get("friendly_name") or eid, mine[eid][1])
        if re.match(r"(command|button)\b", label.lower()):
            continue
        unit = state.get("attributes", {}).get("unit_of_measurement") or ""
        text = _text_value(state)
        hay = re.sub(r"[_.\-]+", " ", f"{label} {eid}").lower()
        total += 1
        if text != "-":
            updated = max(updated, state.get("last_updated", ""))
        spot = _tire(hay) if re.search(GROUPS[1][1], hay) else None
        if spot:
            try:
                low = _low(float(state["state"]), unit)
            except ValueError:  # no reading right now
                low = False
            tires[spot] = {"value": text, "unit": unit if text != "-" else "", "low": low}
            continue
        group = next((g for g, pattern in GROUPS if re.search(pattern, hay)), "Other")
        groups.setdefault(group, []).append({"label": label, "value": text, "unit": unit if text != "-" else ""})
    order = [g for g, _ in GROUPS] + ["Other"]
    return {"car": car, "updated": updated, "count": total, "tires": tires,
            "groups": [{"name": g, "items": sorted(groups[g], key=lambda i: i["label"])} for g in order if g in groups]}
