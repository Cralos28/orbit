import sqlite3

import pytest

from orbit import config, db
from orbit.context import build_history, subject_words


def save(conn, *questions):
    for question in questions:
        db.save_exchange(conn, question, "Certo.")


def excerpts(conn, text):
    last = build_history(conn, text, "")[0][-1]
    return last["content"] if last["role"] == "system" else ""


@pytest.fixture(autouse=True)
def short_history(monkeypatch):
    monkeypatch.setattr(config, "HISTORY_LIMIT", 2)


def test_subject_words_leave_out_common_ones():
    assert subject_words("Como se chama a minha chefe, a chefe nova?") == ["chefe", "nova"]
    assert subject_words("O que é que eu te disse?") == []


def test_finds_old_exchange_ignoring_accents_and_endings(conn):
    save(conn, "A consulta em Évora é às dez.", "Gosto de sopa.", "Olá")
    found = excerpts(conn, "Tenho consultas?")
    assert "User: A consulta em Évora é às dez." in found
    assert "Orbit: Certo." in found
    assert "sopa" not in found
    assert "Évora" in excerpts(conn, "evora")


def test_an_answer_brings_its_question(conn):
    db.save_exchange(conn, "Sugere um livro", "Os Maias")
    save(conn, "Olá")
    assert "User: Sugere um livro" in excerpts(conn, "maias")


def test_recent_messages_are_not_repeated(conn):
    save(conn, "Gosto de sopa.")
    assert [m["role"] for m in build_history(conn, "sopa", "")[0]] == ["user", "assistant"]


def test_forgotten_conversations_are_not_found(conn):
    save(conn, "Sou alérgico a amendoim.")
    db.hide_exchanges(conn, [1])
    save(conn, "Olá", "Está sol.")
    assert excerpts(conn, "amendoim") == ""


def test_what_older_versions_hid_stays_hidden(conn):
    save(conn, "Sou alérgico a amendoim.")
    conn.execute("INSERT INTO history_cutoffs VALUES (2)")
    save(conn, "Olá", "Está sol.")
    assert excerpts(conn, "amendoim") == ""
    assert len(db.recent_messages(conn, 10, pause=10)) == 4


@pytest.mark.parametrize("text", ['"', "sopa* OR", "NEAR(sopa", "content:sopa", "'; DROP TABLE"])
def test_search_symbols_are_harmless(conn, text):
    save(conn, "Gosto de sopa.", "Olá")
    build_history(conn, text, "")


def test_old_messages_are_dropped_when_they_do_not_fit(conn, monkeypatch):
    monkeypatch.setattr(config, "HISTORY_LIMIT", 20)
    monkeypatch.setattr(config, "CONTEXT_TOKENS", 3000)
    save(conn, "farol " + "a" * 3000, "b" * 1000, "c")
    history, found = build_history(conn, "o farol", "")
    assert [m["content"][0] for m in history if m["role"] == "user"] == ["b", "c"]
    assert found == [1]
    assert "farol" in history[-1]["content"]
    assert len(history[-1]["content"]) < 1000


def test_old_databases_get_the_index(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(db.SCHEMA)
    old.execute("INSERT INTO messages (role, content) VALUES ('user', 'O farol'), ('assistant', 'x')")
    old.commit()
    old.close()
    for _ in range(2):
        conn = db.connect(path)
        assert len(db.search_words(conn, ["farol"], 3, skip=0)) == 1
        conn.close()


def test_a_new_conversation_starts_after_a_pause(conn, monkeypatch):
    monkeypatch.setattr(config, "HISTORY_LIMIT", 20)
    save(conn, "Gosto de sopa.", "O farol é alto.")
    ago(conn, 1, 60)
    ago(conn, 3, 9)
    assert questions(conn, "Olá") == ["O farol é alto."]
    save(conn, "Está sol.")
    assert questions(conn, "Olá") == ["O farol é alto.", "Está sol."]
    ago(conn, 3, 40)
    ago(conn, 5, 11)
    assert questions(conn, "Olá") == []
    # What was said before can still be found.
    assert "User: O farol é alto." in excerpts(conn, "farol")


def test_a_new_conversation_counts_its_own_messages(conn, monkeypatch):
    monkeypatch.setattr(config, "HISTORY_LIMIT", 4)
    save(conn, "a", "b", "c")
    for exchange in (1, 3, 5):
        ago(conn, exchange, 30)
    save(conn, "d", "e")
    assert questions(conn, "Olá") == ["d", "e"]


def ago(conn, exchange, minutes):
    conn.execute(
        "UPDATE messages SET created_at = datetime('now', ?) WHERE id IN (?, ?)",
        (f"-{minutes} minutes", exchange, exchange + 1),
    )


def questions(conn, text):
    return [m["content"] for m in build_history(conn, text, "")[0] if m["role"] == "user"]
