"""All Fenix tools in one place: the function, its JSON schema, and whether it needs approval."""
from . import computer, flights, location, schedules, weather


def _is_website(target: str) -> bool:
    """Only plain http(s) web addresses open without asking; programs, scripts, files and folders ask first."""
    t = target.strip().lower()
    return (t.startswith("http://") or t.startswith("https://")) and not any(c in t for c in '"\n\r')


def _schema(props: dict, required: list[str] = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


STR = {"type": "string"}
NUM = {"type": "number"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}

# name -> (function, description, input_schema, needs_approval)
# needs_approval is True/False, or a function of the call's arguments returning True/False.
TOOLS = {
    "get_location": (location.get_location,
                     "Get this computer's current location (city and coordinates).", _schema({}), False),
    "get_weather": (weather.get_weather,
                    "Current weather and daily forecast. Omit place for the user's location.",
                    _schema({"place": {**STR, "description": "City or place name; empty = user's location"},
                             "days": {**INT, "description": "Forecast days, 1-7"}}), False),
    "flights_nearby": (flights.flights_nearby,
                       "Live aircraft overhead/nearby from ADS-B data, closest first.",
                       _schema({"radius_miles": {**NUM, "description": "Search radius in miles (default 25)"},
                                "place": {**STR, "description": "Search around this place instead of the user"},
                                "limit": {**INT, "description": "Max aircraft to list (default 15)"}}), False),
    "airport_activity": (flights.airport_activity,
                         "Live airport picture from ADS-B: planes taxiing or parked on the ground (likely next "
                         "departures), just departed, and arriving. Use for 'what's leaving/landing at <airport>'. "
                         "Not an official schedule.",
                         _schema({"airport": {**STR, "description": "ICAO code like KIND (IND also works)"}},
                                 ["airport"]), False),
    "airport_schedule": (schedules.airport_schedule,
                         "Official departure or arrival schedule for an airport: flight numbers, destinations, "
                         "scheduled and estimated times, gates, delays and cancellations.",
                         _schema({"airport": {**STR, "description": "ICAO (KIND) or IATA (IND) code"},
                                  "direction": {"type": "string", "enum": ["Departure", "Arrival"]},
                                  "minutes_ahead": {**INT, "description": "Look-ahead window in minutes (default 60, max 720)"},
                                  "minutes_back": {**INT, "description": "Also include flights from this many minutes ago"}},
                                 ["airport"]), False),
    "track_flight": (flights.track_flight,
                     "Find where a specific flight is right now by ICAO callsign (e.g. UAL123) or registration.",
                     _schema({"callsign": STR}, ["callsign"]), False),
    "system_info": (computer.system_info, "Local time, OS, uptime and free disk space.", _schema({}), False),
    "list_directory": (computer.list_directory, "List files and folders in a directory. Supports ~.",
                       _schema({"path": STR}), False),
    "read_file": (computer.read_file, "Read a text file. Supports ~.", _schema({"path": STR}, ["path"]), False),
    "search_files": (computer.search_files, "Find files by glob pattern (e.g. *.pdf) under a folder, recursively.",
                     _schema({"pattern": STR, "folder": STR, "limit": INT}, ["pattern"]), False),
    "open_item": (computer.open_item, "Open an app (e.g. notepad, spotify), a file, a folder, or a URL. "
                  "Websites open immediately; apps, files and folders need the user's approval.",
                  _schema({"target": STR}, ["target"]), lambda args: not _is_website(args.get("target", ""))),
    "write_file": (computer.write_file, "Create, overwrite, or append to a text file.",
                   _schema({"path": STR, "content": STR, "append": BOOL}, ["path", "content"]), True),
    "run_command": (computer.run_command,
                    "Run a PowerShell command on the user's Windows PC. Use for anything the other tools can't do "
                    "(installing, deleting, moving files, controlling settings, checking processes).",
                    _schema({"command": STR, "timeout_seconds": INT}, ["command"]), True),
}


def tool_definitions() -> list[dict]:
    """Tool definitions in the Claude API format."""
    return [{"name": name, "description": desc, "input_schema": schema, "strict": True}
            for name, (_, desc, schema, _) in TOOLS.items()]


def needs_approval(name: str, args: dict) -> bool:
    rule = TOOLS[name][3]
    return bool(rule(args)) if callable(rule) else rule


def run_tool(name: str, args: dict) -> str:
    return str(TOOLS[name][0](**args))
