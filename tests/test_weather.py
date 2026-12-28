from datetime import date, timedelta

import httpx
import pytest

from orbit import weather

TODAY = date(2026, 12, 28)
PLACES = {"results": [{"name": "Braga", "country": "Portugal", "latitude": 41.5, "longitude": -8.4}]}
FORECAST = {
    "current": {"temperature_2m": 9.6, "weather_code": 0},
    "daily": {
        "weather_code": [80],
        "temperature_2m_min": [4.6],
        "temperature_2m_max": [12.2],
        "precipitation_probability_max": [40],
    },
}


@pytest.fixture
def requests(monkeypatch):
    """Fake the service, and record what is sent outside."""
    sent = []

    def get(url, **params):
        sent.append(params)
        return PLACES if url == weather.PLACES_URL else FORECAST

    monkeypatch.setattr(weather, "_get", get)
    return sent


def test_forecast_for_today_has_the_weather_now(requests):
    assert weather.get_forecast("Braga, Portugal", TODAY, TODAY) == (
        "Braga, Portugal, segunda-feira, 28 de dezembro de 2026: aguaceiros fracos, mínima 5 °C, "
        "máxima 12 °C, probabilidade de chuva 40%. Agora: céu limpo, 10 °C."
    )
    assert requests[0]["name"] == "Braga"
    assert requests[1]["start_date"] == requests[1]["end_date"] == "2026-12-28"


def test_forecast_for_another_day_does_not(requests):
    assert "Agora" not in weather.get_forecast("Braga", TODAY + timedelta(days=1), TODAY)


@pytest.mark.parametrize("days", [-1, 16])
def test_days_without_forecast(requests, days):
    with pytest.raises(weather.WeatherError):
        weather.get_forecast("Braga", TODAY + timedelta(days=days), TODAY)
    assert requests == []


@pytest.mark.parametrize("place", ["", " , ", "a" * 61])
def test_long_or_empty_places_are_not_sent(requests, place):
    with pytest.raises(weather.WeatherError):
        weather.get_forecast(place, TODAY, TODAY)
    assert requests == []


@pytest.mark.parametrize(
    "answer, message",
    [
        ({}, "no place called"),
        ({"results": [{}]}, "not available"),
        (httpx.ConnectError("off"), "not available"),
    ],
)
def test_problems_are_explained(monkeypatch, answer, message):
    def get(url, **params):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(weather, "_get", get)
    with pytest.raises(weather.WeatherError, match=message):
        weather.get_forecast("Braga", TODAY, TODAY)
