"""Settings read from the .env file."""

import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
MAX_DEVICE_NAME = 60



def _address(name, default=""):
    """Read an address. On Windows, connecting to "localhost" took 2 seconds more every time."""
    address = os.getenv(name, default).strip().rstrip("/")
    return address.replace("//localhost", "//127.0.0.1")


def read_devices(path):
    """Read the chosen devices of the house. A mistake in the file is a ValueError, explained to the user."""
    if not path.exists():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as error:
        raise ValueError(f"O ficheiro {path.name} tem um erro, por isso não vejo a casa: {error}") from None
    names = list(found.values()) if isinstance(found, dict) else [None]
    if not all(isinstance(name, str) and 0 < len(name.strip()) <= MAX_DEVICE_NAME for name in names):
        raise ValueError(f"No ficheiro {path.name}, cada dispositivo precisa de um nome curto. Vê o home.example.json.")
    if len({name.strip().lower() for name in names}) < len(names):
        raise ValueError(f"No ficheiro {path.name} há dois dispositivos com o mesmo nome, por isso não vejo a casa.")
    return {device.strip(): name.strip() for device, name in found.items()}


def _devices(path):
    """Read the devices when Orbit starts. With a mistake in the file, it works without them and says why."""
    try:
        return read_devices(path)
    except ValueError as error:
        print(error)
        return {}


def save_devices(devices):
    """Write the chosen devices. They are used at once, and the file is never left half written."""
    global HOME_DEVICES
    unfinished = HOME_FILE.with_suffix(".tmp")
    unfinished.write_text(json.dumps(devices, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    unfinished.replace(HOME_FILE)
    HOME_DEVICES = devices


OLLAMA_HOST = _address("OLLAMA_HOST", "http://127.0.0.1:11434")
MODEL = os.getenv("MODEL", "qwen3.5:4b")
# Small model that finds old conversations by their meaning. If it is empty or not installed, they are
# found by their words.
SEARCH_MODEL = os.getenv("SEARCH_MODEL", "embeddinggemma").strip()
DB_PATH = ROOT / os.getenv("DB_PATH", "data/orbit.db")
WEB_PORT = int(os.getenv("WEB_PORT", "8000"))
# How Orbit greets the user. May be empty.
USER_NAME = os.getenv("USER_NAME", "").strip()
# How much text the model can see at once. More needs more memory.
CONTEXT_TOKENS = int(os.getenv("CONTEXT_TOKENS", "8192"))
# Put the whole model in the graphics card. Much faster, but it leaves little memory for games.
FULL_GPU = os.getenv("FULL_GPU", "true").strip().lower() == "true"
# How long the models stay loaded without being used.
KEEP_LOADED = os.getenv("KEEP_LOADED", "1h").strip()
# Weather questions send the name of the place to open-meteo.com, so they are off by default.
WEATHER_ENABLED = os.getenv("WEATHER_ENABLED", "false").strip().lower() == "true"
# Place to use when the user names none. May be empty.
HOME_PLACE = os.getenv("HOME_PLACE", "").strip()
# Address of SearXNG, see infra/README.md. Without it there is no web search.
SEARXNG_URL = _address("SEARXNG_URL")
# The private link of the calendar, which works as a password. Without it, the calendar is off.
CALENDAR_URL = os.getenv("CALENDAR_URL", "").strip()
# What Home Assistant sends to prove that it may talk to Orbit. Without it, Home Assistant is refused.
ASSIST_TOKEN = os.getenv("ASSIST_TOKEN", "").strip()
# Home Assistant, where Orbit sees and controls the house. Off without the token, which works as a password.
HOME_ASSISTANT_URL = _address("HOME_ASSISTANT_URL", "http://127.0.0.1:8123")
HOME_ASSISTANT_TOKEN = os.getenv("HOME_ASSISTANT_TOKEN", "").strip()
# The only devices that Orbit knows: how Home Assistant calls each one, and how the user does. Chosen on the page.
HOME_FILE = ROOT / "home.json"
HOME_DEVICES = _devices(HOME_FILE)
# News in the morning summary. Off by default, because it asks a few sites for their articles.
NEWS_ENABLED = os.getenv("NEWS_ENABLED", "false").strip().lower() == "true"
# The voice is on if its models are here. `python infra/voice.py` downloads them.
VOICE_DIR = ROOT / os.getenv("VOICE_DIR", "data/voice")
VOICE = os.getenv("VOICE", "pt_PT-miro-high").strip()
VOICE_SPEED = float(os.getenv("VOICE_SPEED", "1"))
VOICE_ROBOT = float(os.getenv("VOICE_ROBOT", "0.35"))  # From 0, a person, to 1, a machine.
# How many past messages are sent to the model with each request, if they fit.
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "20"))
# Minutes without talking after which a new conversation starts. The old one can still be searched.
CONVERSATION_PAUSE = float(os.getenv("CONVERSATION_PAUSE", "10"))
