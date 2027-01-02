import pytest

from orbit import db, redact, tools


@pytest.mark.parametrize(
    "text, expected",
    [
        ("A palavra-passe do wifi é Gato1234.", "A palavra-passe do wifi é [oculto]."),
        ("a minha password: abc!def", "a minha password: [oculto]"),
        ("o pin do cartão é 4821", "o pin do cartão é [oculto]"),
        ("o código do alarme é 9034#", "o código do alarme é [oculto]"),
        ("o cartão é 4111 1111 1111 1111", "o cartão é [oculto]"),
        ("IBAN PT50 0002 0123 1234 5678 9015 4", "IBAN [oculto]"),
        ("usa ghp_abcdefghijklmnop1234", "usa [oculto]"),
        ("o wifi tem a password Sol2024", "o wifi tem a password [oculto]"),
        ("my password is Sol2024", "my password is [oculto]"),
        ("o pin do cartão é o 4821", "o pin do cartão é o [oculto]"),
        ("o pin é 4 8 2 1", "o pin é [oculto]"),
        ("o meu iban é pt50000201231234567890154", "o meu iban é [oculto]"),
        ("a senha é Sol 2024.", "a senha é [oculto]."),
        ('a senha é "o meu gato Tareco"', "a senha é [oculto]"),
        ("a palavra passe do portal: é Sol2024", "a palavra passe do portal: é [oculto]"),
        ("guarda https://calendar.google.com/calendar/ical/x/private-abc123def/basic.ics", "guarda [oculto]"),
        ("abre http://localhost:8000/#key=abcdef", "abre [oculto]"),
    ],
)
def test_secrets_are_hidden(text, expected):
    assert redact.hide(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "qual é a minha palavra-passe?",
        "a palavra-passe é muito longa",
        "o código da estrada é importante",
        "o meu número é 912 345 678",
        "a encomenda 1234567890123 chegou",
        "nasci em 1985",
        "a password: é muito fácil",
        "o token expira em 30 dias",
        "o código postal é em Braga",
        "vê https://example.com/artigo?id=12",
    ],
)
def test_other_text_stays(text):
    assert redact.hide(text) == text


def test_secrets_are_not_kept(conn):
    db.save_exchange(conn, "o pin é 4821", "O pin: 4821.")
    db.log_action(conn, "web_search", '{"query": "password: abc123"}', "password: abc123")
    kept = str(conn.execute("SELECT content FROM messages").fetchall())
    kept += str(conn.execute("SELECT arguments, result FROM actions").fetchall())
    assert "4821" not in kept and "abc123" not in kept
    assert tools.run(conn, "save_memory", {"content": "O pin é 4821"}, lambda q: True).startswith("Error")
    assert db.list_memories(conn) == []
