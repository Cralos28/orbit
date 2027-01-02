from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from orbit import news

NOW = datetime(2026, 12, 28, 9, 0)
SOFTWARE = "Desenvolvimento de software"


# Not the real list, so that the tests do not depend on the sites chosen.
FEEDS = {
    SOFTWARE: {"InfoQ": "https://infoq", "The New Stack": "https://thenewstack"},
    "Salesforce": {"Salesforce Ben": "https://salesforceben"},
    "Inteligência artificial": {"The Verge": "https://theverge"},
}


def rss(*items):
    entries = "".join(
        f"<item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate>"
        f"<description>{text}</description></item>"
        for title, url, date, text in items
    )
    return f"<rss><channel><title>Site</title>{entries}</channel></rss>".encode()


def article(name, day, text="Text"):
    return name, f"https://site.pt/{name}", f"{day} Dec 2026 08:00:00 +0000", text


def feeds(monkeypatch, **by_site):
    def get(address):
        for word, content in by_site.items():
            if word in address:
                if content is None:
                    raise news.FeedError
                return content
        raise AssertionError(address)

    monkeypatch.setattr(news, "FEEDS", FEEDS)
    monkeypatch.setattr(news, "_get", get)


def titles(area, seen=()):
    return [found["title"] for found in news.find(area, set(seen), NOW)]


def test_newest_first_and_sites_take_turns(monkeypatch):
    feeds(
        monkeypatch,
        infoq=rss(article("a1", 20), article("a2", 27), article("a3", 26)),
        thenewstack=rss(article("b1", 25)),
    )
    assert titles(SOFTWARE) == ["a2", "b1", "a3", "a1"]


def test_leaves_out_what_was_seen_and_what_is_old(monkeypatch):
    feeds(monkeypatch, salesforceben=rss(article("new", 27), article("seen", 26), article("old", 1)))
    assert titles("Salesforce", ["https://site.pt/seen"]) == ["new"]


def test_leaves_out_articles_in_other_alphabets(monkeypatch):
    feeds(monkeypatch, salesforceben=rss(article("日本語のプロンプト", 27), article("Olá, ação", 26)))
    assert titles("Salesforce") == ["Olá, ação"]


def test_a_short_description_gives_way_to_the_whole_text(monkeypatch):
    def text_of(description):
        content = rss(article("a", 27, description)).replace(
            b"</item>", b"<encoded>" + b"whole " * 50 + b"</encoded></item>"
        )
        feeds(monkeypatch, salesforceben=content)
        return news.find("Salesforce", set(), NOW)[0]["text"]

    assert text_of("short").startswith("whole whole")
    assert text_of("long " * 40).startswith("long long")


def test_one_site_down_is_not_a_problem_but_all_are(monkeypatch):
    feeds(monkeypatch, infoq=None, thenewstack=rss(article("b1", 25)), salesforceben=None)
    assert titles(SOFTWARE) == ["b1"]
    with pytest.raises(news.FeedError):
        news.find("Salesforce", set(), NOW)


def test_reads_atom_and_removes_html(monkeypatch):
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title type="html">AT&amp;amp;T &lt;b&gt;news&lt;/b&gt;</title>
        <link rel="edit" href="https://site.pt/edit"/><link href="https://site.pt/1"/>
        <published>2026-12-27T10:00:00-05:00</published>
        <summary type="html">&lt;p&gt;One&lt;/p&gt;&lt;p&gt;two&lt;/p&gt;</summary></entry></feed>"""
    feeds(monkeypatch, theverge=atom.encode())
    [found] = news.find("Inteligência artificial", set(), NOW)
    assert (found["title"], found["text"], found["url"]) == ("AT&T news", "One two", "https://site.pt/1")


@pytest.mark.parametrize(
    "content",
    [b"not xml", b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>'],
)
def test_unreadable_feeds_are_refused(monkeypatch, content):
    feeds(monkeypatch, salesforceben=content)
    with pytest.raises(news.FeedError):
        news.find("Salesforce", set(), NOW)


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///c:/x", "", "https://"])
def test_only_web_addresses(monkeypatch, url):
    name, _, date, text = article("x", 27)
    feeds(monkeypatch, salesforceben=rss((name, url, date, text)))
    assert titles("Salesforce") == []


class FakeClient:
    def __init__(self, *pieces):
        self.pieces = pieces

    def chat(self, **request):
        self.request = request
        return (SimpleNamespace(message=SimpleNamespace(content=p)) for p in self.pieces)


ARTICLE = {
    "site": "Site",
    "title": "Title",
    "url": "https://site.pt/1",
    "text": "Text",
    "published": NOW.replace(tzinfo=timezone.utc) - timedelta(days=1),
}


def test_the_model_sees_only_the_article():
    client = FakeClient("Uma ", "frase.\n")
    assert news.summarise(client, ARTICLE, lambda: False) == "Uma frase."
    system, user = client.request["messages"]
    assert system["content"] == news.PROMPT
    assert user["content"] == "Title: Title\nText: Text"


def test_stops_when_the_user_needs_the_model():
    assert news.summarise(FakeClient("Uma ", "frase."), ARTICLE, lambda: True) is None


def test_a_hostile_text_does_not_stop_orbit():
    assert news._clean("<" * 500_000, 10) == "<" * 9 + "…"


def test_entities_are_refused_in_utf_16():
    feed = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE r [<!ENTITY a "x">]><rss/>'
    with pytest.raises(news.FeedError):
        news._read(feed.encode("utf-16"), "x")
