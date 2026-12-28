import pytest

import main
from orbit import db


@pytest.mark.parametrize(
    "answer, expected",
    [("sim", True), (" SIM ", True), ("s", False), ("não", False), ("", False), ("sim, mas", False)],
)
def test_only_a_clear_yes_confirms(monkeypatch, answer, expected):
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    assert main.Terminal().confirm("Apagar?") is expected


def test_interrupting_the_confirmation_means_no(monkeypatch):
    def interrupt(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    assert main.Terminal().confirm("Apagar?") is False


def test_terminal_shows_each_alert_once(conn, capsys):
    db.create_task(conn, "Luz", "2020-01-01")
    shown = set()
    main.show_alerts(conn, shown)
    main.show_alerts(conn, shown)
    assert capsys.readouterr().out.count("Lembrete: Luz") == 1


def test_shows_the_sources_of_a_search(capsys):
    links = [{"title": "Museu", "url": "https://museu.pt/", "site": "museu.pt"}]
    main.Terminal().show_action({"label": "Pesquisa na web", "text": "museu", "links": links})
    assert capsys.readouterr().out == "[Pesquisa na web] museu\n  Museu: https://museu.pt/\n"
