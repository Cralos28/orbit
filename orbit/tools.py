"""Actions the model can ask for. The code validates and runs them."""

import json
from datetime import date

from orbit import db

# Not a real tool: the model picks it when there is nothing left to do.
REPLY = "reply"
NO_TASKS = "There are no open tasks."
# Start of the result of a deletion. In Portuguese because the user sees it as it is.
DELETED = "Apagado: "
DECLINED = "The user answered no to the confirmation. Nothing was deleted."


class ToolError(Exception):
    """A problem the model can read and correct."""


def _required_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"{name} must be non-empty text.")
    return value.strip()


def create_task(conn, title, due_date=None):
    title = _required_text(title, "title")
    if due_date:
        try:
            due = date.fromisoformat(due_date)
        except (TypeError, ValueError):
            raise ToolError("due_date must be a valid date, as YYYY-MM-DD.") from None
        if due < date.today():
            raise ToolError(f"due_date {due} is in the past.")
        due_date = due.isoformat()
    task_id = db.create_task(conn, title, due_date or None)
    return (
        f"Task {task_id} created: {title}. Due date: {due_date or 'none'}. "
        "No time of day was saved and no alert will be sent."
    )


def list_tasks(conn):
    tasks = db.open_tasks(conn)
    if not tasks:
        return NO_TASKS
    return _format_tasks(tasks)


def _format_tasks(tasks):
    return "\n".join(
        f"id {t['id']}: {t['title']}. Due date: {t['due_date'] or 'none'}." for t in tasks
    )


def list_completed(conn):
    """Text for the prompt, so the model can find a task to reopen."""
    return _format_tasks(db.completed_tasks(conn)) or "None."


def complete_task(conn, task_id):
    try:
        task_id = int(task_id)
    except (TypeError, ValueError):
        raise ToolError("task_id must be a number from list_tasks.") from None
    title = db.complete_task(conn, task_id)
    if title is None:
        raise ToolError(f"There is no open task with id {task_id}. Use list_tasks.")
    return f"Task {task_id} completed: {title}."


def save_memory(conn, content):
    content = _required_text(content, "content")
    db.save_memory(conn, content)
    return f"Memory saved: {content}"


def list_memories(conn):
    return (
        "\n".join(f"id {m['id']}: {m['content']}" for m in db.list_memories(conn))
        or "There are no memories."
    )


def reopen_task(conn, task_id):
    task = _pick(db.completed_tasks(conn), [task_id])[0]
    db.reopen_task(conn, task["id"])
    return f"Task {task['id']} is open again: {task['title']}."


def _pick(items, ids):
    """Return the items with these ids, or fail if any of them does not exist."""
    if not isinstance(ids, list) or not ids:
        raise ToolError("ids must be a non-empty list.")
    by_id = {item["id"]: item for item in items}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise ToolError(f"These ids do not exist: {missing}.")
    return [by_id[i] for i in dict.fromkeys(ids)]


def _tasks_to_delete(conn, task_ids):
    tasks = _pick(db.open_tasks(conn) + db.completed_tasks(conn), task_ids)
    return [task["title"] for task in tasks]


def _memories_to_delete(conn, memory_ids):
    return [memory["content"] for memory in _pick(db.list_memories(conn), memory_ids)]


def delete_tasks(conn, task_ids):
    titles = _tasks_to_delete(conn, task_ids)
    db.delete_tasks(conn, task_ids)
    return f"{DELETED}{'; '.join(titles)}."


def delete_memories(conn, memory_ids):
    contents = _memories_to_delete(conn, memory_ids)
    db.delete_memories(conn, memory_ids)
    return f"{DELETED}{'; '.join(contents)}."


def _confirm_delete_tasks(conn, task_ids):
    return _question("Apagar estas tarefas?", _tasks_to_delete(conn, task_ids))


def _confirm_delete_memories(conn, memory_ids):
    return _question("Apagar estas memórias?", _memories_to_delete(conn, memory_ids))


def _question(text, items):
    return "\n".join([text, *(f"  - {item}" for item in items)])


# `confirmation` is None, or a function that writes the question shown to the user.
# The question comes from the database, never from the model.
TOOLS = {
    "create_task": {
        "function": create_task,
        "description": "Create a task for something the user has to do.",
        "parameters": {
            "title": {
                "type": "string",
                "description": "Short title in European Portuguese, without the date.",
            },
            "due_date": {
                "type": ["string", "null"],
                "description": "YYYY-MM-DD, or null if the user gave no date.",
            },
        },
        "required": ["title"],
        "confirmation": None,
    },
    "list_tasks": {
        "function": list_tasks,
        "description": "List the open tasks with their ids and due dates.",
        "parameters": {},
        "required": [],
        "confirmation": None,
    },
    "complete_task": {
        "function": complete_task,
        "description": "Mark one task as done, only when the user says they did it.",
        "parameters": {
            "task_id": {"type": "integer", "description": "Id of the open task."},
        },
        "required": ["task_id"],
        "confirmation": None,
    },
    "save_memory": {
        "function": save_memory,
        "description": "Save a lasting fact about the user, such as an allergy or preference.",
        "parameters": {
            "content": {
                "type": "string",
                "description": "The fact, as a short sentence in European Portuguese.",
            },
        },
        "required": ["content"],
        "confirmation": None,
    },
    "list_memories": {
        "function": list_memories,
        "description": "List everything saved about the user.",
        "parameters": {},
        "required": [],
        "confirmation": None,
    },
    "reopen_task": {
        "function": reopen_task,
        "description": "Undo a completed task, when it was marked as done by mistake.",
        "parameters": {
            "task_id": {"type": "integer", "description": "Id of the completed task."},
        },
        "required": ["task_id"],
        "confirmation": None,
    },
    "delete_tasks": {
        "function": delete_tasks,
        "description": "Delete tasks the user wants removed, cancelled or no longer needs.",
        "parameters": {
            "task_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Ids of all the tasks to delete, in one call.",
            },
        },
        "required": ["task_ids"],
        "confirmation": _confirm_delete_tasks,
    },
    "delete_memories": {
        "function": delete_memories,
        "description": "Forget facts about the user, when the user asks for it.",
        "parameters": {
            "memory_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Ids of all the memories to delete, in one call.",
            },
        },
        "required": ["memory_ids"],
        "confirmation": _confirm_delete_memories,
    },
}


def describe():
    """List the tools for the system prompt."""
    lines = []
    for name, tool in TOOLS.items():
        lines.append(f"- {name}: {tool['description']}")
        for parameter, details in tool["parameters"].items():
            lines.append(f"  - {parameter}: {details['description']}")
    return "\n".join(lines)


def step_schema(conn):
    """JSON schema that makes the model pick one tool, or `reply` when it is done.

    Every parameter is required, so the model has to decide on optional ones (null).
    Only ids that exist can be chosen; tools with nothing to act on are left out.
    """
    open_ids = [task["id"] for task in db.open_tasks(conn)]
    completed_ids = [task["id"] for task in db.completed_tasks(conn)]
    memory_ids = [memory["id"] for memory in db.list_memories(conn)]
    valid_ids = {
        "complete_task": open_ids,
        "reopen_task": completed_ids,
        "delete_tasks": open_ids + completed_ids,
        "delete_memories": memory_ids,
    }
    parameters = {name: tool["parameters"] for name, tool in TOOLS.items()}
    for name, ids in valid_ids.items():
        if not ids:
            del parameters[name]
            continue
        [parameter] = parameters[name]
        schema = {"enum": ids}
        if parameters[name][parameter]["type"] == "array":
            schema = {"type": "array", "items": schema, "minItems": 1}
        parameters[name] = {parameter: schema}
    parameters[REPLY] = {}
    return {
        "anyOf": [
            {
                "type": "object",
                "properties": {
                    "tool": {"const": name},
                    "arguments": {
                        "type": "object",
                        "properties": properties,
                        "required": list(properties),
                        "additionalProperties": False,
                    },
                },
                "required": ["tool", "arguments"],
                "additionalProperties": False,
            }
            for name, properties in parameters.items()
        ]
    }


def run(conn, name, arguments, confirm):
    """Run a tool, log it, and return its result, or an error, as text for the model.

    `confirm` shows a question to the user and returns True only if they accept.
    """
    result = _run(conn, name, arguments, confirm)
    logged = result
    if name == "delete_memories" and result.startswith(DELETED):
        logged = f"{DELETED}[apagado]"  # Do not keep what the user asked to forget.
    db.log_action(conn, name, json.dumps(arguments, ensure_ascii=False), logged)
    return result


def card(conn, name, arguments, result):
    """Describe a finished action for the user, from the database and not from the model.

    Return None when there is nothing to show. Deletions are stated in the answer itself.
    """
    if not succeeded(result):
        return None
    if name == "save_memory":
        text = arguments["content"].strip()
        return {"label": "Memória guardada", "text": text, "due_date": None}
    if name == "create_task":
        task = max(db.open_tasks(conn), key=lambda item: item["id"])
        label = "Tarefa criada"
    elif name in ("complete_task", "reopen_task"):
        task = db.get_task(conn, int(arguments["task_id"]))
        label = "Tarefa concluída" if name == "complete_task" else "Tarefa reaberta"
    else:
        return None
    return {"label": label, "text": task["title"], "due_date": task["due_date"]}


def succeeded(result):
    return result != DECLINED and not result.startswith("Error")


def _run(conn, name, arguments, confirm):
    tool = TOOLS.get(name)
    if tool is None:
        return f"Error: there is no tool called {name}."
    unknown = set(arguments) - set(tool["parameters"])
    missing = set(tool["required"]) - set(arguments)
    if unknown or missing:
        return f"Error: unknown arguments {sorted(unknown)}, missing {sorted(missing)}."
    try:
        if tool["confirmation"]:
            question = tool["confirmation"](conn, **arguments)
            if confirm(question) is not True:
                return DECLINED
        return tool["function"](conn, **arguments)
    except ToolError as error:
        return f"Error: {error}"
