import sqlite3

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
