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
SPANS = ["esta semana", "próxima semana", "fim de semana"]
# "dia 15", "15 de abril" or "15 de abril de 2028".
DAY_PATTERN = rf"^(dia [0-9]{{1,2}}|[0-9]{{1,2}} de ({'|'.join(MONTHS)})( de [0-9]{{4}})?)$"
_WEEKDAY = r"(?:segunda|terça|quarta|quinta|sexta)(?:-feira)?|sábado|domingo"
# "até dia 10", "até ao próximo domingo", "até sexta-feira, 12 de março" or "até ao fim do mês".
# "De segunda até sexta" is a habit, not an end.
_END = re.compile(
    rf"(?<!segunda )(?<!terça )(?<!quarta )(?<!quinta )(?<!sexta )(?<!sábado )(?<!domingo )(?<!-feira )"
    rf"\baté (?:ao? |à )?(?:próxim[ao] )?(?:(?:(?:{_WEEKDAY}),? )?(?:dia )?"
    rf"(?:(?P<date>[0-9]{{1,2}} de (?:{'|'.join(MONTHS)})(?: de [0-9]{{4}})?)"
    rf"|(?<=dia )(?P<day>[0-9]{{1,2}})|(?P<near>amanhã)|(?P<month>fim do mês)|(?P<year>fim do ano))"
    rf"|(?P<weekday>{_WEEKDAY}))\b",
    re.IGNORECASE,
)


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


def find_days(text, today):
    """Turn one of `SPANS`, or a day, into its first and last day, or raise ValueError."""
    if text not in SPANS:
        day = find_day(text, today)
        return day, day
    sunday = today + timedelta(days=6 - today.weekday())
    if text == "esta semana":
        return today, sunday
    if text == "próxima semana":
        return sunday + timedelta(days=1), sunday + timedelta(days=7)
    return max(today, sunday - timedelta(days=1)), sunday


def settle_end(text, today):
    """Write the end of a fact as a full date: "até dia 10" would mean something else next month.

    Return the text and its last day, which is None when the text has no end.
    """
    found = _END.search(text)
    if not found:
        return text, None
    kind, value = found.lastgroup, found[found.lastgroup].lower()
    try:
        if kind == "month":
            end = date(today.year + today.month // 12, today.month % 12 + 1, 1) - timedelta(days=1)
        elif kind == "year":
            end = date(today.year, 12, 31)
        elif kind == "weekday":
            end = find_day(next(day for day in WEEKDAYS if day.startswith(value)), today)
        else:
            end = find_day(f"dia {value}" if kind == "day" else value, today)
    except ValueError:
        return text, None  # "31 de fevereiro".
    written = f"até {end.day} de {MONTHS[end.month - 1]} de {end.year}"
    return text[: found.start()] + written + text[found.end() :], end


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
