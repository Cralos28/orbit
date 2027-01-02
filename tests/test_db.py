import sqlite3

import pytest

from orbit import db


def test_history_survives_reopening(tmp_path):
    path = tmp_path / "new_folder" / "orbit.db"
    conn = db.connect(path)
    db.save_exchange(conn, "Olá", "Olá, Carlos!")
    conn.close()

    conn = db.connect(path)
    assert db.recent_messages(conn, 10, pause=10) == [
        {"role": "user", "content": "Olá"},
        {"role": "assistant", "content": "Olá, Carlos!"},
    ]
    conn.close()


def test_limit_keeps_latest_messages_in_order(tmp_path):
    conn = db.connect(tmp_path / "orbit.db")
    for n in range(3):
        db.save_exchange(conn, f"q{n}", f"a{n}")
    contents = [m["content"] for m in db.recent_messages(conn, 4, pause=10)]
    assert contents == ["q1", "a1", "q2", "a2"]
    conn.close()


def test_the_conversation_keeps_its_start_for_some_messages(tmp_path):
    conn = db.connect(tmp_path / "orbit.db")
    starts, sizes = [], []
    for n in range(20):
        db.save_exchange(conn, f"q{n}", f"a{n}")
        recent = db.recent_messages(conn, 8, pause=10)
        assert recent[-1]["content"] == f"a{n}"
        starts.append(recent[0]["content"])
        sizes.append(len(recent))
    assert starts[:8] == ["q0", "q0", "q0", "q0", "q2", "q2", "q4", "q4"]
    assert set(sizes[3:]) == {6, 8}
    conn.close()


def test_failed_save_leaves_nothing_behind(tmp_path):
    conn = db.connect(tmp_path / "orbit.db")
    with pytest.raises(sqlite3.IntegrityError):
        db.save_exchange(conn, "question", None)
    assert db.recent_messages(conn, 10, pause=10) == []
    conn.close()


def test_old_memories_get_the_day_they_were_saved(tmp_path):
    path = tmp_path / "orbit.db"
    conn = db.connect(path)
    conn.executescript(
        "DROP TABLE memories; CREATE TABLE memories (id INTEGER PRIMARY KEY, content TEXT NOT NULL UNIQUE);"
        "INSERT INTO memories (content) VALUES ('Tem um gato'), ('Gosta de chá');"
        "INSERT INTO actions (tool, arguments, result, created_at) "
        "VALUES ('save_memory', '{}', 'Memory saved: Tem um gato', '2026-12-05 12:00:00');"
    )
    conn.close()
    for _ in range(2):
        conn = db.connect(path)
        assert [m["created"] for m in db.list_memories(conn)] == ["2026-12-05", None]
        conn.close()


def test_old_database_is_updated_without_losing_news(tmp_path):
    path = tmp_path / "orbit.db"
    old = sqlite3.connect(path)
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
        [article] = db.news_of(conn, "2026-12-27")
        assert (article["title"], article["interesting"], article["reason"]) == ("T", True, None)
        conn.close()


def test_a_wrong_answer_is_kept_once_and_can_be_deleted(conn):
    exchange = db.save_exchange(conn, "apaga a luz", "Está bem.")
    calls = [{"tool": "control_home", "arguments": {"devices": ["sala"]}}]
    db.report_exchange(conn, exchange, calls)
    db.report_exchange(conn, exchange, calls)
    [report] = db.reports(conn)
    assert (report["question"], report["answer"], report["calls"]) == ("apaga a luz", "Está bem.", calls)
    db.delete_report(conn, report["id"])
    assert db.reports(conn) == []


def test_forgetting_a_memory_reaches_the_wrong_answers(conn):
    db.save_memory(conn, "Vive em Braga")
    about = db.save_exchange(conn, "onde vivo?", "Em Braga.")
    other = db.save_exchange(conn, "lembra-te disso", "Guardei: Vive em Braga")
    db.report_exchange(conn, about, [])
    db.report_exchange(conn, other, [{"tool": "save_memory", "arguments": {"content": "Vive em Braga"}}])
    db.delete_memories(conn, [db.list_memories(conn)[0]["id"]], [about])
    [report] = db.reports(conn)
    assert report["answer"] == "Guardei: [apagado]"
    assert report["calls"][0]["arguments"] == {"content": "[apagado]"}
