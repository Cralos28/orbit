import httpx
import pytest

from orbit import config, context, db, meaning

# What each made-up vector stands for: cars, pets, sleep.
SUBJECTS = {"mecânico": (1, 0, 0), "oficina": (0.9, 0.1, 0), "gato": (0, 1, 0), "sono": (0, 0, 1)}


@pytest.fixture
def requests(monkeypatch):
    """A made-up model that knows a few words. Returns the texts it was given, by request."""
    seen = []

    def request(texts):
        seen.append(texts)
        return [next((v for word, v in SUBJECTS.items() if word in t), (0, 0, 0)) for t in texts]

    monkeypatch.setattr(meaning, "_request", request)
    monkeypatch.setattr(config, "SEARCH_MODEL", "small")
    return seen


def test_finds_what_was_said_with_other_words(conn, requests):
    for question in ("Fui ao mecânico", "Tenho um gato", "Olá"):
        db.save_exchange(conn, question, "Certo.")
    assert context.search(conn, "O que disse a oficina?", skip=2) == [1]
    assert context.search(conn, "Boa tarde", skip=2) == []
    # Each conversation is prepared only once.
    assert [len(texts) for texts in requests] == [4, 1]


def test_a_long_history_is_prepared_before_the_first_search(conn, requests):
    for n in range(meaning.BATCH * 2 + 1):
        db.save_exchange(conn, "Olá" if n else "Fui ao mecânico", "Certo.")
    assert context.search(conn, "oficina", skip=2) == [1]
    assert max(map(len, requests)) == meaning.BATCH + 1


def test_recent_messages_are_left_out(conn, requests):
    db.save_exchange(conn, "Fui ao mecânico", "Certo.")
    assert context.search(conn, "oficina", skip=2) == []


def test_hidden_conversations_are_not_found_and_lose_their_vector(conn, requests):
    db.save_exchange(conn, "Fui ao mecânico", "Certo.")
    assert context.search(conn, "oficina", skip=0) == [1]
    db.hide_exchanges(conn, [1])
    assert context.search(conn, "oficina", skip=0) == []
    assert conn.execute("SELECT * FROM vectors").fetchall() == []


def test_another_model_prepares_everything_again(conn, requests, monkeypatch):
    db.save_exchange(conn, "Fui ao mecânico", "Certo.")
    context.search(conn, "oficina", skip=0)
    monkeypatch.setattr(config, "SEARCH_MODEL", "other")
    assert context.search(conn, "oficina", skip=0) == [1]
    assert len(requests[1]) == 2


@pytest.mark.parametrize("error", [ConnectionError(), httpx.ReadTimeout("slow"), meaning.ResponseError("?")])
def test_without_the_model_it_searches_by_words(conn, requests, monkeypatch, error):
    def fail(texts):
        raise error

    monkeypatch.setattr(meaning, "_request", fail)
    db.save_exchange(conn, "Fui ao mecânico", "Certo.")
    assert context.search(conn, "oficina", skip=0) == []
    assert context.search(conn, "mecânico", skip=0) == [1]


def test_conversations_about_a_memory_are_found_by_meaning_or_by_words(conn, requests):
    for question in ("Deixei o carro na oficina", "A conta do Zé Tó", "Tenho um gato"):
        db.save_exchange(conn, question, "Certo.")
    assert context.exchanges_about(conn, "Gosta do mecânico Zé") == {1}
    assert context.exchanges_about(conn, "O amigo chama-se Zé Tó") == set()
    assert context.exchanges_about(conn, "Não gosta da conta") == {3}


def test_of_a_repeated_question_only_the_newest_is_found(conn, requests):
    for question in ("Quando abre a oficina?", "Tenho um gato", "A que horas abre a oficina?", "Fui à oficina", "A oficina é boa"):
        db.save_exchange(conn, question, "Certo.")
    assert set(context.search(conn, "mecânico", skip=0)) == {5, 7, 9}
    assert [row[0] for row in db.recent_exchanges(conn, 9)] == [3, 5, 7, 9]
