import pytest

from orbit import agenda, config, db, home, humour, meaning, news, search, status, voice, weather


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "orbit.db")
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def no_network_or_personal_settings(monkeypatch, tmp_path):
    def refuse(*args, **params):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(weather, "_get", refuse)
    monkeypatch.setattr(agenda, "_get", refuse)
    monkeypatch.setattr(agenda, "_kept", None)
    monkeypatch.setattr(config, "CALENDAR_URL", "")
    monkeypatch.setattr(search, "_request", refuse)
    monkeypatch.setattr(news, "_get", refuse)
    monkeypatch.setattr(meaning, "_request", refuse)
    monkeypatch.setattr(voice, "_listener", refuse)
    monkeypatch.setattr(voice, "_speaker", refuse)
    monkeypatch.setattr(status, "_nvidia", lambda: None)
    monkeypatch.setattr(config, "VOICE_DIR", tmp_path / "voice")
    monkeypatch.setattr(config, "VOICE", "x")
    monkeypatch.setattr(humour, "_sometimes", lambda options: ())
    monkeypatch.setattr(config, "SEARCH_MODEL", "")
    monkeypatch.setattr(config, "NEWS_ENABLED", False)
    monkeypatch.setattr(config, "USER_NAME", "")
    monkeypatch.setattr(config, "SEARXNG_URL", "")
    monkeypatch.setattr(config, "WEATHER_ENABLED", False)
    monkeypatch.setattr(config, "ASSIST_TOKEN", "")
    monkeypatch.setattr(home, "_request", refuse)
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "")
    monkeypatch.setattr(config, "HOME_DEVICES", {})
    monkeypatch.setattr(home, "SETTLE", 0)
    monkeypatch.setattr(config, "HOME_FILE", tmp_path / "home.json")
    monkeypatch.setattr(config, "HOME_PLACE", "")
