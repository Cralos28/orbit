"""Settings read from the .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")



def _address(name, default=""):
    """Read an address. On Windows, connecting to "localhost" took 2 seconds more every time."""
    address = os.getenv(name, default).strip().rstrip("/")
    return address.replace("//localhost", "//127.0.0.1")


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
