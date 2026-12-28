import pytest

from orbit import config, db, weather


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "orbit.db")
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def no_network_or_personal_settings(monkeypatch):
    def refuse(url, **params):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(weather, "_get", refuse)
    monkeypatch.setattr(config, "WEATHER_ENABLED", False)
    monkeypatch.setattr(config, "HOME_PLACE", "")
