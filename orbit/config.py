"""Settings read from the .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen3.5:9b")
DB_PATH = ROOT / os.getenv("DB_PATH", "data/orbit.db")
WEB_PORT = int(os.getenv("WEB_PORT", "8000"))
# How many past messages are sent to the model with each request.
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "20"))
