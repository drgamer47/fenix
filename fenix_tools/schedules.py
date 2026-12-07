"""Airport departure/arrival schedules (FIDS) from AeroDataBox via RapidAPI.

Needs a free key: sign up at https://rapidapi.com/aedbx-aedbx/api/aerodatabox, subscribe to the free plan,
then set the AERODATABOX_API_KEY environment variable (or "aerodatabox_api_key" in config.json).
"""
import os
import urllib.error

from . import config
from .net import get_json

API = "https://aerodatabox.p.rapidapi.com"
HOST = "aerodatabox.p.rapidapi.com"


def _key() -> str | None:
    return os.environ.get("AERODATABOX_API_KEY") or config.load().get("aerodatabox_api_key")


def _clock(t: dict | None) -> str:
    """'2026-12-06 18:05-05:00' -> '6:05 PM'."""
    if not t or not t.get("local"):
        return ""
    hh, mm = int(t["local"][11:13]), t["local"][14:16]
    return f"{(hh % 12) or 12}:{mm} {'AM' if hh < 12 else 'PM'}"


def _minutes(t: dict | None) -> int | None:
    if not t or not t.get("local"):
        return None
    s = t["local"]
    return int(s[8:10]) * 1440 + int(s[11:13]) * 60 + int(s[14:16])


def _format(f: dict, direction: str) -> str:
    here, there = (f.get("departure"), f.get("arrival")) if direction == "Departure" else (f.get("arrival"), f.get("departure"))
    here = here or f.get("movement") or {}
    there_ap = (there or {}).get("airport", {})
    place = there_ap.get("municipalityName") or there_ap.get("shortName") or there_ap.get("name") or "?"
    code = there_ap.get("iata") or there_ap.get("icao") or ""
    parts = [f"{_clock(here.get('scheduledTime')):>8}", f.get("number", "?"),
             f"{'to' if direction == 'Departure' else 'from'} {place}" + (f" ({code})" if code else "")]
    if f.get("airline", {}).get("name"):
        parts.append(f["airline"]["name"])
    if f.get("aircraft", {}).get("model"):
        parts.append(f["aircraft"]["model"])
    if here.get("terminal") or here.get("gate"):
        parts.append(" ".join(x for x in (f"terminal {here['terminal']}" if here.get("terminal") else "",
                                          f"gate {here['gate']}" if here.get("gate") else "") if x))
    status = f.get("status", "Unknown")
    # Delay = revised gate time vs scheduled gate time (runway time includes normal taxi, so it's shown separately).
    revised = here.get("revisedTime")
    sched_m, rev_m = _minutes(here.get("scheduledTime")), _minutes(revised)
    if rev_m is not None and sched_m is not None and abs(rev_m - sched_m) >= 5:
        late = rev_m - sched_m
        status += f", now {_clock(revised)} ({abs(late)} min {'late' if late > 0 else 'early'})"
    if here.get("runwayTime"):
        status += f", {'takeoff' if direction == 'Departure' else 'landing'} ~{_clock(here['runwayTime'])}"
        run_m = _minutes(here["runwayTime"])
        flagged = rev_m is not None and sched_m is not None and rev_m - sched_m >= 5
        if not flagged and run_m is not None and sched_m is not None and run_m - sched_m > 25:
            status += f" (likely delayed ~{run_m - sched_m} min)"
    if f.get("isCargo"):
        status += ", cargo"
    parts.append(status)
    return " | ".join(parts)


def flight_route(callsign: str) -> str:
    """Route and times for a flight by ICAO callsign (e.g. AAL2356): origin, destination, departure and
    scheduled/estimated arrival. Returns "" if unavailable (no key, unknown flight, quota, network)."""
    key = _key()
    if not key:
        return ""
    try:
        data = get_json(f"{API}/flights/callsign/{callsign}", {"withAircraftImage": "false", "withLocation": "false"},
                        headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST}, timeout=20)
    except Exception:
        return ""
    flights = data if isinstance(data, list) else []
    if not flights:
        return ""
    # Today's schedule can list several legs with this callsign; prefer the one in the air.
    order = {"EnRoute": 0, "Departed": 1, "Approaching": 1, "Delayed": 2, "Boarding": 3, "GateClosed": 3, "Expected": 4}
    f = min(flights, key=lambda x: order.get(x.get("status", ""), 9))
    dep, arr = f.get("departure") or {}, f.get("arrival") or {}

    def name(leg):
        ap = leg.get("airport") or {}
        city = ap.get("municipalityName") or ap.get("shortName") or ap.get("name") or "?"
        code = ap.get("iata") or ap.get("icao") or ""
        return city + (f" ({code})" if code else "")

    lines = [f"Route: {f.get('number', callsign)} from {name(dep)} to {name(arr)}, status {f.get('status', 'unknown')}."]
    took_off = dep.get("runwayTime") or dep.get("revisedTime") or dep.get("scheduledTime")
    if took_off:
        lines.append(f"Departed {_clock(took_off)} (origin local time).")
    sched, est = arr.get("scheduledTime"), arr.get("revisedTime") or arr.get("predictedTime")
    if sched:
        line = f"Arrival (destination local time): scheduled {_clock(sched)}"
        if est and _minutes(est) is not None and _minutes(sched) is not None:
            diff = _minutes(est) - _minutes(sched)
            line += f", estimated {_clock(est)}" + (f" ({abs(diff)} min {'late' if diff > 0 else 'early'})" if abs(diff) >= 5 else " (on time)")
        if arr.get("predictedTime") and arr.get("revisedTime"):
            line += f"; independent prediction {_clock(arr['predictedTime'])}"
        if sched.get("local"):
            line += f" (UTC{sched['local'][-6:]})"
        lines.append(line + ".")
    loc = (arr.get("airport") or {}).get("location") or {}
    if loc.get("lat") is not None:
        lines.append(f"Destination coordinates {loc['lat']}, {loc['lon']}.")
    return "\n".join(lines)


def airport_schedule(airport: str, direction: str = "Departure", minutes_ahead: int = 60,
                     minutes_back: int = 0) -> str:
    """Official flight schedule for an airport (flight numbers, destinations, times, gates, delays).

    Args:
        airport: Airport code, ICAO (KIND) or IATA (IND).
        direction: "Departure" or "Arrival".
        minutes_ahead: How far ahead of the current time at the airport to look (max 720).
        minutes_back: How far before now to start, e.g. 30 to include flights that just left.
    """
    key = _key()
    if not key:
        return ("Schedules aren't set up: no AeroDataBox API key. The user needs a free key from "
                "https://rapidapi.com/aedbx-aedbx/api/aerodatabox set as AERODATABOX_API_KEY.")
    code = airport.strip().upper()
    code_type = "icao" if len(code) == 4 else "iata"
    direction = "Arrival" if direction.lower().startswith("arr") else "Departure"
    minutes_back = max(0, min(int(minutes_back), 720))
    duration = max(1, min(int(minutes_ahead) + minutes_back, 720))
    try:
        data = get_json(f"{API}/flights/airports/{code_type}/{code}", {
            "offsetMinutes": -minutes_back, "durationMinutes": duration, "direction": direction,
            "withLeg": "true", "withCancelled": "true", "withCodeshared": "false",
            "withCargo": "true", "withPrivate": "false",
        }, headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST}, timeout=30)
    except urllib.error.HTTPError as e:
        try:
            reason = e.read().decode(errors="replace")[:300]
        except Exception:
            reason = ""
        if e.code in (401, 403):
            return f"AeroDataBox refused the request (HTTP {e.code}): {reason}"
        if e.code == 429:
            return "AeroDataBox rate limit or monthly quota reached."
        if e.code == 400:
            return f"AeroDataBox didn't accept that request (unknown airport {code}, or time window too long for the plan)."
        raise
    flights = data.get("departures" if direction == "Departure" else "arrivals", [])
    if not flights:
        return f"No scheduled {direction.lower()}s found at {code} in that window."
    flights.sort(key=lambda f: ((f.get("departure") if direction == "Departure" else f.get("arrival")) or {})
                 .get("scheduledTime", {}).get("utc", ""))
    word = "departures" if direction == "Departure" else "arrivals"
    lines = [f"{len(flights)} {word} at {code}, next {minutes_ahead} min (times are airport local time):"]
    lines += [_format(f, direction) for f in flights[:40]]
    if len(flights) > 40:
        lines.append(f"... and {len(flights) - 40} more")
    return "\n".join(lines)
