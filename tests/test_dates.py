from datetime import date

import pytest

from orbit.dates import describe_day, find_day, settle_end

SUNDAY = date(2026, 12, 27)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("hoje", "2026-12-27"),
        ("amanhã", "2026-12-28"),
        ("depois de amanhã", "2026-12-29"),
        ("segunda-feira", "2026-12-28"),
        ("sexta-feira", "2027-01-01"),
        ("sábado", "2027-01-02"),
        ("domingo", "2027-01-03"),
        ("2027-02-15", "2027-02-15"),
        ("dia 27", "2026-12-27"),
        ("dia 26", "2027-01-26"),
        ("15 de abril", "2027-04-15"),
        ("28 de dezembro", "2026-12-28"),
        ("29 de fevereiro", "2028-02-29"),
        ("15 de abril de 2028", "2028-04-15"),
    ],
)
def test_find_day(text, expected):
    assert find_day(text, SUNDAY).isoformat() == expected


@pytest.mark.parametrize("text", ["", "um dia", "2027-02-30", "dia 32", "31 de abril", "31 de abril de 2027"])
def test_unknown_day(text):
    with pytest.raises(ValueError):
        find_day(text, SUNDAY)


def test_day_31_skips_shorter_months():
    assert find_day("dia 31", date(2027, 4, 5)) == date(2027, 5, 31)


def test_describe_day():
    assert describe_day(date(2027, 3, 2)) == "terça-feira, 2 de março de 2027"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Está de férias até dia 10", "Está de férias até 10 de janeiro de 2027"),
        ("Está fora até ao dia 3 de março, em Roma", "Está fora até 3 de março de 2027, em Roma"),
        ("Tem visitas até ao próximo domingo.", "Tem visitas até 3 de janeiro de 2027."),
        ("Toma antibiótico até sexta", "Toma antibiótico até 1 de janeiro de 2027"),
        ("Está em Faro até sexta-feira, 1 de janeiro", "Está em Faro até 1 de janeiro de 2027"),
        ("Está em obras até ao fim do mês", "Está em obras até 31 de dezembro de 2026"),
        ("Não bebe até ao fim do ano", "Não bebe até 31 de dezembro de 2026"),
        ("Está de férias até 10 de janeiro de 2027", "Está de férias até 10 de janeiro de 2027"),
    ],
)
def test_the_end_of_a_fact_becomes_a_full_date(text, expected):
    written, end = settle_end(text, SUNDAY)
    assert written == expected
    assert describe_day(end).partition(", ")[2] in written


@pytest.mark.parametrize(
    "text",
    [
        "Trabalha de segunda até sexta",
        "Está aberto de segunda-feira até sábado",
        "Trabalha até às 18h",
        "Conta até 10",
        "Viveu em Braga até 2019",
        "Gosta até de favas",
        "Está fora até 31 de fevereiro",
    ],
)
def test_facts_without_an_end_stay_as_they_are(text):
    assert settle_end(text, SUNDAY) == (text, None)


def test_the_month_ends_on_its_last_day():
    assert settle_end("até ao fim do mês", date(2028, 2, 5))[1] == date(2028, 2, 29)
