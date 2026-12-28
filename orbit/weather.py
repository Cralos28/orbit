"""Weather from Open-Meteo, which needs no account. Only the place and the day leave the house."""

import httpx

from orbit.dates import describe_day

PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = 10
MAX_DAYS = 15
MAX_PLACE = 60

# Weather codes of the World Meteorological Organization.
CONDITIONS = {
    0: "céu limpo",
    1: "céu pouco nublado",
    2: "céu parcialmente nublado",
    3: "céu nublado",
    45: "nevoeiro",
    48: "nevoeiro com geada",
    51: "chuvisco fraco",
    53: "chuvisco",
    55: "chuvisco forte",
    56: "chuvisco gelado",
    57: "chuvisco gelado forte",
    61: "chuva fraca",
    63: "chuva",
    65: "chuva forte",
    66: "chuva gelada",
    67: "chuva gelada forte",
    71: "neve fraca",
    73: "neve",
    75: "neve forte",
    77: "grãos de neve",
    80: "aguaceiros fracos",
    81: "aguaceiros",
    82: "aguaceiros fortes",
    85: "aguaceiros de neve",
    86: "aguaceiros de neve fortes",
    95: "trovoada",
    96: "trovoada com granizo",
    99: "trovoada com granizo forte",
}


class WeatherError(Exception):
    """The forecast could not be found."""


def get_forecast(place, day, today):
    """Return one line in Portuguese with the forecast for a day, and the weather now if today."""
    if not 0 <= (day - today).days <= MAX_DAYS:
        raise WeatherError(f"there are only forecasts from today to {MAX_DAYS} days ahead.")
    # "Lisboa, Portugal" finds nothing. The name goes outside, so it is kept short.
    name = place.split(",")[0].strip()
    if not name or len(name) > MAX_PLACE:
        raise WeatherError("place must be the name of a town.")
    try:
        places = _get(PLACES_URL, name=name, count=1, language="pt").get("results")
        if not places:
            raise WeatherError(f"no place called {name} was found.")
        found = places[0]
        forecast = _get(
            FORECAST_URL,
            latitude=found["latitude"],
            longitude=found["longitude"],
            timezone="auto",
            start_date=day.isoformat(),
            end_date=day.isoformat(),
            current="temperature_2m,weather_code",
            daily="weather_code,temperature_2m_min,temperature_2m_max,"
            "precipitation_probability_max",
        )
        return _describe(found, forecast, day, today)
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        raise WeatherError("the weather service is not available right now.") from None


def _get(url, **params):
    response = httpx.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def _describe(place, forecast, day, today):
    daily = {name: values[0] for name, values in forecast["daily"].items()}
    where = f"{place['name']}, {place['country']}" if place.get("country") else place["name"]
    text = (
        f"{where}, {describe_day(day)}: {_condition(daily['weather_code'])}, "
        f"mínima {round(daily['temperature_2m_min'])} °C, "
        f"máxima {round(daily['temperature_2m_max'])} °C"
    )
    rain = daily.get("precipitation_probability_max")
    if rain is not None:
        text += f", probabilidade de chuva {rain}%"
    if day == today:
        now = forecast["current"]
        text += f". Agora: {_condition(now['weather_code'])}, {round(now['temperature_2m'])} °C"
    return text + "."


def _condition(code):
    return CONDITIONS.get(code, "tempo incerto")
