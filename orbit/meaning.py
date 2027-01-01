"""Search old conversations by meaning, so that "oficina" finds "mecânico".

A small model turns each text into a list of numbers. Texts about the same subject get similar
lists, and comparing two lists is a multiplication. Everything stays on this computer.
"""

import heapq
from array import array
from functools import cache
from math import sqrt, sumprod

import httpx
from ollama import Client, ResponseError

from orbit import config, db, passing

# How `embeddinggemma` wants to be told what each text is for.
QUESTION = "task: search result | query: "
CONVERSATION = "title: none | text: "
MAX_CHARS = 1500  # Of each side of a conversation. The model reads about 2000 tokens.
BATCH = 20  # Conversations prepared in each request.
MAX_BATCHES = 10  # For each message, so that a long history does not delay the answer too much.
# On the processor: the graphics card has no room for this model next to the one that answers.
OPTIONS = {"num_gpu": 0, "num_ctx": 2048}
SECONDS = 30
# Above this, two conversations are the same question again, with the same answer. Measured with 72
# different ones, which reached 0.79, and real repeated ones, from 0.91.
REPEATED = 0.9


def nearest(conn, text, least, limit=None, skip=0, lasting=False):
    """Return the ids of the exchanges closest to the text, or None if the model cannot be used.

    `least` is how close they must be, from 0 to 1. The `skip` newest messages are left out and,
    with `lasting`, also the exchanges that are of no use later.
    """
    if not config.SEARCH_MODEL:
        return None
    try:
        for _ in range(MAX_BATCHES):
            new = db.exchanges_without_vector(conn, config.SEARCH_MODEL, BATCH)
            texts = [f"{CONVERSATION}{q[:MAX_CHARS]}\n{a[:MAX_CHARS]}" for _, q, a in new]
            wanted, *vectors = map(_unit, _request([QUESTION + text, *texts]))
            pairs = [(row[0], vector.tobytes()) for row, vector in zip(new, vectors)]
            db.save_vectors(conn, config.SEARCH_MODEL, pairs)
            _leave_repeated(conn, {exchange for exchange, _ in pairs})
            if len(new) < BATCH:
                break
    except (ConnectionError, ResponseError, httpx.HTTPError):
        return None
    found = []
    for exchange, vector in db.vectors(conn, config.SEARCH_MODEL, skip, lasting):
        closeness = sumprod(wanted, array("f", vector))
        if closeness >= least:
            found.append((closeness, exchange))
    best = heapq.nlargest(limit or len(found), found)
    return [exchange for _, exchange in best]


def _leave_repeated(conn, new):
    """When the user asks the same again, leave only the newest. What they tell is always kept."""
    saved = {i: array("f", vector) for i, vector in db.vectors(conn, config.SEARCH_MODEL, 0, lasting=True)}
    pairs = [
        (min(one, other), max(one, other))
        for one in new & saved.keys()
        for other, vector in saved.items()
        if one != other and sumprod(saved[one], vector) >= REPEATED
    ]
    if pairs:
        texts = {i: question for i, _, question, _ in db.exchanges(conn, list({i for pair in pairs for i in pair}))}
        asked = {i for i, text in texts.items() if passing.is_question(text) and not passing.tells(text)}
        db.mark_passing(conn, [older for older, newer in pairs if older in asked and newer in asked])


def load():
    """Load the model before it is needed."""
    if config.SEARCH_MODEL:
        _request([QUESTION])


def _unit(vector):
    """Make the length 1, so that the product of two vectors tells how close they are."""
    length = sqrt(sumprod(vector, vector)) or 1
    return array("f", [number / length for number in vector])


@cache  # Making a new one takes longer than the search.
def _client():
    return Client(host=config.OLLAMA_HOST, timeout=SECONDS)


def _request(texts):
    return _client().embed(
        model=config.SEARCH_MODEL, input=texts, options=OPTIONS, keep_alive=config.KEEP_LOADED
    ).embeddings
