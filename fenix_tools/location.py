"""Find where this computer is: Windows Location services first, IP lookup as a fallback."""
import subprocess
import time

from . import config
from .net import get_json

_cache: dict = {"at": 0.0, "value": None}
CACHE_SECONDS = 600

# Uses the built-in .NET location API through Windows PowerShell (no extra packages).
_PS_SCRIPT = r"""
Add-Type -AssemblyName System.Device
$w = New-Object System.Device.Location.GeoCoordinateWatcher('High')
$null = $w.TryStart($false, [TimeSpan]::FromSeconds(8))
$deadline = (Get-Date).AddSeconds(10)
while ($w.Position.Location.IsUnknown -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 250 }
$l = $w.Position.Location
$inv = [Globalization.CultureInfo]::InvariantCulture
if ($l.IsUnknown) { 'unknown' } else { [string]::Format($inv, '{0};{1};{2}', $l.Latitude, $l.Longitude, $l.HorizontalAccuracy) }
$w.Stop()
"""


def _windows_location():
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no console flash
            stdin=subprocess.DEVNULL,
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not out or out == "unknown" or ";" not in out:
        return None
    lat, lon, acc = (float(x) for x in out.splitlines()[-1].split(";"))
    return {"lat": lat, "lon": lon, "accuracy_m": round(acc), "source": "windows_location"}


def _ip_location():
    data = get_json("https://ipinfo.io/json")
    lat, lon = (float(x) for x in data["loc"].split(","))
    return {"lat": lat, "lon": lon, "city": data.get("city"), "region": data.get("region"),
            "country": data.get("country"), "source": "ip_lookup (approximate, city level)"}


def locate() -> dict:
    """Return {'lat', 'lon', 'source', ...}. Cached for 10 minutes."""
    home = config.load().get("home_location")
    if home:
        return {**home, "source": "config.json home_location"}
    if _cache["value"] and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["value"]
    loc = _windows_location()
    try:
        ip = _ip_location()
    except Exception:
        ip = None
    if loc and ip:
        loc.update({k: ip[k] for k in ("city", "region", "country")})  # add a place name
    loc = loc or ip
    if not loc:
        raise RuntimeError("Could not determine location (Windows location off and IP lookup failed).")
    _cache.update(at=time.time(), value=loc)
    return loc


def get_location() -> str:
    """Get this computer's current location (latitude/longitude and city)."""
    loc = locate()
    place = ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
    acc = f", accuracy about {loc['accuracy_m']} m" if loc.get("accuracy_m") else ""
    return f"{place or loc.get('name', 'Unknown place')} ({loc['lat']:.4f}, {loc['lon']:.4f}) via {loc['source']}{acc}"
