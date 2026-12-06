"""Weather from Open-Meteo (free, no API key)."""
from . import config
from .location import locate
from .net import get_json

WEATHER_CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}


def geocode(place: str) -> dict:
    data = get_json("https://geocoding-api.open-meteo.com/v1/search", {"name": place, "count": 1})
    if not data.get("results"):
        raise ValueError(f"Couldn't find a place called '{place}'.")
    r = data["results"][0]
    name = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country")) if x)
    return {"lat": r["latitude"], "lon": r["longitude"], "name": name}


def get_weather(place: str = "", days: int = 3) -> str:
    """Get current conditions and a daily forecast.

    Args:
        place: City or place name, e.g. "Chicago" or "Paris, France". Leave empty for the user's current location.
        days: Number of forecast days, 1 to 7.
    """
    if place:
        loc = geocode(place)
    else:
        loc = locate()
        loc["name"] = ", ".join(x for x in (loc.get("city"), loc.get("region")) if x) or "your location"
    imperial = config.load()["units"] == "imperial"
    t_unit, w_unit = ("F", "mph") if imperial else ("C", "km/h")
    data = get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": loc["lat"], "longitude": loc["lon"],
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,wind_gusts_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
        "temperature_unit": "fahrenheit" if imperial else "celsius",
        "wind_speed_unit": "mph" if imperial else "kmh",
        "timezone": "auto", "forecast_days": max(1, min(int(days), 7)),
    })
    c = data["current"]
    lines = [
        f"Weather for {loc['name']}:",
        f"Now: {WEATHER_CODES.get(c['weather_code'], 'unknown')}, {c['temperature_2m']:.0f}°{t_unit} "
        f"(feels like {c['apparent_temperature']:.0f}°{t_unit}), humidity {c['relative_humidity_2m']}%, "
        f"wind {c['wind_speed_10m']:.0f} {w_unit} gusting {c['wind_gusts_10m']:.0f}",
    ]
    d = data["daily"]
    for i, day in enumerate(d["time"]):
        lines.append(
            f"{day}: {WEATHER_CODES.get(d['weather_code'][i], 'unknown')}, high {d['temperature_2m_max'][i]:.0f}° / "
            f"low {d['temperature_2m_min'][i]:.0f}°, {d['precipitation_probability_max'][i] or 0}% chance of precipitation, "
            f"sunrise {d['sunrise'][i][-5:]}, sunset {d['sunset'][i][-5:]}"
        )
    return "\n".join(lines)
