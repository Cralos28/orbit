"""What of Orbit is on, off or not answering, for the settings on the page.

The detail never has a token, an address or the link of the calendar, which work as passwords.
"""

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import httpx
from ollama import ResponseError

from orbit import agenda, config, home, search, voice

ON, OFF, DOWN = "on", "off", "down"  # Off was not set up. Down was, and does not work.


def check(ollama):
    """Return each part as {name, state, detail}. They are asked at the same time, as some may be slow."""
    parts = (_search, _house, _calendar, _weather, _news, _voice, _assist)
    with ThreadPoolExecutor(len(parts) + 2) as pool:
        models = pool.submit(_models, ollama)
        found = [pool.submit(part) for part in parts]
        card = pool.submit(_card, ollama)
        parts = [*models.result(), *(part.result() for part in found)]
        return parts + [card.result()] if card.result() else parts


def _part(name, state, detail=""):
    return {"name": name, "state": state, "detail": detail}


def _models(client):
    try:
        installed = {model.model for model in client.list().models}
    except (ConnectionError, ResponseError, httpx.HTTPError):
        return [_part("Ollama", DOWN, "Abre o Ollama.")]
    found = [_part("Ollama", ON), _model("Modelo das respostas", config.MODEL, installed)]
    if config.SEARCH_MODEL:
        found.append(_model("Pesquisa nas conversas", config.SEARCH_MODEL, installed))
    else:
        found.append(_part("Pesquisa nas conversas", OFF, "Só por palavras. Para procurar pelo sentido, põe SEARCH_MODEL no .env."))
    return found


def _model(name, model, installed):
    # Ollama lists a model without a tag as ":latest".
    if installed & {model, f"{model}:latest"}:
        return _part(name, ON, model)
    return _part(name, DOWN, f"Corre: ollama pull {model}")


def _nvidia():
    """Return "name, used MiB, total MiB" of an NVIDIA card, or None without one."""
    program = shutil.which("nvidia-smi")
    if not program:
        return None
    query = "--query-gpu=name,memory.used,memory.total"
    try:
        done = subprocess.run(
            [program, query, "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.splitlines()[0] if done.stdout else None


def _card(ollama):
    line = _nvidia()
    if not line:
        return None
    try:
        name, used, total = (field.strip() for field in line.split(","))
        used, total = (f"{int(size) / 1024:.1f}".replace(".", ",") for size in (used, total))
    except ValueError:
        return None
    detail = f"{name.removeprefix('NVIDIA ')}: {used} de {total} GB ocupados."
    try:
        for model in ollama.ps().models:
            if model.model in (config.MODEL, f"{config.MODEL}:latest") and model.size:
                detail += f" Do modelo, {round(100 * (model.size_vram or 0) / model.size)}% está na placa."
    except (ConnectionError, ResponseError, httpx.HTTPError, AttributeError):
        pass  # The state of Ollama has its own line.
    return _part("Placa gráfica", ON, detail)


def _search():
    name = "Pesquisa na web"
    if not config.SEARXNG_URL:
        return _part(name, OFF, "Põe SEARXNG_URL no .env. Vê infra/README.md.")
    if not search.reachable():
        return _part(name, DOWN, "O SearXNG não responde. Corre python infra/start.py.")
    return _part(name, ON)


def _house():
    name = "Home Assistant"
    if not config.HOME_ASSISTANT_TOKEN:
        return _part(name, OFF, "Põe HOME_ASSISTANT_TOKEN no .env.")
    try:
        home.answers()
    except home.HomeError:
        return _part(name, DOWN, "Não responde ou recusou o token.")
    chosen = len(home.devices())
    return _part(name, ON, f"Aparelhos que o Orbit conhece: {chosen}.")


def _calendar():
    name = "Calendário"
    if not config.CALENDAR_URL:
        return _part(name, OFF, "Põe CALENDAR_URL no .env.")
    try:
        agenda.readable()
    except agenda.AgendaError:
        return _part(name, DOWN, "Não consegui ler o calendário.")
    return _part(name, ON)


def _weather():
    if config.WEATHER_ENABLED:
        return _part("Tempo", ON)
    return _part("Tempo", OFF, "Põe WEATHER_ENABLED=true no .env.")


def _news():
    if config.NEWS_ENABLED:
        return _part("Notícias do dia", ON)
    return _part("Notícias do dia", OFF, "Põe NEWS_ENABLED=true no .env.")


def _voice():
    if voice.available():
        return _part("Voz", ON)
    return _part("Voz", OFF, "Corre python infra/voice.py e reinicia o Orbit.")


def _assist():
    name = "Assist do Home Assistant"
    if config.ASSIST_TOKEN:
        return _part(name, ON, "O Home Assistant pode falar com o Orbit.")
    return _part(name, OFF, "Põe ASSIST_TOKEN no .env.")
