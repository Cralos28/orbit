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
    completed_at TEXT,
    due_time TEXT,
    alert_dismissed_at TEXT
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
CREATE TABLE IF NOT EXISTS news (
    id INTEGER PRIMARY KEY,
    area TEXT NOT NULL,
    site TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    published TEXT NOT NULL,
    day TEXT NOT NULL,
    interesting INTEGER,
    reason TEXT
);
CREATE TABLE IF NOT EXISTS forgotten_topics (
    topic TEXT PRIMARY KEY,
    news_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS refused_memories (
    content TEXT PRIMARY KEY
);
"""

# Index of the words in `messages`, ignoring accents. The trigger keeps it up to date.
SEARCH_SCHEMA = """
BEGIN IMMEDIATE;
CREATE VIRTUAL TABLE IF NOT EXISTS messages_search USING fts5(
    content, content='messages', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS messages_search_insert AFTER INSERT ON messages BEGIN
    INSERT INTO messages_search (rowid, content) VALUES (new.id, new.content);
END;
INSERT INTO messages_search (messages_search) VALUES ('rebuild');
COMMIT;
"""

TASK_FIELDS = ("id", "title", "due_date", "due_time")
NEWS_FIELDS = ("id", "area", "site", "title", "summary", "url", "published", "interesting", "reason")
SELECT_TASKS = f"SELECT {', '.join(TASK_FIELDS)} FROM tasks "


def connect(path):
    """Open the database, creating the folder and tables if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    _add_missing_columns(conn)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'messages_search'").fetchone():
        conn.executescript(SEARCH_SCHEMA)
    return conn


def _add_missing_columns(conn):
    """Update databases created before these columns existed."""
    for table, columns in {"tasks": ("due_time", "alert_dismissed_at"), "news": ("reason",)}.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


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


def search_exchanges(conn, words, limit, skip):
    """Return the (id, day, question, answer) that best match any of the words, oldest first.

    The `skip` newest messages are left out, because the model already sees them. So is all that
    came before the last cutoff: it may name something the user asked to forget.
    """
    if not words:
        return []
    # Match the start of longer words, so that "consultas" also finds "consulta".
    query = " OR ".join(f'"{word[: max(4, len(word) - 2)]}"*' for word in words)
    rows = conn.execute(
        "SELECT messages.id, role FROM messages_search "
        "JOIN messages ON messages.id = messages_search.rowid "
        "WHERE messages_search MATCH ? "
        "AND messages.id > (SELECT COALESCE(MAX(message_id), 0) FROM history_cutoffs) "
        "AND messages.id NOT IN (SELECT id FROM messages ORDER BY id DESC LIMIT ?) "
        "ORDER BY messages_search.rank LIMIT ?",
        (query, skip, limit * 2),
    )
    # A question and its answer are saved together, so their ids are consecutive.
    questions = list(dict.fromkeys(i if role == "user" else i - 1 for i, role in rows))[:limit]
    return [
        conn.execute(
            "SELECT q.id, date(q.created_at, 'localtime'), q.content, a.content "
            "FROM messages q JOIN messages a ON a.id = q.id + 1 WHERE q.id = ?",
            (question,),
        ).fetchone()
        for question in sorted(questions)
    ]


def recent_exchanges(conn, limit):
    """Return the (id, day, question) of the last exchanges after the last cutoff, oldest first."""
    rows = conn.execute(
        "SELECT id, date(created_at, 'localtime'), content FROM messages WHERE role = 'user' "
        "AND id > (SELECT COALESCE(MAX(message_id), 0) FROM history_cutoffs) "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return rows[::-1]


def _tasks(rows):
    return [dict(zip(TASK_FIELDS, row)) for row in rows]


def create_task(conn, title, due_date=None, due_time=None, alert=True):
    """Create a task and return its id. The date is YYYY-MM-DD and the time HH:MM."""
    with conn:
        task_id = conn.execute(
            "INSERT INTO tasks (title, due_date, due_time) VALUES (?, ?, ?)",
            (title, due_date, due_time),
        ).lastrowid
        if not alert:
            _dismiss_alert(conn, task_id)
    return task_id


def due_alerts(conn, now, default_time):
    """Return open tasks whose time has come and whose alert was not dismissed."""
    return _tasks(
        conn.execute(
            SELECT_TASKS + "WHERE completed_at IS NULL AND alert_dismissed_at IS NULL "
            "AND due_date || 'T' || COALESCE(due_time, ?) <= ? "
            "ORDER BY due_date, COALESCE(due_time, ?), id",
            (default_time, now.strftime("%Y-%m-%dT%H:%M"), default_time),
        )
    )


def dismiss_alert(conn, task_id):
    with conn:
        _dismiss_alert(conn, task_id)


def _dismiss_alert(conn, task_id):
    conn.execute(
        "UPDATE tasks SET alert_dismissed_at = CURRENT_TIMESTAMP WHERE id = ?", (task_id,)
    )


def open_tasks(conn):
    """Return unfinished tasks, those due first at the top and undated ones last."""
    return _tasks(
        conn.execute(
            SELECT_TASKS + "WHERE completed_at IS NULL "
            "ORDER BY due_date IS NULL, due_date, due_time, id"
        )
    )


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


def refuse_memory(conn, content):
    """Keep a suggestion the user refused, so that it is not made again."""
    with conn:
        conn.execute("INSERT OR IGNORE INTO refused_memories VALUES (?)", (content,))


def refused_memories(conn):
    return [content for content, in conn.execute("SELECT content FROM refused_memories")]


def completed_tasks(conn, limit=5):
    """Return the tasks completed last, most recent first."""
    return _tasks(
        conn.execute(
            SELECT_TASKS + "WHERE completed_at IS NOT NULL "
            "ORDER BY completed_at DESC, id DESC LIMIT ?",
            (limit,),
        )
    )


def completed_today(conn):
    return _tasks(
        conn.execute(
            SELECT_TASKS + "WHERE date(completed_at, 'localtime') = date('now', 'localtime') "
            "ORDER BY completed_at, id"
        )
    )


def get_task(conn, task_id):
    tasks = _tasks(conn.execute(SELECT_TASKS + "WHERE id = ?", (task_id,)))
    return tasks[0] if tasks else None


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


def save_news(conn, area, article, summary, day):
    """Save an article shown on a day. An address already saved is ignored."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO news (area, site, title, summary, url, published, day, reason) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                area,
                article["site"],
                article["title"],
                summary,
                article["url"],
                article["published"].astimezone().date().isoformat(),
                day,
                article.get("reason"),
            ),
        )


def news_of(conn, day):
    """Return the news shown on a day. `interesting` is None until the user says."""
    rows = conn.execute(
        f"SELECT {', '.join(NEWS_FIELDS)} FROM news WHERE day = ? ORDER BY id", (day,)
    )
    news = [dict(zip(NEWS_FIELDS, row)) for row in rows]
    for item in news:
        if item["interesting"] is not None:
            item["interesting"] = bool(item["interesting"])
    return news


def seen_news(conn):
    """Return the addresses of all the news shown so far."""
    return {url for [url] in conn.execute("SELECT url FROM news")}


def rate_news(conn, news_id, interesting):
    """Save whether the user found an article interesting, or None to take it back."""
    with conn:
        conn.execute("UPDATE news SET interesting = ? WHERE id = ?", (interesting, news_id))


def rated_news(conn):
    """Return the articles the user marked as interesting or not, oldest first."""
    fields = ("id", "area", "site", "title", "day", "interesting")
    rows = conn.execute(
        f"SELECT {', '.join(fields)} FROM news WHERE interesting IS NOT NULL ORDER BY id"
    )
    return [dict(zip(fields, row)) for row in rows]


def forget_topic(conn, topic):
    """Ignore the choices made so far about a topic. Those on later articles count again."""
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO forgotten_topics "
            "SELECT ?, COALESCE(MAX(id), 0) FROM news WHERE interesting IS NOT NULL",
            (topic,),
        )


def forgotten_topics(conn):
    """Return each forgotten topic with the id of the last article to ignore."""
    return dict(conn.execute("SELECT topic, news_id FROM forgotten_topics"))


def log_action(conn, tool, arguments, result):
    with conn:
        conn.execute(
            "INSERT INTO actions (tool, arguments, result) VALUES (?, ?, ?)",
            (tool, arguments, result),
        )


def logged_actions(conn, limit):
    """Return the (tool, arguments, result, local time) logged last, newest first."""
    return conn.execute(
        "SELECT tool, arguments, result, strftime('%Y-%m-%d %H:%M', created_at, 'localtime') "
        "FROM actions ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
