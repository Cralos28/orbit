"""Dates in Portuguese. The code works them out, because the model gets them wrong."""

import re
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
# "dia 15", "15 de abril" or "15 de abril de 2028".
DAY_PATTERN = rf"^(dia [0-9]{{1,2}}|[0-9]{{1,2}} de ({'|'.join(MONTHS)})( de [0-9]{{4}})?)$"


def describe_day(day):
    weekday = WEEKDAYS[day.weekday()]
    return f"{weekday}, {day.day} de {MONTHS[day.month - 1]} de {day.year}"


def find_day(text, today):
    """Turn "amanhã", "sexta-feira", "dia 15" or "15 de abril" into a date, or raise ValueError.

    A weekday is always the next one, never today. Other days are the next ones too, or today.
    YYYY-MM-DD also works.
    """
    if text in NEAR_DAYS:
        return today + timedelta(days=NEAR_DAYS.index(text))
    if text in WEEKDAYS:
        return today + timedelta(days=(WEEKDAYS.index(text) - today.weekday() - 1) % 7 + 1)
    if not re.match(DAY_PATTERN, text):
        return date.fromisoformat(text)
    if text.startswith("dia "):
        return _next(int(text[4:]), today, lambda n: divmod(today.month - 1 + n, 12))
    day, month, *year = text.split(" de ")
    if year:
        return date(int(year[0]), MONTHS.index(month) + 1, int(day))
    return _next(int(day), today, lambda n: (n, MONTHS.index(month)))


def _next(day, today, month_after):
    """Return the first valid date from today on. `month_after(n)` gives (years ahead, month)."""
    for n in range(9):  # 29 February can be eight years away.
        years, month = month_after(n)
        try:
            found = date(today.year + years, month + 1, day)
        except ValueError:
            continue  # That month does not have this day.
        if found >= today:
            return found
    raise ValueError(f"There is no day {day}.")
