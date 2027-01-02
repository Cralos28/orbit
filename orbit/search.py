"""Web search through our own SearXNG, which asks several search engines.

Only the words searched for leave the house, without an account or a key.
"""

import re
from urllib.parse import urlsplit

import httpx

from orbit import config

TIMEOUT = 20
MAX_RESULTS = 5
MAX_QUERY = 150
MAX_TITLE = 100
MAX_URL = 300
MAX_TEXT = 500  # For each result, so that they all fit in the context.

# How each source is written in the result. The texts are on lines that start with "Text:",
# so a page cannot pass for a source.
SOURCE = re.compile(r"^\[\d\] (.+) <(https?://[^\s<>\\]+)>$", re.MULTILINE)


class SearchError(Exception):
    """The search could not be done."""


def search_web(query):
    """Return the sources found, each with the start of its text."""
    query = " ".join(query.split())
    if not query or len(query) > MAX_QUERY:
        raise SearchError(f"query must have between 1 and {MAX_QUERY} characters.")
    try:
        found = _request(query)
    except (httpx.HTTPError, ValueError, KeyError):
        raise SearchError("SearXNG is off or not answering.") from None

    sources = []
    for result in found:
        url = result.get("url") or ""
        title = _shorten(result.get("title") or url, MAX_TITLE)
        source = f"[{len(sources) + 1}] {title} <{url}>"
        if len(url) <= MAX_URL and SOURCE.fullmatch(source) and _site(url):
            sources.append(f"{source}\nText: {_shorten(result.get('content') or '', MAX_TEXT)}")
    if not sources:
        raise SearchError("nothing was found.")
    return "\n".join(sources[:MAX_RESULTS])


def reachable():
    """Tell whether SearXNG answers, without searching for anything."""
    try:
        httpx.get(config.SEARXNG_URL, timeout=3).raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL):
        return False
    return True


def links(result):
    """Return the title, address and site of each source in a result of `search_web`."""
    return [
        {"title": title, "url": url, "site": _site(url)} for title, url in SOURCE.findall(result)
    ]


def _site(url):
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _request(query):
    response = httpx.get(
        f"{config.SEARXNG_URL}/search",
        params={"q": query, "format": "json", "language": "pt-PT"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()["results"]


def _shorten(text, limit):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
