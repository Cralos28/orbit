from datetime import datetime

import pytest

from orbit import config, direct


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Vai chover amanhã em Braga?", ("get_weather", {"place": "Braga", "day": "amanhã"})),
        ("Como vai estar o tempo na sexta no Porto?", ("get_weather", {"place": "Porto", "day": "sexta-feira"})),
        ("Está a chover em Vila Nova de Gaia neste momento?", ("get_weather", {"place": "Vila Nova de Gaia", "day": "hoje"})),
        ("Que tempo faz em Lisboa?", ("get_weather", {"place": "Lisboa"})),
        ("O que tenho amanhã?", ("see_calendar", {"when": "amanhã"})),
        ("O que tenho na agenda na próxima semana?", ("see_calendar", {"when": "próxima semana"})),
        ("Tenho alguma coisa no fim de semana?", ("see_calendar", {"when": "fim de semana"})),
        ("Estou livre no dia 15 de março?", ("see_calendar", {"when": "15 de março"})),
    ],
)
def test_a_plain_question_is_read_by_the_code(text, expected):
    assert direct.lookup(text, []) == expected


@pytest.mark.parametrize(
    "text",
    [
        "O que tenho?",
        "O que tenho de fazer?",
        "Quando é o dentista?",
        "E amanhã?",
        "Vai chover amanhã em Braga? E o que tenho na agenda nesse dia?",
        "Vai chover amanhã em Braga e apaga a luz",
        "Não como carne, diz-me se vai chover amanhã em Braga.",
        "Vai chover em casa?",
        "Vai chover hoje e amanhã em Braga?",
        "Choveu ontem em Braga?",
        "Compara o tempo de amanhã com o de sábado em Viseu.",
        "O que tenho amanhã com o contabilista?",
    ],
)
def test_anything_else_is_left_to_the_model(monkeypatch, text):
    monkeypatch.setattr(config, "HOME_PLACE", "Leiria")
    assert direct.lookup(text, []) is None


def test_the_home_place_is_used_only_if_no_memory_may_say_otherwise(monkeypatch):
    assert direct.lookup("Vai chover amanhã?", []) is None
    monkeypatch.setattr(config, "HOME_PLACE", "Leiria")
    assert direct.lookup("Vai chover amanhã?", []) == ("get_weather", {"day": "amanhã"})
    assert direct.lookup("Vai chover amanhã?", ["Mora em Viseu"]) is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Apaga a luz da sala.", ("Luz da sala", "desligar")),
        ("Hey Orbit, liga o candeeiro por favor", ("Candeeiro", "ligar")),
        ("Desliga a luz", None),
        ("Já desligaste a luz da sala?", None),
        ("Apaga a luz da sala e o candeeiro", None),
        ("Não apagues a luz da sala", None),
        ("Apaga a luz da sala às 10", None),
        ("Liga a porta", None),
    ],
)
def test_an_order_names_one_device_exactly(monkeypatch, text, expected):
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "x")
    devices = {"light.sala": "Luz da sala", "switch.c": "Candeeiro", "lock.porta": "Porta"}
    monkeypatch.setattr(config, "HOME_DEVICES", devices)
    assert direct.order(text) == expected


def test_the_hour_and_the_day_are_told_by_the_code():
    now = datetime(2027, 3, 10, 15, 4)
    assert direct.clock("Que horas são?", now) == "São 15:04."
    assert direct.clock("que dia é hoje", now) == "Hoje é quarta-feira, 10 de março de 2027."
    assert direct.clock("que horas são em Tóquio?", now) is None
