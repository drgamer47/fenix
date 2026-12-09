"""User settings, loaded from config.json (all optional).

Where settings and logs live:
- installed app: the folder the desktop app passes in FENIX_DATA_DIR (%APPDATA%\\Fenix)
- running from source: the project folder
"""
import json
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):  # bundled backend (PyInstaller): read-only files are unpacked here
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    RESOURCE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = Path(os.environ.get("FENIX_DATA_DIR") or RESOURCE_DIR)
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = DATA_DIR / "config.json"
PROJECT_DIR = RESOURCE_DIR  # kept for older imports

DEFAULTS = {
    # Claude model. claude-sonnet-5-5 ($2/$10 per million tokens) or claude-opus-5-5 ($4/$20, smarter).
    "model": "claude-sonnet-5-5",
    # "imperial" -> F / mph / miles / feet, "metric" -> C / km/h / km / meters
    "units": "imperial",
    # Set to {"lat": 40.7, "lon": -74.0, "name": "Home"} to skip GPS/IP lookup.
    "home_location": None,
    # Local speech recognition model: "tiny.en" (fastest), "base.en", "small.en" (most accurate, slower).
    "whisper_model": "base.en",
    # Fenix's speaking voice (Microsoft neural voice name).
    "tts_voice": "en-GB-RyanNeural",
    "tts_rate": "+12%",  # how fast Fenix talks
    # Extra words that mark a Home Assistant device as the car (the PIN guards these), e.g. ["suv"].
    "car_words": [],
    # Tool names that run without asking first, e.g. ["run_command"]. Leave empty to be asked.
    "auto_approve": [],
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    return cfg


def ensure_file() -> None:
    """Create config.json with the defaults on first run so it's easy to find and edit."""
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
