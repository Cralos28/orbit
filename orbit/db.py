"""SQLite storage."""

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    due_date TEXT,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    content TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS history_cutoffs (
    message_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def connect(path):
    """Open the database, creating the folder and tables if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def save_exchange(conn, question, answer):
    """Save a question and its answer together, or neither if something fails."""
    with conn:
        conn.executemany(
            "INSERT INTO messages (role, content) VALUES (?, ?)",
            [("user", question), ("assistant", answer)],
        )


def recent_messages(conn, limit):
    """Return the last `limit` messages after the last cutoff, oldest first."""
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE id > "
        "(SELECT COALESCE(MAX(message_id), 0) FROM history_cutoffs) "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [{"role": role, "content": content} for role, content in reversed(rows)]


def create_task(conn, title, due_date=None):
    """Create a task and return its id. `due_date` is an ISO date or None."""
    with conn:
        return conn.execute(
            "INSERT INTO tasks (title, due_date) VALUES (?, ?)", (title, due_date)
        ).lastrowid


def open_tasks(conn):
    """Return unfinished tasks, those due first at the top and undated ones last."""
    rows = conn.execute(
        "SELECT id, title, due_date FROM tasks WHERE completed_at IS NULL "
        "ORDER BY due_date IS NULL, due_date, id"
    )
    return [{"id": i, "title": title, "due_date": due} for i, title, due in rows]


def complete_task(conn, task_id):
    """Mark an open task as done. Return its title, or None if there is no such task."""
    with conn:
        row = conn.execute(
            "SELECT title FROM tasks WHERE id = ? AND completed_at IS NULL", (task_id,)
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE tasks SET completed_at = CURRENT_TIMESTAMP WHERE id = ?", (task_id,)
        )
    return row[0]


def save_memory(conn, content):
    """Save a memory. Saving the same text twice keeps only one."""
    with conn:
        conn.execute("INSERT OR IGNORE INTO memories (content) VALUES (?)", (content,))


def list_memories(conn):
    rows = conn.execute("SELECT id, content FROM memories ORDER BY id")
    return [{"id": i, "content": content} for i, content in rows]


def completed_tasks(conn, limit=5):
    """Return the tasks completed last, most recent first."""
    rows = conn.execute(
        "SELECT id, title, due_date FROM tasks WHERE completed_at IS NOT NULL "
        "ORDER BY completed_at DESC, id DESC LIMIT ?",
        (limit,),
    )
    return [{"id": i, "title": title, "due_date": due} for i, title, due in rows]


def get_task(conn, task_id):
    row = conn.execute(
        "SELECT id, title, due_date FROM tasks WHERE id = ?", (task_id,)
    ).fetchone()
    return dict(zip(("id", "title", "due_date"), row)) if row else None


def reopen_task(conn, task_id):
    with conn:
        conn.execute("UPDATE tasks SET completed_at = NULL WHERE id = ?", (task_id,))


def delete_tasks(conn, ids):
    """Delete all the given tasks, or none if something fails."""
    with conn:
        conn.executemany("DELETE FROM tasks WHERE id = ?", [(i,) for i in ids])


def cut_history(conn):
    """Stop sending the messages saved so far to the model. They stay in the database."""
    with conn:
        _cut_history(conn)


def _cut_history(conn):
    conn.execute(
        "INSERT INTO history_cutoffs SELECT COALESCE(MAX(id), 0) FROM messages"
    )


def delete_memories(conn, ids):
    """Delete the given memories, remove their text from the log and cut the history."""
    with conn:
        for memory in list_memories(conn):
            if memory["id"] not in ids:
                continue
            conn.execute("DELETE FROM memories WHERE id = ?", (memory["id"],))
            # The log holds the text as it is in results, and JSON-escaped in arguments.
            escaped = json.dumps(memory["content"], ensure_ascii=False)[1:-1]
            conn.execute(
                "UPDATE actions SET arguments = replace(arguments, ?, '[apagado]'), "
                "result = replace(result, ?, '[apagado]')",
                (escaped, memory["content"]),
            )
        _cut_history(conn)


def log_action(conn, tool, arguments, result):
    with conn:
        conn.execute(
            "INSERT INTO actions (tool, arguments, result) VALUES (?, ?, ?)",
            (tool, arguments, result),
        )
