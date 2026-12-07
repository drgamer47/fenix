"""Live aircraft tracking from public ADS-B data (adsb.lol, free, no API key)."""
import math
import re

from . import config
from .location import locate
from .net import get_json
from .weather import geocode

API = "https://api.adsb.lol/v2"


def _distance_nm(lat1, lon1, lat2, lon2) -> float:
    r = 3440.065  # Earth radius in nautical miles
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _bearing(lat1, lon1, lat2, lon2) -> str:
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    deg = math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                  math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) % 360
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][round(deg / 45) % 8]


def _describe(ac: dict, origin: dict | None, imperial: bool) -> str:
    callsign = (ac.get("flight") or "").strip() or "no callsign"
    parts = [callsign]
    if ac.get("t"):
        parts.append(ac["t"])  # aircraft type, e.g. B738
    if ac.get("r"):
        parts.append(f"reg {ac['r']}")
    alt = ac.get("alt_baro")
    if alt == "ground":
        parts.append("on the ground")
    elif isinstance(alt, (int, float)):
        parts.append(f"{alt:,} ft" if imperial else f"{alt * 0.3048:,.0f} m")
    if ac.get("gs") is not None:
        parts.append(f"{ac['gs'] * 1.15078:.0f} mph" if imperial else f"{ac['gs'] * 1.852:.0f} km/h")
    if ac.get("track") is not None:
        parts.append(f"heading {ac['track']:.0f}°")
    if origin and ac.get("lat") is not None:
        nm = _distance_nm(origin["lat"], origin["lon"], ac["lat"], ac["lon"])
        dist = f"{nm * 1.15078:.1f} mi" if imperial else f"{nm * 1.852:.1f} km"
        parts.append(f"{dist} {_bearing(origin['lat'], origin['lon'], ac['lat'], ac['lon'])} of you")
    return " | ".join(parts)


def flights_nearby(radius_miles: float = 25, place: str = "", limit: int = 15) -> str:
    """List aircraft currently flying near the user (or near a named place), closest first.

    Args:
        radius_miles: Search radius in miles (max about 280).
        place: Optional place name to search around instead of the user's location.
        limit: Maximum number of aircraft to list.
    """
    origin = geocode(place) if place else locate()
    radius_nm = max(1, min(round(float(radius_miles) / 1.15078), 250))
    data = get_json(f"{API}/point/{origin['lat']:.4f}/{origin['lon']:.4f}/{radius_nm}")
    aircraft = [a for a in data.get("ac", []) if a.get("lat") is not None]
    if not aircraft:
        return f"No aircraft detected within {radius_miles} miles."
    aircraft.sort(key=lambda a: _distance_nm(origin["lat"], origin["lon"], a["lat"], a["lon"]))
    imperial = config.load()["units"] == "imperial"
    lines = [f"{len(aircraft)} aircraft within {radius_miles} miles; closest {min(limit, len(aircraft))}:"]
    lines += [_describe(a, origin, imperial) for a in aircraft[:limit]]
    return "\n".join(lines)


def _airport(code: str) -> dict:
    code = code.strip().upper()
    candidates = [code] + (["K" + code] if len(code) == 3 else [])  # IATA "IND" -> US ICAO "KIND"
    for c in candidates:
        try:
            data = get_json(f"https://api.adsb.lol/api/0/airport/{c}")
            if data and data.get("lat") is not None:
                return data
        except Exception:
            continue
    raise ValueError(f"Unknown airport code {code}. Use the ICAO code, e.g. KIND, KORD, EGLL.")


def airport_activity(airport: str) -> str:
    """Live picture of an airport from ADS-B: planes taxiing/parked on the ground (likely next departures),
    planes that just took off, and planes on approach. Not an official schedule.

    Args:
        airport: Airport ICAO code like "KIND" (US 3-letter codes like "IND" also work).
    """
    ap = _airport(airport)
    field_ft = ap.get("alt_feet") or 0
    data = get_json(f"{API}/point/{ap['lat']:.4f}/{ap['lon']:.4f}/20")
    imperial = config.load()["units"] == "imperial"
    ground, departing, arriving = [], [], []
    for a in data.get("ac", []):
        if a.get("lat") is None:
            continue
        dist = _distance_nm(ap["lat"], ap["lon"], a["lat"], a["lon"])
        alt = a.get("alt_baro")
        rate = a.get("baro_rate") or a.get("geom_rate") or 0
        on_ground = alt == "ground" or (isinstance(alt, (int, float)) and alt < field_ft + 300 and (a.get("gs") or 0) < 60)
        if on_ground and dist <= 3:
            state = "taxiing" if (a.get("gs") or 0) > 4 else "stopped/parked"
            ground.append(f"{_describe(a, None, imperial)} | {state}")
        elif isinstance(alt, (int, float)) and alt < field_ft + 10000:
            if rate > 300 and dist <= 20:
                departing.append((dist, f"{_describe(a, None, imperial)} | climbing {rate:,} ft/min, {dist * 1.15078:.0f} mi out"))
            elif rate < -300 and dist <= 20:
                arriving.append((dist, f"{_describe(a, None, imperial)} | descending, {dist * 1.15078:.0f} mi out"))
    lines = [f"{ap['name']} ({ap['icao']}/{ap.get('iata', '')}) live activity:"]
    lines.append(f"On the ground ({len(ground)}): " + ("\n  " + "\n  ".join(ground) if ground else "none visible "
                 "(ground coverage at airports is often patchy, so parked planes may not show)"))
    lines.append(f"Just departed ({len(departing)}):" + "".join("\n  " + s for _, s in sorted(departing)))
    lines.append(f"Arriving ({len(arriving)}):" + "".join("\n  " + s for _, s in sorted(arriving)))
    lines.append("Note: this is live radar data, not a schedule; scheduled departure times aren't available.")
    return "\n".join(lines)


def _remaining(ac: dict, route: str, imperial: bool) -> str:
    """Distance left to the destination and a rough time at current ground speed (a cross-check on the ETA)."""
    m = re.search(r"Destination coordinates (-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)", route)
    if not m or ac.get("lat") is None or not ac.get("gs"):
        return ""
    nm = _distance_nm(ac["lat"], ac["lon"], float(m.group(1)), float(m.group(2)))
    mins = nm / ac["gs"] * 60 + 15  # plus ~15 min for descent, approach and landing
    dist = f"{nm * 1.15078:,.0f} mi" if imperial else f"{nm * 1.852:,.0f} km"
    return f"Distance to destination {dist}; at current speed roughly {mins / 60:.0f} h {mins % 60:02.0f} min to landing."


def track_flight(callsign: str) -> str:
    """Find a specific flight by callsign (e.g. "UAL123", "DAL45", "N12345"): where it is now, plus its
    route (origin, destination) and scheduled/estimated landing time when available.

    Args:
        callsign: The ICAO flight callsign or registration. Airline codes are ICAO, e.g. UAL not UA.
    """
    from .schedules import flight_route

    cs = callsign.strip().upper().replace(" ", "")
    data = get_json(f"{API}/callsign/{cs}")
    aircraft = data.get("ac", [])
    if not aircraft:
        data = get_json(f"{API}/reg/{cs}")
        aircraft = data.get("ac", [])
    route = flight_route(cs) if re.fullmatch(r"[A-Z]{3}\d{1,4}[A-Z]?", cs) else ""  # airline callsigns only
    if not aircraft:
        msg = f"{cs} isn't broadcasting live position right now (not airborne, or out of receiver coverage)."
        return msg + ("\n" + route if route else "")
    try:
        origin = locate()
    except Exception:
        origin = None
    imperial = config.load()["units"] == "imperial"
    lines = [f"{_describe(a, origin, imperial)} | position {a.get('lat')}, {a.get('lon')}" for a in aircraft]
    if route:
        lines.append(route)
        left = _remaining(aircraft[0], route, imperial)
        if left:
            lines.append(left)
    else:
        lines.append("Route/ETA unavailable from the schedule service for this callsign.")
    return "\n".join(lines)
