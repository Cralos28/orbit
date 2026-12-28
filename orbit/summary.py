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


def greeting(now, tasks):
    """Greet the user with the tasks of today and the late ones."""
    today = now.date().isoformat()
    late, due = [], []
    for task in tasks:
        if not task["due_date"] or task["due_date"] > today:
            continue
        moment = f"{task['due_date']} {task['due_time'] or '23:59'}"
        (late if moment < f"{now:%Y-%m-%d %H:%M}" else due).append(task)

    sentences = [hello(now)]
    if due:
        sentences.append(f"Hoje ainda tens {_list([_describe(task) for task in due])}.")
    if late:
        sentences.append(f"Em atraso: {_list([_quote(task['title']) for task in late])}.")
    if not due and not late:
        sentences.append("Não tens nada marcado para hoje.")
    return " ".join(sentences)


def _describe(task):
    quoted = _quote(task["title"])
    return f"{quoted} às {task['due_time']}" if task["due_time"] else quoted


def _quote(text):
    return f"“{text}”"


def _list(items):
    if len(items) > 3:
        items = [*items[:3], f"mais {len(items) - 3}"]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} e {items[-1]}"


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
    if tool == "delete_tasks":
        return f"Apaguei {_quote(result.removeprefix(tools.DELETED).rstrip('.'))}"
    if tool == "save_memory":
        # The text of a memory deleted later is no longer in the log.
        content = arguments["content"].strip()
        return None if content == "[apagado]" else f"Guardei {_quote(content)}"
    if tool == "create_task":
        return f"Criei {_quote(arguments['title'].strip())}"
    if tool in ("complete_task", "reopen_task"):
        verb = "Concluí" if tool == "complete_task" else "Reabri"
        return f"{verb} {_quote(result.partition(': ')[2].rstrip('.'))}"
    if tool == "calculate":
        return f"Calculei {result}"
    if tool == "get_weather":
        return f"Vi o tempo: {result.partition(',')[0]}"
    if tool == tools.WEB_SEARCH:
        return f"Pesquisei {_quote(arguments['query'])}"
    return None
