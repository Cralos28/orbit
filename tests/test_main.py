import pytest

import main


@pytest.mark.parametrize(
    "answer, expected",
    [("sim", True), (" SIM ", True), ("s", False), ("não", False), ("", False), ("sim, mas", False)],
)
def test_only_a_clear_yes_confirms(monkeypatch, answer, expected):
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    assert main.confirm("Apagar?") is expected


def test_interrupting_the_confirmation_means_no(monkeypatch):
    def interrupt(prompt):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    assert main.confirm("Apagar?") is False
