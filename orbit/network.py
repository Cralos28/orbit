"""The network on the web page. Every point is something saved in the database."""

from collections import Counter

from orbit import db
from orbit.context import stems

MAX_POINTS = 120
MAX_LINKS = 4  # For each point, on top of those between consecutive conversations.
MAX_LABEL = 60
HIDDEN = "Conversa antiga"  # Said before something was forgotten: the page gets no word of it.


def build(conn, day):
    """Return the points, and the links between those that have something in common.

    `day` is the day of the news to include. Two points are linked when they share an uncommon
    word, or when they are conversations that followed each other on the same day. Conversations of no
    use later, such as "olá", have no point.
    """
    points = [_point("memories", m["id"], m["content"]) for m in db.list_memories(conn)]
    points += [_point("news", n["id"], n["title"], n["summary"]) for n in db.news_of(conn, day)]
    points = points[:MAX_POINTS]
    talks = db.recent_exchanges(conn, MAX_POINTS - len(points))
    first_talk = len(points)
    for talk_id, _, question, answer, visible in talks:
        point = _point("conversations", talk_id, question, answer)
        points.append(point if visible else {**point, "label": HIDDEN})

    links = {
        (first_talk + n, first_talk + n + 1)
        for n in range(len(talks) - 1)
        if talks[n][1] == talks[n + 1][1]
    }
    return {"points": points, "links": sorted(links | _shared_words(points))}


def _point(kind, item_id, text, rest=""):
    """Describe something saved. The page draws one spark for each word."""
    words = text.split()
    text = " ".join(words)
    label = text if len(text) <= MAX_LABEL else text[: MAX_LABEL - 1] + "…"
    return {"kind": kind, "id": item_id, "label": label, "words": len(words) + len(rest.split())}


def _shared_words(points):
    subjects = [set() if p["label"] == HIDDEN else stems(p["label"]) for p in points]
    uses = Counter(stem for found in subjects for stem in found)
    pairs = []
    for a, first in enumerate(subjects):
        for b in range(a + 1, len(subjects)):
            shared = first & subjects[b]
            if shared:
                pairs.append((min(uses[stem] for stem in shared), a, b))
    links, count = set(), Counter()
    for _, a, b in sorted(pairs):  # The least common words first.
        if count[a] < MAX_LINKS and count[b] < MAX_LINKS:
            links.add((a, b))
            count.update((a, b))
    return links
