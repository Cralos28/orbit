"""Plain messages that the code reads before asking the model.

The hour, the day and an order to one device need no model at all, so they work without Ollama. For a
question about the weather or the calendar, the model only writes the answer. The whole message must be
understood. With one word more, such as a second request, the model chooses as usual.
"""

import re

from orbit import config, home
from orbit.dates import MONTHS, describe_day
from orbit.passing import plain

_MONTH = "|".join(MONTHS)
_WHEN = (
    r"(?P<when>hoje|amanhã|depois de amanhã|agora|neste momento"
    r"|(?:(?:na|no) )?(?:próxim[ao] )?(?:(?:segunda|terça|quarta|quinta|sexta)(?:-feira)?|sábado|domingo)"
    r"|(?:no )?(?:dia [0-9]{1,2}(?! de)|(?:dia )?[0-9]{1,2} de (?:" + _MONTH + r")))"
)
_SPAN = r"(?P<span>esta semana|(?:na )?(?:próxima semana|semana que vem)|(?:no |este )?fim de semana)"
# A capital letter tells a town from other words, as in "em casa".
_PLACE = (
    r"(?:em|no|na) (?P<place>(?-i:(?!Casa\b|Sábado|Domingo|Segunda|Terça|Quarta|Quinta|Sexta)"
    r"[A-ZÀ-Ý][\w'-]+(?: (?:de |da |do |dos |das )?[A-ZÀ-Ý][\w'-]+){0,3}))"
)
_WEATHER = (
    r"(?:(?:que|como) (?:é que )?(?:está|vai estar|estará|vai ser|faz|vai fazer) o tempo"
    r"|que tempo (?:é que )?(?:está|vai estar|estará|faz|vai fazer)"
    r"|qual é a previsão do tempo|previsão do tempo"
    r"|(?:será que )?(?:vai chover|chove|está a chover)"
    r"|(?:será que )?(?:vai estar|está) (?:frio|calor|sol)"
    r"|(?:vou precisar|preciso) de (?:um )?guarda-chuva)(?: para)?"
)
_CALENDAR = (
    r"(?:o que (?:é que )?tenho|que (?:compromissos|eventos) tenho|tenho (?:alguma coisa|algum compromisso|algo)"
    r"|estou (?:livre|ocupado|ocupada)|como (?:está|é) a minha agenda)"
)
_AGENDA = r"(?P<agenda>(?:na|a) (?:minha )?agenda|marcado)"
_END = r"(?: (?:por favor|orbit))?\s*[?.!]*"
# A memory that may say where the user is. Then the model picks the place.
_MAY_SAY_WHERE = re.compile(r"\b(vive|vivo|mora|moro|férias|casa|está em|estou em)\b", re.IGNORECASE)


def _whole(topic, parts, text):
    """Match the topic followed by these parts, in any order, and nothing else."""
    found = re.fullmatch(rf"(?:e )?{topic}(?P<rest>(?: (?:{'|'.join(parts)}))*?){_END}", text, re.IGNORECASE)
    if not found:
        return None
    rest, values = found["rest"], {}
    while rest:
        for part in parts:
            piece = re.match(rf" {part}(?= |$)", rest, re.IGNORECASE)
            if piece:
                # Each kind of part only once: "hoje e amanhã" is for the model.
                if values.keys() & piece.groupdict().keys():
                    return None
                values |= {name: value for name, value in piece.groupdict().items() if value}
                rest = rest[piece.end() :]
                break
        else:
            return None
    return values


def _day(said):
    """Write a day the way the tools expect it."""
    if said is None:
        return None
    day = re.sub(r"^(?:(?:na|no) )?(?:próxim[ao] )?", "", said.lower())
    if day in ("agora", "neste momento"):
        return "hoje"
    if day in ("segunda", "terça", "quarta", "quinta", "sexta"):
        return f"{day}-feira"
    return re.sub(r"^dia (?=[0-9]+ de)", "", day)


def lookup(text, memories):
    """Return the (tool, arguments) that answer the message, or None to let the model choose."""
    text = " ".join(text.split())
    found = _whole(_WEATHER, [_WHEN, _PLACE], text)
    if found is not None:
        place = found.get("place")
        if not place and (not config.HOME_PLACE or any(map(_MAY_SAY_WHERE.search, memories))):
            return None
        arguments = {"place": place, "day": _day(found.get("when"))}
        return "get_weather", {name: value for name, value in arguments.items() if value}
    found = _whole(_CALENDAR, [_WHEN, _SPAN, _AGENDA], text)
    if found is None or not found or ("when" in found and "span" in found):
        return None  # "O que tenho?" alone may not be about the calendar.
    if "span" in found:
        span = re.sub(r"^(?:na |no |este )", "", found["span"].lower())
        return "see_calendar", {"when": "próxima semana" if span == "semana que vem" else span}
    when = _day(found.get("when"))
    return "see_calendar", {"when": when} if when else {}


_CALLED = r"(?:(?:hey )?orbit[, ]+)?"
_CLOCK = re.compile(rf"{_CALLED}(?:(?P<hour>que horas sao)(?: agora)?|que dia e hoje|qual e a data de hoje)\s*[?.!]*")
_ORDER = re.compile(
    rf"{_CALLED}(?P<verb>liga|ligar|desliga|desligar|apaga|apagar|acende|acender) (?:(?:o|a|os|as) )?"
    rf"(?P<name>.+?)(?: por favor)?[.!]*"
)
_OFF = ("desliga", "apaga")


def clock(text, now):
    """Return the answer to a question about the hour or the day of today, or None."""
    found = _CLOCK.fullmatch(plain(text))
    if not found:
        return None
    return f"São {now:%H:%M}." if found["hour"] else f"Hoje é {describe_day(now.date())}."


def order(text):
    """Return the (device, action) of an order that names one device exactly, or None."""
    found = _ORDER.fullmatch(plain(text))
    if not found:
        return None
    action = "desligar" if found["verb"].startswith(_OFF) else "ligar"
    return next(((name, action) for name in home.controlled() if plain(name) == found["name"]), None)
