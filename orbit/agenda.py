"""The user's calendar, read from its private link. Orbit can read it but never change it.

Other people write invitations, so only the title, the time and the place are used, and shortened.
"""

import time
from datetime import datetime, timedelta

import httpx
import recurring_ical_events
from icalendar import Calendar

from orbit import config
from orbit.context import stems
from orbit.dates import describe_day

TIMEOUT = 20
MAX_BYTES = 20_000_000
KEEP = 300  # Seconds that the calendar is kept in memory, to answer the next question at once.
MAX_TITLE = 100
MAX_PLACE = 80
MAX_A_DAY = 24  # Repetitions. An invitation that repeats every second would stop Orbit.
DAY = timedelta(days=1)

_kept = None  # The link, when it was read, and the events.


class AgendaError(Exception):
    """The calendar could not be read. The message never has the link, which works as a password."""


def find(first, last, words=""):
    """Return the events between two days, both included, in order. `words` are what to look for."""
    calendar = _read()
    wanted = stems(words or "")
    found = []
    # Wider than asked, because the calendar may use the hours of another country.
    for event in calendar.between(first - DAY, last + 2 * DAY):
        entry = _entry(event)
        if entry is None or entry["start"].date() > last or entry["end"] <= _midnight(first):
            continue
        if not wanted or wanted & stems(f"{entry['title']} {entry['place']}"):
            found.append(entry)
    return sorted(found, key=lambda entry: (entry["start"], entry["title"]))


def describe(event):
    """Return one line in Portuguese with the day, the hours, the title and the place."""
    start, last = event["start"], _last_day(event)
    name = event["title"] + (f" ({event['place']})" if event["place"] else "")
    if start.date() == last:
        return f"{describe_day(last)}, {hours(event)}: {name}"
    if event["all_day"]:
        return f"de {describe_day(start.date())} a {describe_day(last)}: {name}"
    return (
        f"de {describe_day(start.date())}, {start:%H:%M}, a {describe_day(last)}, {event['end']:%H:%M}: {name}"
    )


def hours(event):
    if event["all_day"] or event["start"].date() != _last_day(event):
        return "todo o dia" if event["all_day"] else f"desde as {event['start']:%H:%M}"
    if event["start"] == event["end"]:
        return f"às {event['start']:%H:%M}"
    return f"das {event['start']:%H:%M} às {event['end']:%H:%M}"


def days(first, last, now):
    """Return the days that have events, for the page."""
    events = find(first, last)
    found = []
    for day in (first + n * DAY for n in range((last - first).days + 1)):
        some = [for_page(event, day, now) for event in events if event["start"].date() <= day <= _last_day(event)]
        if some:
            found.append({"day": day.isoformat(), "events": some})
    return found


def for_page(event, day, now):
    """`start` and the title tell which event it is, when Orbit uses it in an answer."""
    return {
        "start": event["start"].isoformat(),
        "when": _when(event, day),
        "title": event["title"],
        "place": event["place"],
        "over": event["end"] <= now,
    }


def _when(event, day):
    """The hour that matters on this day, because an event may take several."""
    if not event["all_day"]:
        if event["start"].date() == day:
            return f"{event['start']:%H:%M}"
        if _last_day(event) == day:
            return f"até {event['end']:%H:%M}"
    return "Todo o dia"


def _last_day(event):
    """An event that ends at midnight does not go on to the next day."""
    return max(event["start"], event["end"] - timedelta(seconds=1)).date()


def _entry(event):
    """Return what is used of an event, in the hours of this computer, or None if it was cancelled."""
    if str(event.get("STATUS", "")).upper() == "CANCELLED":
        return None
    start, end = event.start, event.end
    all_day = not isinstance(start, datetime)
    return {
        "start": _local(start),
        "end": _local(end),
        "all_day": all_day,
        "title": _shorten(event.get("SUMMARY"), MAX_TITLE) or "Ocupado",
        "place": _shorten(event.get("LOCATION"), MAX_PLACE),
    }


def _local(moment):
    if not isinstance(moment, datetime):
        return _midnight(moment)
    return moment.astimezone().replace(tzinfo=None) if moment.tzinfo else moment


def _midnight(day):
    return datetime(day.year, day.month, day.day)


def _shorten(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def readable():
    """Fail with AgendaError if the calendar cannot be read."""
    _read()


def _read():
    global _kept
    link, now = config.CALENDAR_URL, time.monotonic()
    if _kept and _kept[0] == link and now - _kept[1] < KEEP:
        return _kept[2]
    try:
        # One broken event must not hide the others.
        calendar = Calendar.from_ical(_get(link))
        calendar.subcomponents = [part for part in calendar.subcomponents if not _floods(part)]
        events = recurring_ical_events.of(calendar, skip_bad_series=True)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise AgendaError("the calendar cannot be read right now.") from None
    _kept = (link, now, events)
    return events


def _floods(part):
    """Tell whether an event repeats far more often than any real one."""
    rules = part.get("RRULE") or []
    for rule in rules if isinstance(rules, list) else [rules]:
        if {"SECONDLY", "MINUTELY"} & set(rule.get("FREQ", [])):
            return True
        a_day = 1
        for name in ("BYHOUR", "BYMINUTE", "BYSECOND"):
            a_day *= len(rule.get(name, [])) or 1
        if a_day > MAX_A_DAY:
            return True
    return False


def _get(link):
    link = link.replace("webcal://", "https://", 1)
    if not link.startswith("https://"):
        raise ValueError("not a safe address")
    text = b""
    with httpx.stream("GET", link, timeout=TIMEOUT) as response:
        response.raise_for_status()
        for piece in response.iter_bytes():
            text += piece
            if len(text) > MAX_BYTES:
                raise ValueError("too big")
    return text
