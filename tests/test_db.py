import sqlite3
from datetime import datetime

import pytest

from orbit import db


def test_history_survives_reopening(tmp_path):
    path = tmp_path / "new_folder" / "orbit.db"
    conn = db.connect(path)
    db.save_exchange(conn, "Olá", "Olá, Carlos!")
    conn.close()

    conn = db.connect(path)
    assert db.recent_messages(conn, 10) == [
        {"role": "user", "content": "Olá"},
        {"role": "assistant", "content": "Olá, Carlos!"},
    ]
    conn.close()


def test_limit_keeps_latest_messages_in_order(tmp_path):
    conn = db.connect(tmp_path / "orbit.db")
    for n in range(3):
        db.save_exchange(conn, f"q{n}", f"a{n}")
    contents = [m["content"] for m in db.recent_messages(conn, 4)]
    assert contents == ["q1", "a1", "q2", "a2"]
    conn.close()


def test_failed_save_leaves_nothing_behind(tmp_path):
    conn = db.connect(tmp_path / "orbit.db")
    with pytest.raises(sqlite3.IntegrityError):
        db.save_exchange(conn, "question", None)
    assert db.recent_messages(conn, 10) == []
    conn.close()


def test_alerts_come_at_their_time_until_answered(conn):
    db.create_task(conn, "Sem data")
    db.create_task(conn, "Só data", "2026-12-28")
    db.create_task(conn, "Com hora", "2026-12-28", "08:30")
    db.create_task(conn, "Amanhã", "2026-12-29", "08:00")

    def titles(*now):
        alerts = db.due_alerts(conn, datetime(2026, 12, *now), "09:00")
        return [task["title"] for task in alerts]

    assert titles(28, 8, 29) == []
    assert titles(28, 8, 30) == ["Com hora"]
    assert titles(28, 9, 0) == ["Com hora", "Só data"]
    assert titles(30, 0, 0) == ["Com hora", "Só data", "Amanhã"]
    db.dismiss_alert(conn, 3)
    db.complete_task(conn, 2)
    assert titles(30, 0, 0) == ["Amanhã"]
    assert "Com hora" in [task["title"] for task in db.open_tasks(conn)]


def test_old_database_is_updated_without_losing_tasks(tmp_path):
    path = tmp_path / "orbit.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
        "due_date TEXT, completed_at TEXT)"
    )
    old.execute("INSERT INTO tasks (title, due_date) VALUES ('Luz', '2027-01-01')")
    old.execute(
        "CREATE TABLE news (id INTEGER PRIMARY KEY, area TEXT NOT NULL, site TEXT NOT NULL, "
        "title TEXT NOT NULL, summary TEXT NOT NULL, url TEXT NOT NULL UNIQUE, "
        "published TEXT NOT NULL, day TEXT NOT NULL, interesting INTEGER)"
    )
    old.execute("INSERT INTO news VALUES (1, 'A', 'S', 'T', 'R', 'u', '2026-12-27', '2026-12-27', 1)")
    old.commit()
    old.close()
    for _ in range(2):
        conn = db.connect(path)
        assert db.open_tasks(conn) == [
            {"id": 1, "title": "Luz", "due_date": "2027-01-01", "due_time": None}
        ]
        [article] = db.news_of(conn, "2026-12-27")
        assert (article["title"], article["interesting"], article["reason"]) == ("T", True, None)
        conn.close()
