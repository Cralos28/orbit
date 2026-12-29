import pytest

from orbit import config


@pytest.mark.parametrize(
    "written, used",
    [
        ("http://localhost:11434/", "http://127.0.0.1:11434"),
        ("http://192.168.1.5:11434", "http://192.168.1.5:11434"),
        ("", ""),
    ],
)
def test_addresses_on_this_computer_avoid_the_slow_name(monkeypatch, written, used):
    monkeypatch.setenv("SOME_ADDRESS", written)
    assert config._address("SOME_ADDRESS") == used
