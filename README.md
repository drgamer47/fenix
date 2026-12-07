# FENIX

A personal assistant for this PC, powered by Claude Sonnet 5.5 (`claude-sonnet-5-5`).
Change `"model"` in `config.json` to `claude-opus-5-5` for the smarter, pricier model.

## Setup (once)

```powershell
cd C:\Users\hull9\fenix
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Credentials: run `ant auth login` (browser sign-in to a Claude Console account), or create an API key at
https://platform.claude.com/settings/keys and set `ANTHROPIC_API_KEY`. API usage is billed separately from a claude.ai plan.

Everything Fenix can do, with example phrases and the version history: [FEATURES.md](FEATURES.md).

## Desktop app (Electron)

Install with `desktop\dist\Fenix-Setup-<version>.exe` (copy it to any of your PCs). Fenix then runs from the
Start menu/desktop, lives in the system tray (closing the window hides it), and **Ctrl+Alt+Space** brings
it up from any app. On a new PC the setup screen asks for your Claude API key (and optional AeroDataBox key);
keys are encrypted with your Windows account. Settings and the log are in `%APPDATA%\Fenix`.

Rebuild after code changes:

```powershell
.\.venv\Scripts\pyinstaller.exe fenix-backend.spec --noconfirm   # bundles the Python backend -> dist\fenix-backend
cd desktop; npm run dist                                          # builds desktop\dist\Fenix-Setup-<version>.exe
```

Run the desktop app from source (no build): `cd desktop; npx electron .`

## Run from source (browser window)

Double-click **Fenix** on the desktop (or search "Fenix" in the Start menu). It opens in its own window;
closing the window shuts it down after about 45 seconds.

Terminal version: `.\.venv\Scripts\python.exe fenix.py`

Files: `app.py` (desktop app server, this PC only), `web/index.html` (the window), `agent.py` (the brain),
`fenix_tools/` (abilities). Errors are logged to `fenix.log`.

Try: "what's the weather", "what planes are flying over me", "where is UAL123", "how much disk space do I have",
"find PDFs in my Downloads", "open spotify".

## What it can do

| Tool | Source | Approval |
|---|---|---|
| get_location | Windows Location services, IP lookup as fallback | no |
| get_weather | Open-Meteo (free, no key) | no |
| flights_nearby, track_flight, airport_activity | adsb.lol live ADS-B data (free, no key) | no |
| airport_schedule | AeroDataBox via RapidAPI (free key, set `AERODATABOX_API_KEY`) | no |
| web_search, web_fetch | Claude server tools | no |
| system_info, list_directory, read_file, search_files, open_item | local | no |
| write_file, run_command | local | **yes, every time** |

Settings in `config.json`: `model`, `units` (imperial/metric), `home_location` (fixed lat/lon instead of GPS),
`auto_approve` (tool names that skip the approval prompt; leave empty to be safe).

## Use the tools inside Claude Code instead

```powershell
claude mcp add fenix -- C:\Users\hull9\fenix\.venv\Scripts\python.exe C:\Users\hull9\fenix\mcp_server.py
```

## Voice

Say "Fenix" or "Captain" anywhere in a sentence, or click the mic / press **Ctrl+Space**. Speech is recognized
on this PC with Whisper (`voice.py`; model set by `whisper_model` in `config.json`); speech without a wake word is
discarded. Replies are spoken in Ryan's voice (Microsoft neural voice via edge-tts, which sends the reply text to
Microsoft). Esc or "Fenix, stop" stops speaking.

Home Assistant: set the address and a long-lived access token in the desktop app's setup screen (or `HA_URL` /
`HA_TOKEN` environment variables, or `home_assistant_url` / `home_assistant_token` in config.json when running
from source). Tools: `fenix_tools/homeassistant.py`.

Memory, reminders and flight watches are saved as JSON in the data folder (`memory.json`, `reminders.json`,
`watches.json`).

## Releasing

Add what changed under `### Unreleased` in FEATURES.md, then `.\release.ps1` (`-CheckOnly` previews the notes).

## Roadmap

1. ~~Text agent with location, weather, flights, files, shell~~
2. ~~Voice: push-to-talk, wake words, follow-ups, interrupt~~
3. Screen awareness and mouse/keyboard control
4. ~~Memory~~, ~~reminders~~, ~~flight alerts~~, ~~radar map~~; daily briefing
