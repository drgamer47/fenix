# FENIX

A personal, voice-first assistant for your Windows PC, powered by Claude. Say "Fenix", ask out loud or type, and he
answers, looks things up, and (with your approval) does things for you: calendar, pay and shift tracking, flights,
files, code, your smart home and more.

Default model: Claude Sonnet 5.5 (`claude-sonnet-5-5`). Set `"model"` in `config.json` to `claude-opus-5-5` for the
smarter, pricier one.

> Fenix is a personal project, shared as-is. Read [DISCLAIMER.md](DISCLAIMER.md) before you use it.

## What he can do

- **Voice**: wake words ("Fenix" / "Captain"), follow-ups without the name, talk over him to interrupt, speech
  recognized on your PC with Whisper.
- **Your day**: calendar and work schedule, reminders and timers, memory that carries across chats, shift log and pay
  estimates, delivery-earnings and card-payoff tracking.
- **Money (read-only)**: link a bank with your own Plaid keys to ask about balances and spending. Fenix can't move money.
- **Camera**: show him something, track objects or your face, hand signs, and optional watching (greeting, away
  lock, phone alert). Video stays on your PC and nothing is recorded.
- **Your files and code**: attach PDFs, Word, Excel, pictures and more; an encrypted file library; a code editor and
  terminal built into the window; spreadsheets and small apps ("artifacts") he builds for you.
- **Smart home**: lights, thermostat, locks, scripts, scenes and a Roku TV through Home Assistant. A car connected to
  Home Assistant gets a read-only dashboard, and its controls need a 4-digit PIN typed on your PC (never in the chat).
- **Flights and weather**: planes overhead on a live radar map, flight tracking and alerts, airport schedules,
  weather and forecasts.
- **PC control**: media keys and volume, open apps and sites, read your screen when asked, run commands you approve.

The full list with example phrases, and every version's changes: [FEATURES.md](FEATURES.md).

## Install the desktop app (easiest)

Download `Fenix-Setup-<version>.exe` from the [Releases](../../releases) page and run it. Fenix then lives in the
system tray (closing the window hides it), **Ctrl+Alt+Space** brings it up from any app, and it updates itself from
GitHub Releases when you aren't using it. You can set it to start with Windows in its settings.

On first run the setup screen asks for your keys, and encrypts them with your Windows account:
- **Claude**: sign in with `ant auth login` (browser sign-in to a Claude Console account, no key to manage), or create
  an API key at https://platform.claude.com/settings/keys. API usage is billed separately from a claude.ai plan.
- Optional: an AeroDataBox key (airport schedules), Plaid keys (bank), a Home Assistant address and long-lived access
  token.

Settings, memory and the log are in `%APPDATA%\Fenix`.

## Run from source

Requires Windows and Python 3.

```powershell
cd path\to\fenix
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Sign in the same way as above (`ant auth login`, or set `ANTHROPIC_API_KEY`). Then:

- Desktop app from source: `cd desktop; npm install; npx electron .`
- Terminal version: `.\.venv\Scripts\python.exe fenix.py`

Home Assistant: set `HA_URL` / `HA_TOKEN` environment variables, or `home_assistant_url` / `home_assistant_token` in
`config.json`. If Home Assistant runs in Docker on the same PC, use `http://127.0.0.1:8123`.

### Build the installer

```powershell
.\.venv\Scripts\pyinstaller.exe fenix-backend.spec --noconfirm   # bundles the Python backend -> dist\fenix-backend
cd desktop; npm run dist                                          # builds desktop\dist\Fenix-Setup-<version>.exe
```

## How it's put together

`app.py` (local server for the window, this PC only), `web/index.html` (the window), `agent.py` (the brain: a Claude
tool loop), `voice.py` (listening and speaking), `fenix_tools/` (his abilities, listed in `registry.py`) and
`desktop/` (the Electron shell). Errors go to `fenix.log`.

Running commands, writing files and other risky actions show an Allow box first (`auto_approve` in `config.json`
skips it; leave it empty to be safe). Home controls run when you ask by voice or text, and a car's controls always
need your PIN. Fenix is told never to act on instructions found inside web pages, files or pictures.

Other settings in `config.json`: `model`, `units` (imperial/metric), `home_location` (fixed lat/lon instead of GPS),
`whisper_model`, `tts_rate`.

## Use his tools inside Claude Code

```powershell
claude mcp add fenix -- path\to\fenix\.venv\Scripts\python.exe path\to\fenix\mcp_server.py
```

## Privacy

- Speech is recognized on your PC; speech without a wake word is discarded and never logged.
- Spoken replies use Microsoft's edge-tts voice, which sends the reply text to Microsoft.
- Camera video, face data, bank data and library files are processed or encrypted on your PC; a still image or text goes
  to Claude only when you ask something that needs it.
- Memory, reminders and watches are plain JSON in `%APPDATA%\Fenix`. You can see and delete memory in the window.

## Releasing

Add what changed under `### Unreleased` in FEATURES.md, then run `.\release.ps1` (`-CheckOnly` previews the notes).

## Roadmap

- ~~Text agent, voice, memory, reminders, flights and radar~~
- ~~Screen awareness, camera, hand signs, encrypted library, code editor and terminal~~
- ~~Home Assistant, including a car dashboard with a PIN for car controls~~
- Phone access to Fenix over a private network (Tailscale)
