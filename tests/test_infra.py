import subprocess

import pytest

from infra import start
from orbit import config


def test_no_services_without_web_search(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("not needed"))
    start.start_services()


def test_starts_the_services(monkeypatch):
    commands = []
    monkeypatch.setattr(config, "SEARXNG_URL", "http://searxng")
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: commands.append(command))
    start.start_services()
    assert commands == [[*start.COMPOSE, "up", "-d"]]


@pytest.mark.parametrize(
    "error", [FileNotFoundError(), subprocess.CalledProcessError(1, "docker")]
)
def test_orbit_starts_even_without_docker(monkeypatch, capsys, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(config, "SEARXNG_URL", "http://searxng")
    monkeypatch.setattr(subprocess, "run", fail)
    start.start_services()
    assert "Docker" in capsys.readouterr().out
