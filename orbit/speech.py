"""Prepare text to be spoken: one sentence at a time, and written the way it is read."""

import re

MONTHS = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()
# A full stop also ends "D." and "Dr." or numbers a list, and is inside "19.90", so a new sentence must start after it.
SENTENCE_END = re.compile(
    r"(?<=[.!?…:])(?<!\b[A-Z\d]\.)(?<!\b[DS]r\.)(?<!\b[DS]ra\.)\s+(?=[\w\"“«(*-])|\s*\n\s*"
)


class Sentences:
    """Gives each sentence as soon as it is complete, while the answer is being written."""

    def __init__(self):
        self._rest = ""

    def add(self, piece):
        *ready, self._rest = SENTENCE_END.split(self._rest + piece)
        return _with_words(ready)

    def finish(self):
        ready, self._rest = [self._rest], ""
        return _with_words(ready)


def _with_words(texts):
    return [text.strip() for text in texts if re.search(r"\w", text)]


def speakable(text):
    """Write out what the voice reads badly, and leave out what is only for the eyes."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # [name](address)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(?:[-*•#>]+|\d+[.)])\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_`#|]+", "", text)
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", _date, text)
    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", lambda m: _long_date(m[3], m[2], m[1]), text)
    text = re.sub(r"\b([01]?\d|2[0-3])(?::|h)([0-5]\d)\b(?:\s?h\b)?", _time, text)
    text = re.sub(r"\b([01]?\d|2[0-3])\s?h\b", lambda m: _count(m[1], "hora", "horas"), text)
    text = re.sub(r"(?<=\d)[.\s\u00a0](?=\d{3}\b)", "", text)  # 10 000 and 10.000
    text = re.sub(r"€\s?(\d+(?:[.,]\d+)?)", r"\1 €", text)
    text = re.sub(r"\b(\d+)(?:[.,](\d{1,2}))?\s?(?:€|euros?\b|EUR\b)", _euros, text)
    text = re.sub(r"(?<![\w-])[-−](?=\d)", "menos ", text)
    text = re.sub(r"\b(\d+(?:[.,]\d+)?)\s?(?:°\s?C?|º\s?C)(?!\w)", _degrees, text)
    text = re.sub(r"(?<=\d)\s?km/h\b", " quilómetros por hora", text)
    text = re.sub(r"(?<=\d)\.(?=\d)", ",", text)
    # Emojis and other drawings.
    text = re.sub(r"[^\w\s.,;:!?…%€$+=/&()\"'“”«»ºª°-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _date(match):
    day, month, year = match.groups()
    if not (1 <= int(day) <= 31 and 1 <= int(month) <= 12):
        return match[0]
    return _long_date(day, month, year)


def _long_date(day, month, year):
    if not 1 <= int(month) <= 12:
        return f"{day}-{month}-{year}"
    return f"{int(day)} de {MONTHS[int(month) - 1]}" + (f" de {year}" if year else "")


def _time(match):
    hours, minutes = int(match[1]), int(match[2])
    return f"{hours} e {minutes}" if minutes else _count(hours, "hora", "horas")


def _euros(match):
    euros, cents = match.groups()
    cents = int((cents or "0").ljust(2, "0"))
    if not cents:
        return _count(euros, "euro", "euros")
    if not int(euros):
        return _count(cents, "cêntimo", "cêntimos")
    return f"{_count(euros, 'euro', 'euros')} e {cents}"


def _degrees(match):
    return _count(match[1], "grau", "graus")


def _count(number, one, many):
    # "1 hora" would be read as "um hora".
    word = {"hora": "uma"}.get(one, "um")
    return f"{word} {one}" if str(number) == "1" else f"{number} {many}"
