import time
from datetime import datetime, timedelta, timezone

import pytest

from orbit import brief, config, db, news

AREAS = list(news.FEEDS)


def article(area, number):
    return {
        "site": "Site",
        "title": f"{area} {number}",
        "url": f"https://site.pt/{AREAS.index(area)}/{number}",
        "text": "Text",
        "published": datetime.now(timezone.utc) - timedelta(hours=number),
    }


@pytest.fixture
def path(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "NEWS_ENABLED", True)
    monkeypatch.setattr(
        news,
        "find",
        lambda area, seen, now: [
            a for a in (article(area, n) for n in range(4)) if a["url"] not in seen
        ],
    )
    monkeypatch.setattr(news, "summarise", lambda client, item, busy: f"Resumo {item['title']}")
    monkeypatch.setattr(brief, "WAIT", 0.01)
    path = tmp_path / "orbit.db"
    db.connect(path).close()
    return path


def prepare(path, waiting=lambda: False):
    made = brief.Brief(None, path, waiting)
    made.start()
    return finish(made)


def finish(made):
    deadline = time.monotonic() + 5
    while made.read()["working"] and time.monotonic() < deadline:
        time.sleep(0.01)
    return made, made.read()


def test_two_articles_for_each_area_once_a_day(path):
    made, result = prepare(path)
    assert [item["area"] for item in result["news"]] == [a for a in AREAS for _ in range(2)]
    assert result["news"][0]["summary"] == f"Resumo {AREAS[0]} 0"
    assert (result["working"], result["notes"]) == (False, [])
    made.start()
    assert finish(made)[1] == result
    assert prepare(path)[1] == result  # Also after a restart.


def test_does_not_repeat_news_the_next_day(path):
    prepare(path)
    conn = db.connect(path)
    with conn:
        conn.execute("UPDATE news SET day = '2000-01-01'")
    conn.close()
    assert [item["title"] for item in prepare(path)[1]["news"]][:2] == [f"{AREAS[0]} 2", f"{AREAS[0]} 3"]


def test_what_the_user_likes_comes_first(path, monkeypatch):
    prepare(path)
    conn = db.connect(path)
    with conn:
        conn.execute("UPDATE news SET day = date('now', '-2 days')")
        conn.execute("UPDATE news SET title = 'Kotlin', site = 'Old' WHERE id = 1")
    db.rate_news(conn, 1, True)
    conn.close()
    found = news.find
    newer = {**article(AREAS[0], 9), "title": "Kotlin 3"}
    monkeypatch.setattr(news, "find", lambda *args: [*found(*args), newer])
    first, second = prepare(path)[1]["news"][:2]
    assert (first["title"], first["reason"]) == ("Kotlin 3", "Kotlin")
    assert (second["title"], second["reason"]) == (f"{AREAS[0]} 2", None)


def test_off_by_default(path, monkeypatch):
    monkeypatch.setattr(config, "NEWS_ENABLED", False)
    assert prepare(path)[1] == {"news": [], "working": False, "notes": []}


def test_says_when_there_is_nothing_new_and_when_a_site_fails(path, monkeypatch):
    found = news.find

    def find(area, seen, now):
        if area == AREAS[0]:
            raise news.FeedError
        return [] if area == AREAS[1] else found(area, seen, now)

    monkeypatch.setattr(news, "find", find)
    made, result = prepare(path)
    assert result["notes"] == [
        f"{AREAS[0]}: não consegui ler as notícias.",
        f"{AREAS[1]}: sem novidades.",
    ]
    assert len(result["news"]) == 2
    monkeypatch.setattr(news, "find", found)
    made.start()  # It failed, so it is tried again.
    assert len(finish(made)[1]["news"]) == 6


def test_without_ollama_nothing_is_saved_and_it_can_be_tried_again(path, monkeypatch):
    working = news.summarise

    def off(client, item, busy):
        raise ConnectionError

    monkeypatch.setattr(news, "summarise", off)
    made, result = prepare(path)
    assert result["news"] == [] and "Ollama" in result["notes"][0]
    monkeypatch.setattr(news, "summarise", working)
    made.start()
    assert len(finish(made)[1]["news"]) == 6


def test_requests_of_the_user_go_first(path, monkeypatch):
    waiting = [True]
    calls = []

    def summarise(client, item, busy):
        calls.append(item["title"])
        return None if len(calls) == 1 else "Resumo"  # The first one is interrupted.

    monkeypatch.setattr(news, "summarise", summarise)
    made = brief.Brief(None, path, lambda: waiting[0])
    made.start()
    time.sleep(0.05)
    assert calls == []
    waiting[0] = False
    assert len(finish(made)[1]["news"]) == 6
    assert calls[0] == calls[1]


def test_the_day_starts_at_six():
    early = datetime(2026, 12, 28, 5, 59)
    assert brief.day_of(early) == "2026-12-27"
    assert brief.day_of(early + timedelta(minutes=1)) == "2026-12-28"
