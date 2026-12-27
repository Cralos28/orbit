"""Actions the model can ask for. The code validates and runs them."""

from datetime import date

from orbit import db

# Not a real tool: the model picks it when there is nothing left to do.
REPLY = "reply"
NO_TASKS = "There are no open tasks."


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
    return "\n".join(
        f"id {t['id']}: {t['title']}. Due date: {t['due_date'] or 'none'}." for t in tasks
    )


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
    return "\n".join(db.list_memories(conn)) or "There are no memories."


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
        "requires_confirmation": False,
    },
    "list_tasks": {
        "function": list_tasks,
        "description": "List the open tasks with their ids and due dates.",
        "parameters": {},
        "required": [],
        "requires_confirmation": False,
    },
    "complete_task": {
        "function": complete_task,
        "description": "Mark one task as done, only when the user says they did it.",
        "parameters": {
            "task_id": {"type": "integer", "description": "Id of the open task."},
        },
        "required": ["task_id"],
        "requires_confirmation": False,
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
        "requires_confirmation": False,
    },
    "list_memories": {
        "function": list_memories,
        "description": "List everything saved about the user.",
        "parameters": {},
        "required": [],
        "requires_confirmation": False,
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
    Only ids of open tasks can be completed.
    """
    parameters = {name: tool["parameters"] for name, tool in TOOLS.items()}
    open_ids = [task["id"] for task in db.open_tasks(conn)]
    if open_ids:
        parameters["complete_task"] = {"task_id": {"enum": open_ids}}
    else:
        del parameters["complete_task"]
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


def run(conn, name, arguments):
    """Run a tool and return its result, or an error, as text for the model."""
    tool = TOOLS.get(name)
    if tool is None:
        return f"Error: there is no tool called {name}."
    if tool["requires_confirmation"]:
        # Stage 3 will ask the user here. Until then, refuse.
        return f"Error: {name} needs user confirmation, which is not available yet."

    unknown = set(arguments) - set(tool["parameters"])
    missing = set(tool["required"]) - set(arguments)
    if unknown or missing:
        return f"Error: unknown arguments {sorted(unknown)}, missing {sorted(missing)}."
    try:
        return tool["function"](conn, **arguments)
    except ToolError as error:
        return f"Error: {error}"
