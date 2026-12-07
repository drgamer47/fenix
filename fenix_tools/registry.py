"""All Fenix tools in one place: the function, its JSON schema, and whether it needs approval."""
from . import computer, flights, homeassistant, location, media, memory, reminders, schedules, watches, weather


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
                     "Find where a specific flight is right now by ICAO callsign (e.g. UAL123) or registration, "
                     "with its route and scheduled/estimated landing time.",
                     _schema({"callsign": STR}, ["callsign"]), False),
    "watch_flight": (watches.watch_flight,
                     "Watch a flight in the background and announce out loud when it lands, takes off, or passes "
                     "near the user. Use for 'tell me when <flight> lands'.",
                     _schema({"callsign": {**STR, "description": "ICAO callsign, e.g. AAL2356"},
                              "event": {"type": "string", "enum": ["lands", "departs", "overhead"]}},
                             ["callsign", "event"]), False),
    "watch_sky": (watches.watch_sky,
                  "Keep watching the sky near the user and announce matching aircraft as they pass, until cancelled. "
                  "Use for 'tell me if anything interesting / a 747 / military / something low flies over'.",
                  _schema({"aircraft_types": {"type": "array", "items": STR,
                                              "description": "ICAO type codes like B744, C17; empty = anything interesting"},
                           "military": {**BOOL, "description": "Announce military aircraft"},
                           "max_altitude_ft": {**INT, "description": "Only below this altitude; 0 = any"},
                           "radius_miles": {**NUM, "description": "Watch radius, default 15"}}), False),
    "list_watches": (watches.list_watches, "List active flight and sky watches.", _schema({}), False),
    "cancel_watch": (watches.cancel_watch, "Stop a flight or sky watch.",
                     _schema({"text": {**STR, "description": "Callsign, 'sky', or 'all'"}}, ["text"]), False),
    "remember": (memory.remember,
                 "Save a lasting fact about the user to long-term memory (kept across chats and restarts).",
                 _schema({"fact": {**STR, "description": "One self-contained fact, e.g. 'Home airport is KIND'"}},
                         ["fact"]), False),
    "forget": (memory.forget, "Remove a fact from long-term memory.",
               _schema({"text": {**STR, "description": "Words from the fact to forget"}}, ["text"]), False),
    "set_reminder": (reminders.set_reminder,
                     "Set a reminder or timer that Fenix announces out loud at the given local time.",
                     _schema({"message": {**STR, "description": "What to remind about"},
                              "at_local_time": {**STR, "description": "Local time 'YYYY-MM-DD HH:MM'; compute from the current local time"},
                              "repeat": {"type": "string", "enum": ["none", "daily"]}},
                             ["message", "at_local_time"]), False),
    "list_reminders": (reminders.list_reminders, "List upcoming reminders and timers.", _schema({}), False),
    "cancel_reminder": (reminders.cancel_reminder, "Cancel a reminder.",
                        _schema({"text": {**STR, "description": "Words from the reminder, or 'all'"}}, ["text"]), False),
    "media": (media.media,
              "Control playback in whatever app is playing music/video (Spotify, YouTube...) and nudge the volume.",
              _schema({"action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop", "mute",
                                                             "volume_up", "volume_down"]}}, ["action"]), False),
    "set_volume": (media.set_volume, "Set the PC's master volume to a percentage.",
                   _schema({"percent": {**INT, "description": "0-100"}}, ["percent"]), False),
    "now_playing": (media.now_playing, "What music/video is playing now, and the current volume.", _schema({}), False),
    "lock_pc": (media.lock_pc, "Lock the PC (Windows sign-in screen).", _schema({}), False),
    # Home Assistant: the user chose no approval prompts here ("if I say the word, it can happen").
    "home_devices": (homeassistant.home_devices,
                     "List the user's smart home devices from Home Assistant (lights, switches, thermostats, locks, "
                     "covers, sensors, media players, scenes...) with state and room. Search by room or name to find "
                     "the entity_id before controlling something.",
                     _schema({"search": {**STR, "description": "Words to match in name/room, e.g. 'kitchen light'"},
                              "kind": {**STR, "description": "Entity type, e.g. light, climate, sensor; empty = all"}}),
                     False),
    "home_state": (homeassistant.home_state, "Full details and attributes of one Home Assistant entity.",
                   _schema({"entity_id": STR}, ["entity_id"]), False),
    "home_control": (homeassistant.home_control,
                     "Control a Home Assistant entity by calling a service: turn_on/turn_off/toggle, brightness and "
                     "colour (light.turn_on with data), set_temperature/set_hvac_mode (climate), open_cover/"
                     "close_cover, lock/unlock, media controls, scenes and scripts (turn_on), vacuum start, etc.",
                     _schema({"entity_id": {**STR, "description": "e.g. light.kitchen"},
                              "service": {**STR, "description": "e.g. turn_on, turn_off, toggle, set_temperature"},
                              "data_json": {**STR, "description": "Optional JSON service data, e.g. {\"brightness_pct\": 40}; '' if none"}},
                             ["entity_id", "service", "data_json"]), False),
    "home_status": (homeassistant.home_status, "Check the connection to Home Assistant.", _schema({}), False),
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


# Tools whose inputs are guaranteed to match their schema exactly. The API allows at most 20 strict tools,
# so this is reserved for tools that act on the PC or take structured input; simple lookups don't need it.
STRICT = {"run_command", "write_file", "open_item", "set_reminder", "cancel_reminder", "watch_flight", "watch_sky",
          "cancel_watch", "remember", "forget", "media", "set_volume", "track_flight", "airport_schedule",
          "home_control", "get_weather", "flights_nearby"}
assert len(STRICT) <= 20, "the Claude API allows at most 20 strict tools"


def tool_definitions() -> list[dict]:
    """Tool definitions in the Claude API format."""
    return [{"name": name, "description": desc, "input_schema": schema, "strict": name in STRICT}
            for name, (_, desc, schema, _) in TOOLS.items()]


def needs_approval(name: str, args: dict) -> bool:
    rule = TOOLS[name][3]
    return bool(rule(args)) if callable(rule) else rule


def run_tool(name: str, args: dict) -> str:
    return str(TOOLS[name][0](**args))
