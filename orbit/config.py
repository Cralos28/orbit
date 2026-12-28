"""Settings read from the .env file."""

import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen3.5:4b")
DB_PATH = ROOT / os.getenv("DB_PATH", "data/orbit.db")
WEB_PORT = int(os.getenv("WEB_PORT", "8000"))
# How Orbit greets the user. May be empty.
USER_NAME = os.getenv("USER_NAME", "").strip()
# When to alert about tasks that have a date but no time.
REMINDER_TIME = datetime.strptime(os.getenv("REMINDER_TIME", "09:00"), "%H:%M").strftime("%H:%M")
# How much text the model can see at once. More needs more memory.
CONTEXT_TOKENS = int(os.getenv("CONTEXT_TOKENS", "8192"))
# Weather questions send the name of the place to open-meteo.com, so they are off by default.
WEATHER_ENABLED = os.getenv("WEATHER_ENABLED", "false").strip().lower() == "true"
# Place to use when the user names none. May be empty.
HOME_PLACE = os.getenv("HOME_PLACE", "").strip()
# Address of SearXNG, see infra/README.md. Without it there is no web search.
SEARXNG_URL = os.getenv("SEARXNG_URL", "").strip().rstrip("/")
# News in the morning summary. Off by default, because it asks a few sites for their articles.
NEWS_ENABLED = os.getenv("NEWS_ENABLED", "false").strip().lower() == "true"
# How many past messages are sent to the model with each request, if they fit.
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "20"))
