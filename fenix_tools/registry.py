"""All Fenix tools in one place: the function, its JSON schema, and whether it needs approval."""
from . import artifacts, bank, camera, computer, config, dash, editor, events, library, flights, homeassistant, location, media, memory, reminders, terminal, schedules, screen, shifts, spreadsheets, watches, weather
from . import carpin, presence, views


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
    "add_event": (events.add_event,
                  "Put an event on the calendar: appointments, birthdays, bills, anything with a date, once or repeating.",
                  _schema({"title": STR,
                           "date": {**STR, "description": "First date YYYY-MM-DD"},
                           "time": {**STR, "description": "Start HH:MM 24-hour; '' for all day"},
                           "end_time": {**STR, "description": "End HH:MM; '' if none"},
                           "repeat": {"type": "string", "enum": list(events.REPEATS)},
                           "extra_shift": {**BOOL, "description": "A work shift outside the normal schedule"}},
                          ["title", "date"]), False),
    "list_events": (events.list_events,
                    "Read the calendar, including work shifts. Use for 'what's on', 'when do I work next', "
                    "'am I off Friday'.",
                    _schema({"start_date": {**STR, "description": "YYYY-MM-DD; '' = today"},
                             "days": {**INT, "description": "How many days (default 14, max 92)"}}), False),
    "remove_event": (events.remove_event, "Remove an event or a work shift from the calendar.",
                     _schema({"text": {**STR, "description": "Words from the title, or 'work'"},
                              "date": {**STR, "description": "YYYY-MM-DD to remove just that day; '' removes all of it"}},
                             ["text"]), False),
    "set_work_schedule": (events.set_work_schedule,
                          "Set the repeating work schedule from the days worked in one 14-day stretch. Ask the user "
                          "for the actual dates; never guess which days a work rotation falls on.",
                          _schema({"work_dates": {"type": "array", "items": STR, "description": "YYYY-MM-DD"},
                                   "start_time": {**STR, "description": "HH:MM 24-hour"},
                                   "end_time": {**STR, "description": "HH:MM 24-hour"}},
                                  ["work_dates"]), False),
    "log_shift": (shifts.log_shift,
                  "Record what happened on a work day: clock-in and/or clock-out times, sick hours, holiday pay, "
                  "or off. This is the only way a shift change is saved.",
                  _schema({"date": {**STR, "description": "YYYY-MM-DD the shift started"},
                           "clock_in": {**STR, "description": "HH:MM 24-hour; '' if not given"},
                           "clock_out": {**STR, "description": "HH:MM 24-hour; '' if not given"},
                           "sick_hours": NUM, "holiday": BOOL,
                           "off": {**BOOL, "description": "Did not work and not paid"}}, ["date"]), False),
    "clear_shift": (shifts.clear_shift, "Undo the shift log for one day.",
                    _schema({"date": STR}, ["date"]), False),
    "pay_summary": (shifts.pay_summary,
                    "Hours, overtime, gross, take-home, payday and sick hours left for a pay period, calculated from "
                    "the shift log and schedule. Use for any paycheck question.",
                    _schema({"date": {**STR, "description": "Any day in the period; '' = current"}}), False),
    "set_pay": (shifts.set_pay, "Save or change pay rules (rates, overtime, bonus, deductions, pay period, sick "
                "balance). Give only what changes.",
                _schema({**{k: NUM for k in ("hourly_rate", "overtime_rate", "overtime_after_hours",
                                             "bonus_per_shift", "holiday_hours", "deduction_percent",
                                             "typical_hours_low", "typical_hours_high", "sick_balance")},
                         "period_start": STR, "period_days": INT, "payday_days_after": INT}), False),
    "make_spreadsheet": (spreadsheets.make_spreadsheet,
                         "Create an Excel (.xlsx) file in Documents\\Fenix. First row of each sheet is the header. Cells "
                         "may be text, numbers, '$12.50', 'YYYY-MM-DD' or simple formulas like '=SUM(B2:B9)'.",
                         _schema({"filename": STR,
                                  "sheets": {"type": "array", "items": _schema(
                                      {"name": STR,
                                       "rows": {"type": "array", "items": {"type": "array", "items": STR}},
                                       "chart": {"type": "string", "enum": ["", "bar", "line", "pie"],
                                                 "description": "Chart of the number columns, or ''"}},
                                      ["name", "rows"])}},
                                 ["filename", "sheets"]), True),
    "export_pay": (spreadsheets.export_pay,
                   "Excel timesheet and paycheck estimate for a pay period, built from the shift log with formulas. "
                   "Use this, not make_spreadsheet, for timesheets and pay.",
                   _schema({"date": {**STR, "description": "Any day in the period; '' = current"}}), False),
    "create_artifact": (artifacts.create_artifact,
                        "Build an interactive page (tracker, checklist, calculator, game, planner...) shown beside the "
                        "chat and saved. See the artifact rules in your instructions.",
                        _schema({"title": STR, "html": STR,
                                 "data_json": {**STR, "description": "Starting fenix.data as JSON; '' if none"}},
                                ["title", "html"]), False),
    "update_artifact": (artifacts.update_artifact,
                        "Change an artifact's page (looks or behaviour). Prefer old_text/new_text for small edits.",
                        _schema({"artifact": {**STR, "description": "Id or title; '' = latest"},
                                 "html": STR, "old_text": STR, "new_text": STR}, ["artifact"]), False),
    "read_artifact": (artifacts.read_artifact, "Read an artifact's current data, including what the user did in it.",
                      _schema({"artifact": STR, "include_html": BOOL}), False),
    "set_artifact_data": (artifacts.set_artifact_data,
                          "Change what is in an artifact (add an item, tick a box, fill in values).",
                          _schema({"artifact": STR, "data_json": STR}, ["artifact", "data_json"]), False),
    "show_artifact": (artifacts.show_artifact, "Open a saved artifact, or list them.",
                      _schema({"artifact": STR}), False),
    "log_dash": (dash.log_dash, "Record DoorDash or Uber Eats earnings.",
                 _schema({"app": {"type": "string", "enum": dash.APPS}, "earned": NUM, "date": STR, "to_card": NUM},
                         ["app", "earned"]), False),
    "log_card_payment": (dash.log_card_payment, "Record a one-time payment the user made to their card.",
                         _schema({"amount": NUM, "date": STR}, ["amount"]), False),
    "remove_card_entry": (dash.remove_card_entry, "Undo a mistaken earning or card payment.",
                          _schema({"amount": NUM, "date": STR}), False),
    "card_summary": (dash.card_summary, "Delivery earnings, money sent to the card and what is left on each goal.",
                     _schema({"period": {"type": "string", "enum": ["all", "week", "pay_period"]},
                              "start": STR, "end": STR}), False),
    "set_card_goals": (dash.set_card_goals, "Save the card's minimum, due date, payoff goal or auto-pay share.",
                       _schema({"name": STR, "minimum_due": NUM, "minimum_date": STR, "payoff_goal": NUM,
                                "autopay_app": STR, "autopay_percent": NUM, "card_last4": STR}), False),
    "bank_balances": (bank.bank_balances, "Real balances of the user's linked accounts and cards (read-only).",
                      _schema({}), False),
    "bank_transactions": (bank.bank_transactions,
                          "Search real transactions from linked accounts: payments, deposits, spending by category.",
                          _schema({"search": STR, "days": INT, "category": STR, "account": STR}), False),
    "set_manual_account": (bank.set_manual_account,
                           "Add, or update the balance of, an account that isn't linked to the bank.",
                           _schema({"last4": STR, "balance": NUM, "bank_name": STR, "name": STR, "owed": BOOL},
                                   ["last4", "balance"]), False),
    "remove_manual_account": (bank.remove_manual_account, "Delete a hand-entered account.",
                              _schema({"last4": STR}, ["last4"]), False),
    "set_low_balance_alert": (bank.set_low_balance_alert, "Set the low checking balance alert level.",
                              _schema({"amount": NUM}, ["amount"]), False),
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
    # No Allow box, by the owner's choice: asking by voice or text is the approval (see "Approval" in agent.py).
    "home_control": (homeassistant.home_control,
                     "Control a Home Assistant entity by calling a service: turn_on/turn_off/toggle, brightness and "
                     "colour (light.turn_on with data), set_temperature/set_hvac_mode (climate), open_cover/"
                     "close_cover, lock/unlock, media controls, scenes and scripts (turn_on), vacuum start, TV remote "
                     "buttons and typing (remote.* send_command), Roku search (media_player search), etc.",
                     _schema({"entity_id": {**STR, "description": "e.g. light.kitchen"},
                              "service": {**STR, "description": "e.g. turn_on, turn_off, toggle, set_temperature"},
                              "data_json": {**STR, "description": "Optional JSON service data, e.g. {\"brightness_pct\": 40}; '' if none"}},
                             ["entity_id", "service", "data_json"]), False),
    "car_controls": (carpin.controls,
                     "List the car's controls in Home Assistant (start, cancel start, lock, unlock, flash lights, ...) with their "
                     "entity_ids. They are buttons, not locks. Use it whenever the user wants to do something to the car, then "
                     "press the right one with home_control. The user is asked for their PIN.",
                     _schema({}), False),
    "car_pin_setup": (carpin.setup,
                      "Open the box where the user sets or changes the 4-digit PIN that guards the car's controls. "
                      "Use it when they want to set up or change that PIN. You never see the PIN.",
                      _schema({}), False),
    "home_status": (homeassistant.home_status, "Check the connection to Home Assistant.", _schema({}), False),
    "look_at_screen": (screen.look_at_screen,
                       "Take a screenshot of the monitor the user's mouse is on and look at it. Only when the user "
                       "asks about something on their screen (an error, a window, 'what am I looking at').",
                       _schema({}), False),
    "look_through_camera": (camera.look_through_camera,
                            "Look at one still from the camera, turning it on if it is off. Only when the user asks you to "
                            "look ('open the camera', 'what do you see', 'what am I holding', 'read this').", _schema({}), False),
    "track_object": (camera.track_object,
                     "Put a red box around something in the camera and follow it ('track this phone'). Turns the camera "
                     "on if needed. Only when the user asks to track or follow something.",
                     _schema({"thing": {**STR, "enum": camera.THINGS, "description": "phone = cell phone; my face = face; me = person"}}, ["thing"]), False),
    "track_spot": (camera.track_spot,
                   "Red box that follows anything track_object has no name for (headphones, keys, a ring, a hand). "
                   "First call look_through_camera, then give the box around it in that picture, in pixels.",
                   _schema({"name": STR, "left": INT, "top": INT, "right": INT, "bottom": INT},
                           ["name", "left", "top", "right", "bottom"]), False),
    "stop_tracking": (camera.stop_tracking, "Remove the tracking box.", _schema({}), False),
    "show_view": (views.show_view,
                  "Open or close a panel when the user asks: camera, code editor, terminal, library, calendar, artifacts, "
                  "car (the car's diagnostics dashboard), side_panel (radar, weather, money, reminders), listening (the wake-word microphone) or voice (your spoken "
                  "replies: false for 'mute', 'be quiet from now on'; true for 'you can talk again'). Opening the camera "
                  "this way sends no picture.",
                  _schema({"view": {**STR, "enum": list(views.NAMES)}, "open": {"type": "boolean"}}, ["view", "open"]), False),
    "system_info": (computer.system_info, "Local time, OS, uptime and the size, used and free space of every drive (use this for any disk-space question).", _schema({}), False),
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
    "edit_file": (computer.edit_file, "Change part of an existing file. Prefer this to write_file for edits.",
                  _schema({"path": STR, "old_text": STR, "new_text": STR}, ["path", "old_text", "new_text"]), True),
    "library_list": (library.library_list,
                     "Find files in the user's encrypted library (bills, pay stubs and documents they saved to ask about).",
                     _schema({"search": STR}), False),
    "library_open": (library.library_open, "Read one file from the library.",
                     _schema({"file": {**STR, "description": "Name or id from library_list"}}, ["file"]), True),
    "editor_status": (editor.editor_status,
                      "Which file is open in Fenix's code editor, what is highlighted and what is unsaved.", _schema({}), False),
    "run_command": (computer.run_command,
                    "Run a PowerShell command on the user's Windows PC. Use for anything the other tools can't do "
                    "(installing, deleting, moving files, controlling settings, checking processes). In the desktop app it "
                    "runs in the built-in terminal, in whatever folder that is in.",
                    _schema({"command": STR, "timeout_seconds": INT}, ["command"]), True),
    "switch_brain": (config.set_provider,
                     "Change which model answers the user: 'local' (a free model running on this PC) or 'claude'. Only "
                     "when the user asks, e.g. 'use the local model', 'switch back to Claude'. Applies to their next message.",
                     _schema({"provider": {"type": "string", "enum": ["claude", "local"]}}, ["provider"]), False),
    "terminal_output": (terminal.terminal_output,
                        "Read the latest lines of the built-in terminal, including commands the user typed.",
                        _schema({"lines": INT, "shell": {"type": "string", "enum": list(terminal.SHELLS)}}), False),
}


# Tools whose inputs are guaranteed to match their schema exactly. The API allows at most 20 strict tools,
# so this is reserved for tools that act on the PC or take structured input; simple lookups don't need it.
STRICT = {"run_command", "write_file", "open_item", "set_reminder", "cancel_reminder", "watch_flight", "watch_sky",
          "cancel_watch", "remember", "forget", "media", "set_volume", "track_flight", "airport_schedule",
          "home_control", "get_weather", "flights_nearby", "add_event", "remove_event", "set_work_schedule"}
assert len(STRICT) <= 20, "the Claude API allows at most 20 strict tools"


def tool_definitions() -> list[dict]:
    """Tool definitions in the Claude API format."""
    return [{"name": name, "description": desc, "input_schema": schema, "strict": name in STRICT}
            for name, (_, desc, schema, _) in TOOLS.items()]


def needs_approval(name: str, args: dict) -> bool:
    rule = TOOLS[name][3]
    return bool(rule(args)) if callable(rule) else rule


def run_tool(name: str, args: dict):
    if presence.hidden and name in presence.GUARDED:
        return "Money details and the library are hidden because the user stepped away. They need to press Show first."
    result = TOOLS[name][0](**args)
    return result if isinstance(result, list) else str(result)  # a list is content blocks (a screenshot)
