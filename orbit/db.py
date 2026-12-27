"""SQLite storage."""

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
    """Return the last `limit` messages, oldest first."""
    rows = conn.execute(
        "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?", (limit,)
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
    return [row[0] for row in conn.execute("SELECT content FROM memories ORDER BY id")]
