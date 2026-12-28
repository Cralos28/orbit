"""What the user likes in the news, learned from the articles marked as interesting or not.

Each choice counts for the words of the title and for the site. This is plain counting in code, so
it can be shown to the user, explained, and forgotten one topic at a time.
"""

import math
import re
from collections import Counter
from datetime import date

from orbit import db, news

HALF_LIFE = 45  # Days until a choice counts half, because interests change.
# Words that say nothing about the subject of a title.
COMMON = set(
    "app best big code coming day feature first guide here's launch model release report software "
    "start time tool update version work year "
    "about after all and another any are back been before being but can could did does during ever "
    "every for from get gets had has have her here his how into its just like make makes more most "
    "much need new next not now off one only other our out over own say says she should some still "
    "than that the their them then there these they this those top use uses using very want was way "
    "well were what when where which while who why will with without won would you your".split()
)


def _topics_in(article):
    """Return the topics of an article, as the way they are compared to the way they are shown."""
    topics = {}
    for word in re.findall(r"[^\W\d_][\w+#]*", article["title"]):
        # Two letters only for names such as AI or CI.
        if len(word) < 2 or (len(word) == 2 and not word.isupper()):
            continue
        key = word.lower()
        plural = len(key) > 3 and key.endswith("s") and not key.endswith("ss")
        single = key[:-1] if plural else key
        if key not in COMMON and single not in COMMON:
            topics.setdefault(single, word)
    topics[f"site:{article['site']}"] = article["site"]
    return topics


def _says_nothing(topic, area):
    """Tell whether every article of the area has this topic, such as its only site."""
    if topic.startswith("site:"):
        return len(news.FEEDS.get(area, ())) == 1
    return topic in area.lower().split()


def learn(conn, today):
    """Return the weight and the name of each topic. Above zero, the user likes it."""
    forgotten = db.forgotten_topics(conn)
    liked, disliked, names = Counter(), Counter(), {}
    for article in db.rated_news(conn):
        age = max((today - date.fromisoformat(article["day"])).days, 0)
        counts = liked if article["interesting"] else disliked
        for topic, name in _topics_in(article).items():
            if article["id"] > forgotten.get(topic, 0) and not _says_nothing(topic, article["area"]):
                counts[topic] += 0.5 ** (age / HALF_LIFE)
                names[topic] = name
    # A topic liked as often as disliked says nothing, so its weight is zero.
    weights = {topic: math.log((1 + liked[topic]) / (1 + disliked[topic])) for topic in names}
    return {topic: (weight, names[topic]) for topic, weight in weights.items() if abs(weight) > 0.01}


def topics(conn, today):
    """Return everything that was learned, to show it to the user, the strongest first."""
    learned = sorted(learn(conn, today).items(), key=lambda item: (-abs(item[1][0]), item[0]))
    return [{"topic": topic, "name": name, "liked": weight > 0} for topic, (weight, name) in learned]


def choose(articles, learned):
    """Return the articles in the order to show them, each with the reason, or None.

    The first is the one the user should like the most and the second is the newest, so that new
    subjects still appear.
    """
    found = [_topics_in(article) for article in articles]
    uses = Counter(topic for topics_found in found for topic in topics_found)

    def judge(topics_found):
        # Topics that almost every article has do not help to choose.
        points = {
            topic: learned[topic][0] * math.log((1 + len(articles)) / uses[topic])
            for topic in topics_found
            if topic in learned
        }
        best = max(points, key=points.get, default=None)
        reason = topics_found[best] if best and points[best] > 0 else None
        return sum(points.values()), reason

    judged = [(article, *judge(topics_found)) for article, topics_found in zip(articles, found)]
    ranked = sorted(judged, key=lambda item: -item[1])  # Equal ones stay in the order they came.
    if not ranked:
        return []
    favourite = ranked[0]
    others = [item for item in judged if item is not favourite]
    newest = max(others, key=lambda item: item[0]["published"], default=None)
    rest = [item for item in ranked if item is not favourite and item is not newest]
    return [
        {**article, "reason": reason if points > 0 else None}
        for article, points, reason in [favourite, *([newest] if newest else []), *rest]
    ]
