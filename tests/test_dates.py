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
    ],
)
def test_find_day(text, expected):
    assert find_day(text, SUNDAY).isoformat() == expected


@pytest.mark.parametrize("text", ["", "um dia", "2027-02-30"])
def test_unknown_day(text):
    with pytest.raises(ValueError):
        find_day(text, SUNDAY)


def test_describe_day():
    assert describe_day(date(2027, 3, 2)) == "terça-feira, 2 de março de 2027"
