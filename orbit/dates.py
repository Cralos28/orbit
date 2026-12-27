"""Dates in Portuguese. The code works them out, because the model gets them wrong."""

from datetime import date, timedelta

# Fixed lists instead of the system locale, which differs between Windows and Linux.
WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]
MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
NEAR_DAYS = ["hoje", "amanhã", "depois de amanhã"]


def describe_day(day):
    weekday = WEEKDAYS[day.weekday()]
    return f"{weekday}, {day.day} de {MONTHS[day.month - 1]} de {day.year}"


def find_day(text, today):
    """Turn "amanhã", "sexta-feira" or "2027-01-15" into a date, or raise ValueError.

    A weekday is always the next one, never today.
    """
    if text in NEAR_DAYS:
        return today + timedelta(days=NEAR_DAYS.index(text))
    if text in WEEKDAYS:
        return today + timedelta(days=(WEEKDAYS.index(text) - today.weekday() - 1) % 7 + 1)
    return date.fromisoformat(text)
