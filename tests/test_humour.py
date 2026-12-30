from datetime import date

import pytest

from orbit import humour, weather

TODAY = date(2026, 12, 27)


def forecast(code, highest):
    daily = {
        "weather_code": [code], "temperature_2m_min": [-2], "temperature_2m_max": [highest],
        "precipitation_probability_max": [50],
    }
    now = {"weather_code": 0, "temperature_2m": 9}
    return weather._describe({"name": "Braga", "country": "Portugal"}, {"daily": daily, "current": now}, TODAY, TODAY)


@pytest.fixture
def always(monkeypatch):
    monkeypatch.setattr(humour, "_sometimes", lambda options: options)


@pytest.mark.parametrize("code, highest, remarks", [
    (63, 15, humour.RAIN),
    (80, 35, humour.RAIN),
    (0, 21, humour.CLEAR),
    (0, 38, humour.HOT),
    (0, 4, humour.COLD),
    (3, 18, humour.CLOUDY),
    (45, 12, humour.FOG),
    (73, 1, humour.SNOW),
    (65, 15, ()),
    (95, 20, ()),
    (12345, 20, ()),
])
def test_the_remark_fits_the_forecast(code, highest, remarks):
    result = forecast(code, highest)
    assert humour.about_weather([result]) == remarks
    said = humour.remark("Que tempo faz?", {"weather"}, [result], "")
    assert said in remarks if remarks else said == ""


def test_several_forecasts_or_an_error_have_no_remark():
    rain = forecast(63, 15)
    assert humour.about_weather([rain, rain]) == ()
    assert humour.about_weather(["Error: the weather service is not available right now."]) == ()


@pytest.mark.parametrize("question, remarks", [
    ("Estou farto desta chuva", ("As nuvens não aceitam reclamações.", "Os patos têm outra opinião.")),
    ("Hoje está um frio terrível.", humour.COLD),
    ("Hoje dormi muito mal", ("O café terá um dia exigente.",)),
])
def test_a_remark_about_what_the_user_tells(always, question, remarks):
    assert humour.remark(question, set(), [], "") in remarks


@pytest.mark.parametrize("question", [
    "O meu avô morreu ontem e está frio.",
    "Tenho medo do trânsito.",
    "Perdi o emprego numa reunião.",
    "Acabei com o meu namorado.",
    "Acabei de saber uma coisa.",
    "Porque é que está tanto frio?",
    "Gosto de ler.",
    "Está frio, " + "e aconteceu-me uma coisa " * 4,
])
def test_no_jokes_about_serious_or_unknown_things(always, question):
    assert humour.remark(question, set(), [], "") == ""


def test_no_jokes_when_something_else_was_done(always):
    assert humour.remark("Está frio", {"memories"}, ["Memória guardada."], "") == ""
    assert humour.remark("Soma, e vai chover?", {"sums", "weather"}, ["2+2 = 4", forecast(63, 15)], "") == ""
    assert humour.remark("Dói-me tudo, vai chover?", {"weather"}, [forecast(63, 15)], "") == ""


def test_a_recent_remark_does_not_come_again(always):
    recent = "\n".join(humour.SUMS[1:])
    assert humour.remark("Quanto é 2+2?", {"sums"}, ["2+2 = 4"], recent) == humour.SUMS[0]
    assert humour.remark("Quanto é 2+2?", {"sums"}, ["2+2 = 4"], "\n".join(humour.SUMS)) == ""
