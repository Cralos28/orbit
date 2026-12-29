"""What the web page says without the model: a greeting, and what Orbit did."""

import json

from orbit import config, db, tools

LOG_ROWS = 50  # How far back to look. Some rows are errors or have nothing to show.


def hello(now):
    """Greet the user, by name if it is in the settings."""
    if 6 <= now.hour < 13:
        words = "Bom dia"
    elif 13 <= now.hour < 20:
        words = "Boa tarde"
    else:
        words = "Boa noite"
    return f"{words}, {config.USER_NAME}." if config.USER_NAME else f"{words}."


def _quote(text):
    return f"“{text}”"


def recent_actions(conn, limit=6):
    """Return the last things Orbit did, newest first, from the log and not from the model."""
    actions = []
    for tool, arguments, result, at in db.logged_actions(conn, LOG_ROWS):
        text = _action(tool, json.loads(arguments), result)
        if text:
            actions.append({"text": text, "at": at})
        if len(actions) == limit:
            break
    return actions


def _action(tool, arguments, result):
    if not tools.succeeded(result):
        return None
    if tool == "delete_memories":
        return "Esqueci o que pediste"
    if tool == "save_memory":
        # The text of a memory deleted later is no longer in the log.
        content = arguments["content"].strip()
        return None if content == "[apagado]" else f"Guardei {_quote(content)}"
    if tool == "calculate":
        return f"Calculei {result}"
    if tool == "get_weather":
        return f"Vi o tempo: {result.partition(',')[0]}"
    if tool == tools.WEB_SEARCH:
        return f"Pesquisei {_quote(arguments['query'])}"
    return None
