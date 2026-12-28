from datetime import date, datetime, timedelta, timezone

import pytest

from orbit import db, news, taste

TODAY = date(2026, 12, 28)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(news, "FEEDS", {"Dev": {"Blog": "", "Site": ""}, "Salesforce": {"Ben": ""}})
    conn = db.connect(tmp_path / "orbit.db")
    yield conn
    conn.close()


def article(title, site="Site"):
    return {
        "title": title,
        "site": site,
        "url": f"https://site.pt/{title}",
        "published": datetime(2026, 12, 28, 12, tzinfo=timezone.utc),
    }


def rate(conn, title, interesting, site="Site", area="Dev", day=TODAY):
    db.save_news(conn, area, article(title, site), "Resumo", day.isoformat())
    [news_id] = conn.execute("SELECT MAX(id) FROM news").fetchone()
    db.rate_news(conn, news_id, interesting)


def names(conn, liked):
    return {item["name"] for item in taste.topics(conn, TODAY) if item["liked"] is liked}


def order(conn, *titles):
    return [item["title"] for item in taste.choose([article(t) for t in titles], taste.learn(conn, TODAY))]


def test_nothing_learned_keeps_the_order(conn):
    chosen = taste.choose([article("Java"), article("Rust"), article("Go")], {})
    assert [(item["title"], item["reason"]) for item in chosen] == [
        ("Java", None),
        ("Rust", None),
        ("Go", None),
    ]
    assert taste.choose([], {}) == []


def test_the_favourite_comes_first_and_the_newest_second(conn):
    rate(conn, "Agents write tests", True)
    rate(conn, "Podcast about databases", False)
    titles = ["New podcast", "Rust news", "An agent for Python"]
    assert order(conn, *titles) == ["An agent for Python", "New podcast", "Rust news"]
    chosen = taste.choose([article(title) for title in titles], taste.learn(conn, TODAY))
    assert [item["reason"] for item in chosen] == ["agent", None, None]


def test_the_second_is_the_newest_of_all_the_sites(conn):
    late = {**article("Late"), "published": datetime(2026, 12, 28, 13, tzinfo=timezone.utc)}
    chosen = taste.choose([article("First"), article("Second"), late], {})
    assert [item["title"] for item in chosen] == ["First", "Late", "Second"]


def test_a_disliked_topic_goes_down(conn):
    rate(conn, "Podcast", False, site="Blog")
    assert order(conn, "Podcast one", "Rust", "Go") == ["Rust", "Podcast one", "Go"]


def test_common_words_and_the_only_site_are_not_topics(conn):
    rate(conn, "The Top 10 Salesforce Features for Flow", True, site="Ben", area="Salesforce")
    assert names(conn, True) == {"Flow"}
    rate(conn, "How AI is on", False, site="Blog")
    assert names(conn, False) == {"AI", "Blog"}


def test_opposite_choices_cancel_and_removed_ones_do_not_count(conn):
    rate(conn, "Java", True)
    rate(conn, "Java!", False)
    assert taste.topics(conn, TODAY) == []
    db.rate_news(conn, 2, None)
    assert names(conn, True) == {"Java", "Site"}


def test_recent_choices_count_more(conn):
    rate(conn, "Java", True, site="Blog", day=TODAY - timedelta(days=taste.HALF_LIFE))
    rate(conn, "Java!", False)
    assert "Java" in names(conn, False)


def test_forgotten_topic_counts_again_only_with_later_choices(conn):
    rate(conn, "Java", True)
    db.forget_topic(conn, "java")
    assert names(conn, True) == {"Site"}
    rate(conn, "Java!", False)
    assert "Java" in names(conn, False)
