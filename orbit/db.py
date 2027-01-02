"""SQLite storage."""

import json
import sqlite3
from math import ceil
from pathlib import Path

from orbit import redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    content TEXT NOT NULL UNIQUE,
    created TEXT,
    until TEXT
);
CREATE TABLE IF NOT EXISTS hidden_messages (
    message_id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS passing_messages (
    message_id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS unread_messages (
    message_id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS vectors (
    message_id INTEGER PRIMARY KEY,
    model TEXT NOT NULL,
    vector BLOB NOT NULL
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
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    message_id INTEGER NOT NULL UNIQUE,
    calls TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    question TEXT NOT NULL,
    answer TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routines (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    steps TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outside_messages (
    message_id INTEGER PRIMARY KEY
);
"""

# The answers of before that came after a search or the calendar. An action is saved just before its exchange.
MARK_OLD_OUTSIDE = """
INSERT OR IGNORE INTO outside_messages
SELECT m.id FROM messages m WHERE m.role = 'user' AND EXISTS (
    SELECT 1 FROM actions a WHERE a.tool IN ('web_search', 'see_calendar') AND a.created_at <= m.created_at
    AND a.created_at > COALESCE((SELECT MAX(p.created_at) FROM messages p WHERE p.role = 'user' AND p.id < m.id), '')
)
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

# What the model may still see of the conversations. Older versions of Orbit hid everything before a
# cutoff; now only the conversations about a forgotten memory are hidden.
VISIBLE = (
    "messages.id > (SELECT COALESCE(MAX(message_id), 0) FROM history_cutoffs) "
    "AND messages.id NOT IN (SELECT message_id FROM hidden_messages)"
)
# What is worth finding later, see `orbit/passing.py`. The current conversation has the rest too.
LASTING = "messages.id NOT IN (SELECT message_id FROM passing_messages)"
SORTED = 2  # Goes up when the old conversations must be sorted again.
MEMORY_FIELDS = ("id", "content", "created", "until")
NEWS_FIELDS = ("id", "area", "site", "title", "summary", "url", "published", "interesting", "reason")


def connect(path):
    """Open the database, creating the folder and tables if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    unmarked = not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'outside_messages'").fetchone()
    conn.executescript(SCHEMA)
    if unmarked:
        with conn:
            conn.execute(MARK_OLD_OUTSIDE)
    _add_missing_columns(conn)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'messages_search'").fetchone():
        conn.executescript(SEARCH_SCHEMA)
    return conn


def _add_missing_columns(conn):
    """Update databases created before these columns existed."""
    if "reason" not in _columns(conn, "news"):
        conn.execute("ALTER TABLE news ADD COLUMN reason TEXT")
    if "until" not in _columns(conn, "memories"):
        with conn:
            conn.execute("ALTER TABLE memories ADD COLUMN created TEXT")
            conn.execute("ALTER TABLE memories ADD COLUMN until TEXT")
            # The log knows when most of them were saved.
            conn.execute(
                "UPDATE memories SET created = (SELECT MAX(date(created_at, 'localtime')) "
                "FROM actions WHERE tool = 'save_memory' "
                "AND result = 'Memory saved: ' || memories.content)"
            )


def _columns(conn, table):
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def save_exchange(conn, question, answer):
    """Save a question and its answer together, or neither if something fails. Return its id."""
    insert = "INSERT INTO messages (role, content) VALUES (?, ?)"
    with conn:
        exchange = conn.execute(insert, ("user", redact.hide(question))).lastrowid
        conn.execute(insert, ("assistant", redact.hide(answer)))
    return exchange


def _conversation_start(conn, pause):
    """Return the id of the first message after the last pause of more than `pause` minutes.

    If the pause is still going on, it is an id that no message has yet.
    """
    return conn.execute(
        "SELECT COALESCE(MAX(id), 0) FROM ("
        "SELECT id, unixepoch(created_at) - LAG(unixepoch(created_at)) OVER (ORDER BY id) AS silence FROM ("
        "SELECT id, created_at FROM messages "
        "UNION ALL SELECT MAX(id) + 1, CURRENT_TIMESTAMP FROM messages HAVING COUNT(*))) "
        "WHERE silence > ? * 60",
        (pause,),
    ).fetchone()[0]


def recent_messages(conn, limit, pause):
    """Return the last visible messages of the current conversation, oldest first: `limit` at most, and
    more than half of it. After `pause` minutes without talking there are none.

    The oldest leave in blocks. If one left with each message, the start of the conversation would
    always be different, and the model would have to read all of it again.
    """
    current = f"{VISIBLE} AND messages.id >= {_conversation_start(conn, pause)}"
    total = conn.execute(f"SELECT COUNT(*) FROM messages WHERE {current}").fetchone()[0]
    block = max(2, limit // 4 * 2)  # Even, so that a question stays with its answer.
    if total > limit:
        limit = max(0, total - ceil((total - limit) / block) * block)
    rows = conn.execute(
        f"SELECT role, content FROM messages WHERE {current} ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [{"role": role, "content": content} for role, content in reversed(rows)]


def search_words(conn, words, limit, skip):
    """Return the ids of the exchanges that best match any of the words, best first.

    The `skip` newest messages are left out, because the model already sees them.
    """
    if not words:
        return []
    # Match the start of longer words, so that "consultas" also finds "consulta".
    query = " OR ".join(f'"{word[: max(4, len(word) - 2)]}"*' for word in words)
    rows = conn.execute(
        "SELECT messages.id, role FROM messages_search "
        "JOIN messages ON messages.id = messages_search.rowid "
        f"WHERE messages_search MATCH ? AND {VISIBLE} AND {LASTING} "
        f"AND messages.id NOT IN (SELECT id FROM messages WHERE {VISIBLE} ORDER BY id DESC LIMIT ?) "
        "ORDER BY messages_search.rank LIMIT ?",
        (query, skip, limit * 2),
    )
    # A question and its answer are saved together, so their ids are consecutive.
    return list(dict.fromkeys(i if role == "user" else i - 1 for i, role in rows))[:limit]


def exchanges(conn, ids=None):
    """Return the visible (id, day, question, answer), oldest first: all of them, or only these."""
    chosen = "" if ids is None else f"AND messages.id IN ({', '.join('?' * len(ids))}) "
    return conn.execute(
        "SELECT messages.id, date(messages.created_at, 'localtime'), messages.content, a.content "
        "FROM messages JOIN messages a ON a.id = messages.id + 1 "
        f"WHERE messages.role = 'user' AND {VISIBLE} {chosen}ORDER BY messages.id",
        ids or [],
    ).fetchall()


def hide_exchanges(conn, ids):
    """Stop using these exchanges, for ever. Their text stays in the database."""
    with conn:
        _hide_exchanges(conn, ids)


def _hide_exchanges(conn, ids):
    messages = [(message,) for i in ids for message in (i, i + 1)]
    conn.executemany("INSERT OR IGNORE INTO hidden_messages VALUES (?)", messages)
    conn.executemany("DELETE FROM vectors WHERE message_id = ?", [(i,) for i in ids])
    conn.executemany("DELETE FROM reports WHERE message_id = ?", [(i,) for i in ids])


def mark_outside(conn, exchange):
    """Remember that this answer was written after reading what strangers wrote."""
    with conn:
        conn.execute("INSERT OR IGNORE INTO outside_messages VALUES (?)", (exchange,))


def outside(conn):
    return {message for message, in conn.execute("SELECT message_id FROM outside_messages")}


def mark_passing(conn, ids):
    """Leave these exchanges out of the search and of the page. The current conversation keeps them."""
    with conn:
        _mark_passing(conn, ids)


def _mark_passing(conn, ids):
    messages = [(message,) for i in ids for message in (i, i + 1)]
    conn.executemany("INSERT OR IGNORE INTO passing_messages VALUES (?)", messages)


def is_unsorted(conn):
    """Tell whether the old conversations were not yet sorted into passing and lasting."""
    return conn.execute("PRAGMA user_version").fetchone()[0] < SORTED


def finish_sorting(conn, ids):
    """Mark the old exchanges that are passing. The others will be read once, to look for facts about the user.

    The vectors are made again, which finds the repeated questions.
    """
    with conn:
        _mark_passing(conn, ids)
        conn.execute("DELETE FROM vectors")
        conn.execute(
            f"INSERT OR IGNORE INTO unread_messages SELECT id FROM messages WHERE role = 'user' AND {VISIBLE} AND {LASTING}"
        )
        conn.execute(f"PRAGMA user_version = {SORTED}")


def next_unread(conn, pause):
    """Return the (id, message, exchange before it or None) of the oldest exchange still to be read, or None."""
    row = conn.execute(
        "SELECT messages.id, content, unixepoch(created_at) FROM messages JOIN unread_messages ON message_id = messages.id "
        f"WHERE {VISIBLE} ORDER BY messages.id LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    exchange, text, seconds = row
    before = conn.execute(
        f"SELECT content FROM messages WHERE id IN (?, ?) AND {VISIBLE} AND unixepoch(created_at) >= ? ORDER BY id",
        (exchange - 2, exchange - 1, seconds - pause * 60),
    ).fetchall()
    return exchange, text, [content for content, in before] if len(before) == 2 else None


def mark_read(conn, exchange):
    with conn:
        conn.execute("DELETE FROM unread_messages WHERE message_id = ?", (exchange,))


def exchanges_with_tools(conn, pause):
    """Return the (id, question, answer, what Orbit had just said, tools that ran) of all the exchanges.

    The log does not say to which exchange an action belongs, but it was saved after the one before.
    """
    rows = conn.execute(
        "SELECT messages.id, messages.content, a.content, messages.created_at, unixepoch(messages.created_at) "
        "FROM messages JOIN messages a ON a.id = messages.id + 1 WHERE messages.role = 'user' ORDER BY messages.id"
    ).fetchall()
    found, before, last, last_time = [], "", "", None
    for exchange, question, answer, day, seconds in rows:
        used = conn.execute("SELECT tool FROM actions WHERE created_at > ? AND created_at <= ?", (last, day))
        if last_time is None or seconds - last_time > pause * 60:
            before = ""
        found.append((exchange, question, answer, before, {tool for tool, in used}))
        before, last, last_time = answer, day, seconds
    return found


def exchanges_without_vector(conn, model, limit):
    """Return the (id, question, answer) not yet prepared for the search by meaning, newest first."""
    return conn.execute(
        "SELECT messages.id, messages.content, a.content "
        "FROM messages JOIN messages a ON a.id = messages.id + 1 "
        f"WHERE messages.role = 'user' AND {VISIBLE} "
        "AND messages.id NOT IN (SELECT message_id FROM vectors WHERE model = ?) "
        "ORDER BY messages.id DESC LIMIT ?",
        (model, limit),
    ).fetchall()


def save_vectors(conn, model, vectors):
    """Save the (exchange id, vector) pairs made by a model."""
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)", [(i, model, v) for i, v in vectors]
        )


def vectors(conn, model, skip, lasting=False):
    """Return the (exchange id, vector) of the visible exchanges, without the `skip` newest messages."""
    wanted = f"{VISIBLE} AND {LASTING}" if lasting else VISIBLE
    return conn.execute(
        "SELECT messages.id, vector FROM vectors JOIN messages ON messages.id = message_id "
        f"WHERE model = ? AND {wanted} "
        f"AND messages.id NOT IN (SELECT id FROM messages WHERE {VISIBLE} ORDER BY id DESC LIMIT ?)",
        (model, skip),
    )


def recent_exchanges(conn, limit):
    """Return the (id, day, question, answer, visible) of the last exchanges worth keeping, oldest first."""
    rows = conn.execute(
        "SELECT messages.id, date(messages.created_at, 'localtime'), messages.content, a.content, "
        f"{VISIBLE} FROM messages JOIN messages a ON a.id = messages.id + 1 "
        f"WHERE messages.role = 'user' AND {LASTING} ORDER BY messages.id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return rows[::-1]


def save_memory(conn, content, until=None):
    """Save a memory and its last day, if it has one. Saving the same text twice keeps only one."""
    with conn:
        conn.execute(
            "INSERT INTO memories (content, created, until) VALUES (?, date('now', 'localtime'), ?) "
            "ON CONFLICT (content) DO UPDATE SET created = excluded.created, until = excluded.until",
            (content, until),
        )


def list_memories(conn):
    """Return the memories that are still true."""
    rows = conn.execute(
        f"SELECT {', '.join(MEMORY_FIELDS)} FROM memories "
        "WHERE until IS NULL OR until >= date('now', 'localtime') ORDER BY id"
    )
    return [dict(zip(MEMORY_FIELDS, row)) for row in rows]


def refuse_memory(conn, content):
    """Keep a suggestion the user refused, so that it is not made again."""
    with conn:
        conn.execute("INSERT OR IGNORE INTO refused_memories VALUES (?)", (content,))


def refused_memories(conn):
    return [content for content, in conn.execute("SELECT content FROM refused_memories")]


def delete_memories(conn, ids, exchanges=()):
    """Delete the given memories, remove their text from the log and hide the given exchanges."""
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
            conn.execute(
                "UPDATE reports SET calls = replace(calls, ?, '[apagado]'), "
                "question = replace(question, ?, '[apagado]'), answer = replace(answer, ?, '[apagado]')",
                (escaped, memory["content"], memory["content"]),
            )
        _hide_exchanges(conn, exchanges)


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
            (tool, redact.hide(arguments), redact.hide(result)),
        )


def report_exchange(conn, exchange, calls):
    """Keep an answer that the user says is wrong, with the tools that were called. Saying it twice keeps one."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO reports (message_id, calls, question, answer) "
            "SELECT messages.id, ?, messages.content, a.content "
            "FROM messages JOIN messages a ON a.id = messages.id + 1 "
            f"WHERE messages.id = ? AND messages.role = 'user' AND {VISIBLE}",
            (redact.hide(json.dumps(calls, ensure_ascii=False)), exchange),
        )


def reports(conn):
    """Return the wrong answers, newest first."""
    rows = conn.execute(
        "SELECT id, date(created_at, 'localtime'), question, answer, calls FROM reports ORDER BY id DESC"
    )
    fields = ("id", "day", "question", "answer")
    return [{**dict(zip(fields, row)), "calls": json.loads(row[-1])} for row in rows]


def delete_report(conn, report_id):
    with conn:
        conn.execute("DELETE FROM reports WHERE id = ?", (report_id,))


def save_routine(conn, name, steps):
    """Save a routine. One with the same name is replaced."""
    with conn:
        conn.execute("INSERT OR REPLACE INTO routines (name, steps) VALUES (?, ?)", (name, json.dumps(steps)))


def routines(conn):
    rows = conn.execute("SELECT id, name, steps FROM routines ORDER BY name")
    return [{"id": i, "name": name, "steps": json.loads(steps)} for i, name, steps in rows]


def delete_routine(conn, routine_id):
    with conn:
        conn.execute("DELETE FROM routines WHERE id = ?", (routine_id,))
