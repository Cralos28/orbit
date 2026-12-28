"""The network on the web page. Every point is something saved in the database."""

import unicodedata
from collections import Counter

from orbit import db
from orbit.context import subject_words

MAX_POINTS = 120
MAX_LINKS = 4  # For each point, on top of those between consecutive conversations.
MAX_LABEL = 60


def build(conn, day):
    """Return the points, and the links between those that have something in common.

    `day` is the day of the news to include. Two points are linked when they share an uncommon word, or when they are conversations that
    followed each other on the same day.
    """
    points = [_point("tasks", task["id"], task["title"]) for task in db.open_tasks(conn)]
    points += [_point("memories", m["id"], m["content"]) for m in db.list_memories(conn)]
    points += [_point("news", item["id"], item["title"]) for item in db.news_of(conn, day)]
    points = points[:MAX_POINTS]
    talks = db.recent_exchanges(conn, MAX_POINTS - len(points))
    first_talk = len(points)
    points += [_point("conversations", talk_id, question) for talk_id, _, question in talks]

    links = {
        (first_talk + n, first_talk + n + 1)
        for n in range(len(talks) - 1)
        if talks[n][1] == talks[n + 1][1]
    }
    return {"points": points, "links": sorted(links | _shared_words(points))}


def _point(kind, item_id, text):
    text = " ".join(text.split())
    label = text if len(text) <= MAX_LABEL else text[: MAX_LABEL - 1] + "…"
    return {"kind": kind, "id": item_id, "label": label}


def _shared_words(points):
    stems = [{_stem(word) for word in subject_words(point["label"])} for point in points]
    uses = Counter(stem for found in stems for stem in found)
    pairs = []
    for a, first in enumerate(stems):
        for b in range(a + 1, len(stems)):
            shared = first & stems[b]
            if shared:
                pairs.append((min(uses[stem] for stem in shared), a, b))
    links, count = set(), Counter()
    for _, a, b in sorted(pairs):  # The least common words first.
        if count[a] < MAX_LINKS and count[b] < MAX_LINKS:
            links.add((a, b))
            count.update((a, b))
    return links


def _stem(word):
    """Return the start of a word without accents, so that "consultas" also matches "consulta"."""
    plain = unicodedata.normalize("NFD", word)
    return "".join(letter for letter in plain if not unicodedata.combining(letter))[:5]
