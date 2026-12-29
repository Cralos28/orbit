import pytest

from orbit import config, db, meaning, news, search, weather


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "orbit.db")
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def no_network_or_personal_settings(monkeypatch):
    def refuse(*args, **params):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(weather, "_get", refuse)
    monkeypatch.setattr(search, "_request", refuse)
    monkeypatch.setattr(news, "_get", refuse)
    monkeypatch.setattr(meaning, "_request", refuse)
    monkeypatch.setattr(config, "SEARCH_MODEL", "")
    monkeypatch.setattr(config, "NEWS_ENABLED", False)
    monkeypatch.setattr(config, "USER_NAME", "")
    monkeypatch.setattr(config, "SEARXNG_URL", "")
    monkeypatch.setattr(config, "WEATHER_ENABLED", False)
    monkeypatch.setattr(config, "HOME_PLACE", "")
