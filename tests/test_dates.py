from datetime import date

import pytest

from orbit.dates import describe_day, find_day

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
