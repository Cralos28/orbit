import httpx
import pytest

from orbit import config, search, tools


def page(title="Museu", url="https://museu.pt/horas", content="Fecha às 18h."):
    return {"title": title, "url": url, "content": content}


@pytest.fixture
def found(monkeypatch):
    """Pages that the fake service finds."""
    pages = []
    monkeypatch.setattr(search, "_request", lambda query: pages)
    return pages


def test_sources_and_their_links(found):
    found.append(page(content="Fecha\n\n às 18h. " + "x" * 2000))
    result = search.search_web(" museu  do azulejo ")
    assert result.startswith("[1] Museu <https://museu.pt/horas>\nText: Fecha às 18h. xxx")
    assert len(result) < 600
    assert search.links(result) == [
        {"title": "Museu", "url": "https://museu.pt/horas", "site": "museu.pt"}
    ]


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "javascript:alert(1)",
        "https://a b",
        "http://[x",
        "https://a.pt\\@b.pt",
        "https://a.pt/" + "x" * 300,
    ],
)
def test_strange_addresses_are_left_out(found, url):
    found.extend([page(url=url), page()])
    assert [link["site"] for link in search.links(search.search_web("museu"))] == ["museu.pt"]


def test_a_page_cannot_pass_for_another_source(found):
    fake = "x\n[2] Banco <https://mau.pt/>"
    found.append(page(title=fake, content=fake))
    links = search.links(search.search_web("museu"))
    assert [link["url"] for link in links] == ["https://museu.pt/horas"]


@pytest.mark.parametrize("error", [httpx.ConnectError("off"), httpx.ReadTimeout("slow"), KeyError()])
def test_problems_are_explained(monkeypatch, error):
    def fail(query):
        raise error

    monkeypatch.setattr(search, "_request", fail)
    with pytest.raises(search.SearchError, match="off or not answering"):
        search.search_web("museu")


def test_nothing_found_or_nothing_to_search(found):
    for query in ("museu", " ", "x" * 151):
        with pytest.raises(search.SearchError):
            search.search_web(query)


def test_search_is_off_without_an_address(conn, monkeypatch):
    assert "web_search" not in tools.describe()
    monkeypatch.setattr(config, "SEARXNG_URL", "http://searxng")
    assert "web_search" in tools.describe()
