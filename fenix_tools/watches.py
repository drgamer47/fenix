"""Flight alerts: Fenix watches a flight or the sky in the background and announces what happens.

- watch_flight: tell me when AAL2356 lands / departs / passes overhead
- watch_sky:    tell me when something interesting (heavies, military, chosen types, low planes) flies near me
The backend's background loop calls check() about once a minute.
"""
import re
import time
import uuid

from . import config, store
from .flights import API, _bearing, _distance_nm
from .location import locate
from .net import get_json

NAME = "watches"
FLIGHT_EXPIRY_HOURS = 24
SKY_REPEAT_HOURS = 2  # announce the same aircraft again only after this long
OVERHEAD_MILES = 10

# "Interesting" when no types are given: big or rare aircraft (plus anything flagged military).
INTERESTING = {"A388", "B744", "B748", "B74S", "A124", "A225", "AN22", "B52", "C17", "C5M", "C130", "C30J", "K35R",
               "KC46", "E3TF", "E6", "B1", "B2", "F16", "F15", "F18", "F35", "F22", "A10", "V22", "H60", "CONC",
               "B29", "B17", "P51", "DC3", "B377", "BLCF", "A3ST", "A337", "U2"}


TYPE_NAMES = {
    "A19N": "Airbus A319neo", "A20N": "Airbus A320neo", "A21N": "Airbus A321neo", "A319": "Airbus A319",
    "A320": "Airbus A320", "A321": "Airbus A321", "A332": "Airbus A330-200", "A333": "Airbus A330-300",
    "A339": "Airbus A330-900", "A359": "Airbus A350-900", "A35K": "Airbus A350-1000", "A388": "Airbus A380",
    "B712": "Boeing 717", "B737": "Boeing 737-700", "B738": "Boeing 737-800", "B739": "Boeing 737-900",
    "B38M": "Boeing 737 MAX 8", "B39M": "Boeing 737 MAX 9", "B752": "Boeing 757", "B753": "Boeing 757-300",
    "B763": "Boeing 767", "B764": "Boeing 767-400", "B772": "Boeing 777-200", "B77L": "Boeing 777-200LR",
    "B77W": "Boeing 777-300ER", "B788": "Boeing 787-8", "B789": "Boeing 787-9", "B78X": "Boeing 787-10",
    "B744": "Boeing 747-400", "B748": "Boeing 747-8", "B74S": "Boeing 747SP", "MD11": "MD-11",
    "CRJ2": "CRJ-200", "CRJ7": "CRJ-700", "CRJ9": "CRJ-900", "E170": "Embraer 170", "E75L": "Embraer 175",
    "E75S": "Embraer 175", "E190": "Embraer 190", "E545": "Embraer Legacy 450", "E550": "Embraer Praetor 600",
    "E55P": "Embraer Phenom 300", "E50P": "Embraer Phenom 100", "C172": "Cessna 172", "C182": "Cessna 182",
    "C208": "Cessna Caravan", "C68A": "Cessna Latitude", "C560": "Cessna Citation", "C56X": "Cessna Citation Excel",
    "CL30": "Challenger 300", "CL35": "Challenger 350", "GLF4": "Gulfstream IV", "GLF5": "Gulfstream V",
    "GLF6": "Gulfstream G650", "PC12": "Pilatus PC-12", "SR22": "Cirrus SR22", "BE20": "King Air", "PA28": "Piper Cherokee",
    "C17": "C-17 Globemaster", "C5M": "C-5 Galaxy", "C130": "C-130 Hercules", "C30J": "C-130J Super Hercules",
    "K35R": "KC-135 Stratotanker", "KC46": "KC-46 Pegasus", "B52": "B-52 bomber", "F16": "F-16", "F35": "F-35",
    "A124": "Antonov An-124", "BLCF": "Boeing 747 Dreamlifter", "A3ST": "Airbus Beluga", "H60": "Black Hawk helicopter",
    "V22": "V-22 Osprey",
}


def _a(name: str) -> str:
    """'an Airbus A320' / 'a Boeing 737'."""
    return ("an " if name[:1].upper() in "AEIOU" or name[:2].upper() in ("F-", "F1", "F3", "MD") else "a ") + name


def _feet(nm: float) -> str:
    return f"{nm * 1.15078:.0f} miles" if config.load()["units"] == "imperial" else f"{nm * 1.852:.0f} km"


def _alt_text(alt) -> str:
    if alt == "ground":
        return "on the ground"
    if not isinstance(alt, (int, float)):
        return ""
    return f"{alt:,.0f} feet" if config.load()["units"] == "imperial" else f"{alt * 0.3048:,.0f} meters"


def _live(callsign: str) -> dict | None:
    ac = get_json(f"{API}/callsign/{callsign}").get("ac", [])
    return ac[0] if ac else None


def watch_flight(callsign: str, event: str = "lands") -> str:
    """Watch a flight in the background and announce out loud when it lands, departs, or passes near the user.

    Args:
        callsign: ICAO callsign like AAL2356 (airline codes are ICAO: AAL not AA).
        event: "lands", "departs", or "overhead".
    """
    cs = callsign.strip().upper().replace(" ", "")
    if event not in ("lands", "departs", "overhead"):
        return "event must be lands, departs or overhead."
    ac = _live(cs)
    airborne = bool(ac) and isinstance(ac.get("alt_baro"), (int, float)) and ac["alt_baro"] > 500
    if event == "departs" and airborne:
        return f"{cs} is already airborne at {_alt_text(ac['alt_baro'])}."
    if event == "lands" and not ac:
        note = " It isn't broadcasting yet; I'll watch for it to take off and then land."
    else:
        note = ""
    dest = None
    if event == "lands":
        from .schedules import flight_route
        route = flight_route(cs)
        m = re.search(r"Destination coordinates (-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)", route)
        n = re.search(r" to (.+?), status", route)
        if m:
            dest = {"lat": float(m.group(1)), "lon": float(m.group(2)), "name": n.group(1) if n else "its destination"}
    item = {"id": uuid.uuid4().hex[:8], "kind": "flight", "callsign": cs, "event": event, "dest": dest,
            "created": time.time(), "airborne": airborne, "low_near_dest": False, "last_seen": time.time() if ac else 0}
    store.update(NAME, lambda items: items.append(item))
    what = {"lands": f"lands{' at ' + dest['name'] if dest else ''}", "departs": "takes off",
            "overhead": "passes near you"}[event]
    return f"Watching {cs}: I'll announce when it {what}.{note}"


def watch_sky(aircraft_types: list[str] | None = None, military: bool = False, max_altitude_ft: int = 0,
              radius_miles: float = 15) -> str:
    """Keep watching the sky near the user and announce matching aircraft as they pass (until cancelled).

    Args:
        aircraft_types: ICAO type codes to look for, e.g. ["B744", "C17"]. Empty = "anything interesting"
            (jumbo jets, A380, military and rare aircraft).
        military: Also announce any military aircraft.
        max_altitude_ft: Only aircraft below this altitude (0 = any altitude), e.g. 3000 for low fliers.
        radius_miles: How far from the user to watch (default 15).
    """
    types = sorted({t.strip().upper() for t in (aircraft_types or []) if t.strip()})
    item = {"id": uuid.uuid4().hex[:8], "kind": "sky", "types": types, "military": bool(military),
            "max_altitude_ft": int(max_altitude_ft or 0), "radius_miles": float(radius_miles or 15),
            "created": time.time(), "announced": {}}
    store.update(NAME, lambda items: items.append(item))
    return f"Watching the sky: {_describe_watch(item)}."


def _describe_watch(w: dict) -> str:
    if w["kind"] == "flight":
        return f"{w['callsign']} until it {dict(lands='lands', departs='takes off', overhead='passes near you')[w['event']]}"
    what = (", ".join(w["types"]) if w["types"] else "military aircraft" if w["military"]
            else "all aircraft" if w["max_altitude_ft"] else "interesting aircraft (heavies, military, rare types)")
    if w["military"] and w["types"]:
        what += " and any military aircraft"
    if w["max_altitude_ft"]:
        what += f" below {w['max_altitude_ft']:,} ft"
    return f"{what} within {w['radius_miles']:.0f} miles"


def list_watches() -> str:
    """List the flights and sky watches Fenix is currently watching."""
    items = store.load(NAME)
    return "\n".join(f"- {_describe_watch(w)}" for w in items) if items else "Not watching anything."


def cancel_watch(text: str) -> str:
    """Stop watching a flight or the sky.

    Args:
        text: The callsign, "sky", or "all".
    """
    t = text.strip().lower()

    def remove(items):
        if t == "all":
            n = len(items); items.clear()
            return f"Stopped all {n} watches."
        for i, w in enumerate(items):
            if (w["kind"] == "flight" and w["callsign"].lower() == t.replace(" ", "")) or (t in ("sky", "the sky") and w["kind"] == "sky"):
                return f"Stopped watching {_describe_watch(items.pop(i))}."
        for i, w in enumerate(items):
            if t in _describe_watch(w).lower():
                return f"Stopped watching {_describe_watch(items.pop(i))}."
        return f"No watch matching '{text}'."
    return store.update(NAME, remove)


# ---------------- background checks ----------------

def _check_flight(w: dict, here: dict | None) -> str | None:
    """Update one flight watch; return an announcement when its event happens."""
    cs, now = w["callsign"], time.time()
    ac = _live(cs)
    if ac:
        w["last_seen"] = now
        alt = ac.get("alt_baro")
        lat, lon = ac.get("lat"), ac.get("lon")
        if isinstance(alt, (int, float)) and alt > 500:
            if w["event"] == "departs" and not w["airborne"]:
                w["done"] = True
                return f"Captain, {cs} has taken off and is climbing through {_alt_text(alt)}."
            w["airborne"] = True
        if w["event"] == "lands" and w.get("dest") and lat is not None:
            near = _distance_nm(lat, lon, w["dest"]["lat"], w["dest"]["lon"]) < 20
            if near and isinstance(alt, (int, float)) and alt < 5000:
                w["low_near_dest"] = True
        if w["event"] == "lands" and w["airborne"] and alt == "ground":
            w["done"] = True
            where = f" at {w['dest']['name']}" if w.get("dest") else ""
            return f"Captain, {cs} has landed{where}."
        if w["event"] == "overhead" and here and lat is not None:
            nm = _distance_nm(here["lat"], here["lon"], lat, lon)
            if nm * 1.15078 <= OVERHEAD_MILES:
                w["done"] = True
                return (f"Captain, {cs} is passing {_feet(nm)} {_bearing(here['lat'], here['lon'], lat, lon)} of you "
                        f"at {_alt_text(alt)}.")
    elif w["event"] == "lands" and w["low_near_dest"] and now - w["last_seen"] > 180:
        w["done"] = True  # dropped off radar while low near the destination: on the ground
        return f"Captain, {cs} appears to have landed at {w['dest']['name']}."
    if now - w["created"] > FLIGHT_EXPIRY_HOURS * 3600:
        w["done"] = True
        return f"I've stopped watching {cs}; nothing happened in {FLIGHT_EXPIRY_HOURS} hours."
    return None


def _check_sky(w: dict, here: dict, aircraft: list) -> list[str]:
    out, now = [], time.time()
    w["announced"] = {h: t for h, t in w["announced"].items() if now - t < SKY_REPEAT_HOURS * 3600}
    for a in aircraft:
        if a.get("lat") is None or a.get("hex") in w["announced"]:
            continue
        nm = _distance_nm(here["lat"], here["lon"], a["lat"], a["lon"])
        if nm * 1.15078 > w["radius_miles"]:
            continue
        alt = a.get("alt_baro")
        if w["max_altitude_ft"] and not (isinstance(alt, (int, float)) and alt <= w["max_altitude_ft"]):
            continue
        t = (a.get("t") or "").upper()
        is_mil = bool((a.get("dbFlags") or 0) & 1)
        if w["types"]:                      # chosen types (plus military if asked)
            match = t in w["types"] or (w["military"] and is_mil)
        elif w["military"]:                 # "tell me about military planes"
            match = is_mil
        elif w["max_altitude_ft"]:          # "tell me about anything flying low"
            match = True
        else:                               # "anything interesting"
            match = t in INTERESTING or is_mil
        if not match:
            continue
        w["announced"][a["hex"]] = now
        name = TYPE_NAMES.get(t) or a.get("desc") or (f"aircraft type {t}" if t else "aircraft")
        if is_mil and "military" not in name.lower():
            name = "military " + name
        cs = (a.get("flight") or "").strip()
        out.append(f"Captain, {_a(name)}{' (' + cs + ')' if cs else ''} is {_feet(nm)} "
                   f"{_bearing(here['lat'], here['lon'], a['lat'], a['lon'])} of you at {_alt_text(alt) or 'unknown altitude'}.")
    return out


def check() -> list[str]:
    """Run every watch once. Returns announcements to speak."""
    if not store.load(NAME):
        return []
    try:
        here = locate()
    except Exception:
        here = None
    sky_cache: dict[float, list] = {}

    def run(items):
        out = []
        for w in items:
            try:
                if w["kind"] == "flight":
                    msg = _check_flight(w, here)
                    if msg:
                        out.append(msg)
                elif w["kind"] == "sky" and here:
                    r = w["radius_miles"]
                    if r not in sky_cache:
                        nm = max(1, min(round(r / 1.15078) + 1, 250))
                        sky_cache[r] = get_json(f"{API}/point/{here['lat']:.4f}/{here['lon']:.4f}/{nm}").get("ac", [])
                    out += _check_sky(w, here, sky_cache[r])
            except Exception:
                continue  # network hiccup: try again next minute
        items[:] = [w for w in items if not w.get("done")]
        return out
    return store.update(NAME, run)
