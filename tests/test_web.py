import base64
import http.client
import json
import queue
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

import web
from orbit import agenda, config, db, home, news, voice


CARD = {"label": "Memória guardada", "text": "Gosta de chá"}
KEY = "the-key-of-the-page"


class Site:
    """A running server with a scripted `ask`, and a client that acts as its page."""

    def __init__(self, path, monkeypatch):
        self.path = path
        self.seconds = 5
        self.monkeypatch = monkeypatch
        self.session = web.Session(None, path, self.seconds)
        self.server = web.Server(0, self.session, KEY)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def script(self, ask):
        self.monkeypatch.setattr(web, "ask", ask)

    def request(self, method, path, body=None, raw=None, **headers):
        origin = f"http://127.0.0.1:{self.port}"
        sent = {"Origin": origin, "Content-Type": "application/json", "Authorization": f"Bearer {KEY}"}
        sent |= {name.replace("_", "-"): value for name, value in headers.items()}
        sent = {name: value for name, value in sent.items() if value is not None}
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        data = raw if raw is not None else json.dumps(body) if body is not None else None
        connection.request(method, path, data, sent)
        response = connection.getresponse()
        content = response.read()
        connection.close()
        return response, content

    def post(self, path, body):
        """Return the status and the last event."""
        status, events = self.events(path, body)
        return status, events[-1]

    def events(self, path, body):
        response, content = self.request("POST", path, body)
        return response.status, [json.loads(line) for line in content.splitlines()]


@pytest.fixture
def site(tmp_path, monkeypatch):
    running = Site(tmp_path / "orbit.db", monkeypatch)
    yield running
    running.server.shutdown()
    running.server.server_close()


def delete_after_confirmation(client, conn, text, page):
    return "Apagado" if page.confirm("Apagar?\n  - Luz") else "Nada apagado"


def test_listens_only_on_this_computer(site):
    assert site.server.server_address[0] == "127.0.0.1"


def test_serves_the_page_and_nothing_else(site):
    for path in ("/", "/icon.png", "/app.js", "/style.css", "/microphone.js", "/doto.woff2", "/share-tech-mono.woff2"):
        response, content = site.request("GET", path)
        assert response.status == 200 and content
        policy = response.getheader("Content-Security-Policy")
        # Without 'self' for images, the browser refused the icon of the page.
        assert "default-src 'self'" in policy and "img-src 'self' data:" in policy
    for path in ("/.env", "/../.env", "/static/../.env", "/data/orbit.db"):
        assert site.request("GET", path)[0].status == 404


@pytest.mark.parametrize("sent", [None, "Bearer wrong", KEY, "Bearer "])
def test_without_the_key_nothing_of_the_user_is_given(site, sent):
    """A Docker container reaches this server and can write the right Host and Origin."""
    asked = []
    site.script(lambda *arguments: asked.append(arguments))
    for path in ("/api/state", "/api/health", "/api/reports", "/api/routines", "/api/house", "/api/status"):
        response, content = site.request("GET", path, Authorization=sent)
        assert (response.status, json.loads(content)) == (401, {"error": web.NO_KEY})
    for path in ("/api/messages", "/api/confirm", "/api/house", "/api/routines"):
        assert site.request("POST", path, {"text": "olá"}, Authorization=sent)[0].status == 401
    assert not asked
    assert site.request("GET", "/", Authorization=sent)[0].status == 200  # The page itself has nothing private.


def test_the_token_of_home_assistant_does_not_open_the_page(site, monkeypatch):
    monkeypatch.setattr(config, "ASSIST_TOKEN", "secret")
    assert site.request("GET", "/api/state", Authorization="Bearer secret")[0].status == 401


def test_the_key_is_made_once(tmp_path):
    path = tmp_path / "data" / "web.key"
    key = web.read_key(path)
    assert len(key) >= web.KEY_BYTES and web.read_key(path) == key
    path.write_text("short")  # A damaged file is not a key.
    assert len(web.read_key(path)) >= web.KEY_BYTES


def test_message_is_answered_and_saved(site):
    def answer(client, conn, text, page):
        db.save_memory(conn, "Gosta de chá")
        page.show_action(CARD)
        db.save_exchange(conn, text, "Guardei.")
        return "Guardei."

    site.script(answer)
    assert site.events("/api/messages", {"text": " olá "}) == (
        200,
        [{"action": CARD}, {"answer": "Guardei."}],
    )
    state = json.loads(site.request("GET", "/api/state")[1])
    assert "messages" not in state  # The page shows only what is said while it is open.
    assert [m["content"] for m in state["memories"]] == ["Gosta de chá"]


@pytest.mark.parametrize(
    "accepted, expected",
    [(True, "Apagado"), (False, "Nada apagado"), ("sim", "Nada apagado"), (None, "Nada apagado")],
)
def test_confirmation(site, accepted, expected):
    site.script(delete_after_confirmation)
    _, event = site.post("/api/messages", {"text": "apaga"})
    assert event["confirm"]["question"] == "Apagar?\n  - Luz"
    reply = {"id": event["confirm"]["id"], "accepted": accepted}
    assert site.post("/api/confirm", reply) == (200, {"answer": expected})
    assert site.post("/api/confirm", reply)[0] == 409


def test_wrong_confirmation_id_is_refused(site):
    site.script(delete_after_confirmation)
    assert site.post("/api/confirm", {"id": None, "accepted": True})[0] == 409
    _, event = site.post("/api/messages", {"text": "apaga"})
    assert site.post("/api/confirm", {"id": "x", "accepted": True})[0] == 409
    real = {"id": event["confirm"]["id"], "accepted": False}
    assert site.post("/api/confirm", real) == (
        200,
        {"answer": "Nada apagado"},
    )


def test_no_answer_in_time_means_no(site):
    answers = []

    def record(client, conn, text, page):
        answers.append(page.confirm("Apagar?"))
        return "fim"

    site.script(record)
    site.session.confirm_seconds = 0.1
    _, event = site.post("/api/messages", {"text": "apaga"})
    deadline = time.monotonic() + 5
    while not answers and time.monotonic() < deadline:
        time.sleep(0.02)
    assert answers == [False]
    late = {"id": event["confirm"]["id"], "accepted": True}
    assert site.post("/api/confirm", late)[0] == 409


def test_one_message_at_a_time(site):
    site.script(delete_after_confirmation)
    _, event = site.post("/api/messages", {"text": "apaga"})
    assert site.post("/api/messages", {"text": "outra"})[0] == 409
    site.post("/api/confirm", {"id": event["confirm"]["id"], "accepted": False})
    assert "confirm" in site.post("/api/messages", {"text": "apaga"})[1]


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://example.com"},
        {"Origin": "null"},
        {"Origin": None},
        {"Host": "example.com"},
        {"Content_Type": "text/plain"},
    ],
)
def test_other_sites_cannot_send_messages(site, headers):
    def fail(*args):
        raise AssertionError("must not run")

    site.script(fail)
    response, _ = site.request("POST", "/api/messages", {"text": "olá"}, **headers)
    assert response.status == 403


def test_other_host_names_cannot_read(site):
    assert site.request("GET", "/api/state", Host="example.com")[0].status == 403


@pytest.mark.parametrize("raw", ["", "{", "[]", "{}", '{"text": 5}', '{"text": "  "}'])
def test_invalid_messages(site, raw):
    assert site.request("POST", "/api/messages", raw=raw)[0].status == 400


def test_long_message_is_refused(site):
    assert site.post("/api/messages", {"text": "a" * (web.MAX_TEXT + 1)})[0] == 400


@pytest.mark.parametrize(
    "error, text", [(ConnectionError(), "Ollama"), (RuntimeError("segredo"), "inesperado")]
)
def test_errors_are_explained_and_do_not_block_the_next_message(site, error, text, capsys):
    def fail(*args):
        raise error

    site.script(fail)
    for _ in range(2):
        status, event = site.post("/api/messages", {"text": "olá"})
        assert status == 200
        assert text in event["error"] and "segredo" not in event["error"]


class HealthClient:
    def __init__(self, *models, error=None):
        self.models = models
        self.error = error

    def list(self):
        if self.error:
            raise self.error
        return SimpleNamespace(models=[SimpleNamespace(model=name) for name in self.models])


@pytest.mark.parametrize(
    "client, problem",
    [
        (HealthClient(config.MODEL), None),
        (HealthClient(f"{config.MODEL}:latest"), None),
        (HealthClient("other"), "não está instalado"),
        (HealthClient(error=ConnectionError()), "desligado"),
        (HealthClient(error=httpx.ReadTimeout("slow")), "desligado"),
    ],
)
def test_health(site, client, problem):
    site.session.health_client = client
    health = json.loads(site.request("GET", "/api/health")[1])
    assert health["model"] == config.MODEL
    assert health["problem"] is None if problem is None else problem in health["problem"]


def test_page_never_inserts_html():
    sources = list((config.ROOT / "frontend" / "src").glob("**/*.jsx"))
    assert sources
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert "innerHTML" not in text and "dangerouslySetInnerHTML" not in text


@pytest.mark.parametrize("error, shown", [(ConnectionResetError(), False), (ValueError(), True)])
def test_only_dropped_connections_are_silent(site, capsys, error, shown):
    try:
        raise error
    except type(error):
        site.server.handle_error(None, ("127.0.0.1", 1))
    assert bool(capsys.readouterr().err) is shown


def test_text_arrives_while_the_answer_is_being_written(site):
    release = threading.Event()

    def answer(client, conn, text, page):
        page.show_text("um")
        release.wait(5)
        page.show_text(" dois")
        return "um dois"

    site.script(answer)
    connection = http.client.HTTPConnection("127.0.0.1", site.port, timeout=5)
    headers = {"Origin": f"http://127.0.0.1:{site.port}", "Content-Type": "application/json"}
    headers["Authorization"] = f"Bearer {KEY}"
    connection.request("POST", "/api/messages", '{"text": "conta"}', headers)
    response = connection.getresponse()
    assert json.loads(response.readline()) == {"text": "um"}
    release.set()
    assert [json.loads(line) for line in response] == [{"text": " dois"}, {"answer": "um dois"}]
    connection.close()


def test_stop_reaches_only_the_current_message(site):
    def answer(client, conn, text, page):
        if text == "longa":
            site.post("/api/stop", {})
        return "parado" if page.stopped() else "completa"

    site.script(answer)
    assert site.post("/api/messages", {"text": "longa"}) == (200, {"answer": "parado"})
    assert site.post("/api/messages", {"text": "curta"}) == (200, {"answer": "completa"})


def test_state_has_what_the_page_shows(site, monkeypatch):
    conn = db.connect(site.path)
    db.save_memory(conn, "Gosta de chá")
    conn.close()
    state = json.loads(site.request("GET", "/api/state")[1])
    assert state["hello"].startswith(("Bom", "Boa"))
    assert state["network"]["points"] == [{"kind": "memories", "id": 1, "label": "Gosta de chá", "words": 3}]
    assert state["capabilities"] == ["memories", "sums"]  # The others are off.
    monkeypatch.setattr(config, "NEWS_ENABLED", True)
    assert "news" in json.loads(site.request("GET", "/api/state")[1])["capabilities"]


def test_what_is_used_is_sent_to_the_page(site):
    def answer(client, conn, text, page):
        page.show_use("memories", [1])
        return "Ok"

    site.script(answer)
    _, events = site.events("/api/messages", {"text": "olá"})
    assert events[0] == {"use": {"capability": "memories", "ids": [1]}}


def test_news_are_read_and_rated(site, monkeypatch):
    monkeypatch.setattr(config, "NEWS_ENABLED", True)
    conn = db.connect(site.path)
    article = {
        "site": "Site",
        "title": "Title",
        "url": "https://site.pt/1",
        "published": datetime(2026, 12, 28, 12, tzinfo=timezone.utc),
    }
    db.save_news(conn, "Salesforce", article, "Resumo", web.day_of(datetime.now()))
    conn.close()

    def rate(interesting):
        return site.post("/api/news", {"id": 1, "interesting": interesting})

    [found] = json.loads(site.request("GET", "/api/brief")[1])["news"]
    assert (found["summary"], found["interesting"]) == ("Resumo", None)
    for value in (True, False, None):
        assert rate(value)[1]["news"][0]["interesting"] is value
    assert rate("sim")[0] == 400
    state = json.loads(site.request("GET", "/api/state")[1])
    assert {"kind": "news", "id": 1, "label": "Title", "words": 2} in state["network"]["points"]


def test_learned_topics_are_shown_and_forgotten(site, monkeypatch):
    monkeypatch.setattr(news, "FEEDS", {"Salesforce": {"Site": ""}})
    conn = db.connect(site.path)
    article = {
        "site": "Site",
        "title": "Java",
        "url": "https://site.pt/1",
        "published": datetime(2026, 12, 28, 12, tzinfo=timezone.utc),
    }
    db.save_news(conn, "Salesforce", article, "Resumo", web.day_of(datetime.now()))
    db.rate_news(conn, 1, True)
    conn.close()
    java = {"topic": "java", "name": "Java", "liked": True}
    assert json.loads(site.request("GET", "/api/state")[1])["topics"] == [java]
    for wrong in ("", None, 3):
        assert site.post("/api/topics/forget", {"topic": wrong})[0] == 400
    status, state = site.post("/api/topics/forget", {"topic": "java"})
    assert (status, state["topics"]) == (200, [])


def test_other_sites_cannot_start_the_news(site, monkeypatch):
    monkeypatch.setattr(site.session.brief, "start", lambda: pytest.fail("started"))
    assert site.request("POST", "/api/brief", {}, Origin="https://evil.pt")[0].status == 403
    assert site.request("GET", "/api/brief")[0].status == 200


@pytest.fixture
def facts(site, monkeypatch):
    """Messages are answered, and each one tells the fact that is its own text."""
    seen = []

    def find(client, text, known, interrupted, before):
        seen.append(list(known))
        return None if text in known else text

    monkeypatch.setattr(web.suggest, "find", find)
    site.script(lambda client, conn, text, page: "Certo")
    return seen


def suggestion(site):
    return site.post("/api/suggestion", {})[1]["suggestion"]


def test_a_fact_is_saved_only_after_a_yes(site, facts):
    assert suggestion(site) is None  # Nothing was said yet.
    site.post("/api/messages", {"text": "É canhoto"})
    found = suggestion(site)
    assert found["fact"] == "É canhoto"
    assert suggestion(site) is None  # Each message is searched only once.
    assert json.loads(site.request("GET", "/api/state")[1])["memories"] == []

    answer = {"id": found["id"], "accepted": True}
    status, state = site.post("/api/suggestion/answer", answer)
    assert (status, [memory["content"] for memory in state["memories"]]) == (200, ["É canhoto"])
    assert site.post("/api/suggestion/answer", answer)[0] == 409


def test_a_refused_fact_is_not_suggested_again(site, facts):
    site.post("/api/messages", {"text": "É canhoto"})
    answer = {"id": suggestion(site)["id"], "accepted": False}
    assert site.post("/api/suggestion/answer", answer)[1]["memories"] == []
    site.post("/api/messages", {"text": "É canhoto"})
    assert suggestion(site) is None
    assert facts[-1] == ["É canhoto"]


def test_a_new_message_drops_the_suggestion(site, facts):
    site.post("/api/messages", {"text": "É canhoto"})
    old = suggestion(site)
    site.post("/api/messages", {"text": "Tem um cão"})
    assert site.post("/api/suggestion/answer", {"id": old["id"], "accepted": True})[0] == 409
    assert site.post("/api/suggestion/answer", {"id": old["id"], "accepted": "sim"})[0] == 400


def test_an_answer_is_read_with_what_orbit_had_asked(site, monkeypatch):
    seen = []
    monkeypatch.setattr(web.suggest, "find", lambda client, text, known, interrupted, before: seen.append((text, before)))

    def answer(client, conn, text, page):
        db.save_exchange(conn, text, "Em que cidade vives?")
        return "Em que cidade vives?"

    site.script(answer)
    for text in ("Vai chover onde moro?", "Braga"):
        site.post("/api/messages", {"text": text})
        suggestion(site)
    assert seen == [("Vai chover onde moro?", None), ("Braga", ["Vai chover onde moro?", "Em que cidade vives?"])]


def test_facts_told_long_ago_are_offered_once_and_after_the_new_ones(site, facts, monkeypatch):
    monkeypatch.setattr(web.suggest, "outdated", lambda *args: None)
    conn = db.connect(site.path)
    for text in ("É canhoto", "Tem um cão"):
        conn.execute("INSERT INTO unread_messages VALUES (?)", (db.save_exchange(conn, text, "Certo"),))
    conn.commit()
    conn.close()
    assert suggestion(site) is None  # Only after an answer.

    site.post("/api/messages", {"text": "Toca piano"})
    for fact, accepted in (("Toca piano", True), ("É canhoto", True), ("Tem um cão", False)):
        found = suggestion(site)
        assert found["fact"] == fact
        site.post("/api/suggestion/answer", {"id": found["id"], "accepted": accepted})
    site.post("/api/messages", {"text": "Tem um cão"})
    assert suggestion(site) is None
    memories = json.loads(site.request("GET", "/api/state")[1])["memories"]
    assert [memory["content"] for memory in memories] == ["Toca piano", "É canhoto"]


def test_old_conversations_are_read_after_an_answer_that_used_memories(site, facts):
    conn = db.connect(site.path)
    conn.execute("INSERT INTO unread_messages VALUES (?)", (db.save_exchange(conn, "É canhoto", "Certo"),))
    conn.commit()
    conn.close()

    def tell(client, conn, text, page):
        page.show_use("memories", [1])
        return "Certo"

    site.script(tell)
    site.post("/api/messages", {"text": "Toca piano"})
    assert suggestion(site)["fact"] == "É canhoto"


def test_no_suggestion_after_using_memories_or_stopping(site, facts):
    def forget(client, conn, text, page):
        page.show_use("memories", [1])
        return "Certo"

    site.script(forget)
    site.post("/api/messages", {"text": "Esquece que sou canhoto"})
    assert suggestion(site) is None

    def stop(client, conn, text, page):
        site.session.stop()
        return "Parei"

    site.script(stop)
    site.post("/api/messages", {"text": "Sou canhoto"})
    assert suggestion(site) is None


@pytest.fixture
def moved(site, facts, monkeypatch):
    """The user lived in Braga, and a memory that starts with "Vive" replaces another."""
    conn = db.connect(site.path)
    for content in ("Tem um gato", "Vive em Braga"):
        db.save_memory(conn, content)
    conn.close()

    def outdated(client, fact, memories, interrupted):
        same = [m for m in memories if fact.startswith("Vive") and m["content"].startswith("Vive")]
        return same[0] if same else None

    monkeypatch.setattr(web.suggest, "outdated", outdated)


def memories_after(site, found, accepted):
    answer = {"id": found["id"], "accepted": accepted}
    status, state = site.post("/api/suggestion/answer", answer)
    assert status == 200
    return [memory["content"] for memory in state["memories"]]


@pytest.mark.parametrize("replace", [True, False])
def test_an_older_memory_is_replaced_only_after_a_yes(site, moved, replace):
    site.post("/api/messages", {"text": "Vive em Leiria"})
    both = ["Tem um gato", "Vive em Braga", "Vive em Leiria"]
    assert memories_after(site, suggestion(site), True) == both

    found = suggestion(site)
    assert (found["fact"], found["replaces"]) == ("Vive em Leiria", "Vive em Braga")
    expected = ["Tem um gato", "Vive em Leiria"] if replace else both
    assert memories_after(site, found, replace) == expected
    assert suggestion(site) is None
    conn = db.connect(site.path)
    assert db.refused_memories(conn) == []
    conn.close()


def test_a_memory_the_user_asked_for_can_replace_another(site, moved):
    def save(client, conn, text, page):
        db.save_memory(conn, "Vive em Leiria")
        page.show_use("memories", [3])
        return "Certo"

    site.script(save)
    site.post("/api/messages", {"text": "Lembra-te que vivo em Leiria"})
    assert suggestion(site)["replaces"] == "Vive em Braga"


def test_a_memory_that_changes_nothing_asks_nothing(site, moved):
    site.post("/api/messages", {"text": "É canhoto"})
    found = suggestion(site)
    assert found["replaces"] is None
    memories_after(site, found, True)
    assert suggestion(site) is None


def test_without_ollama_there_is_no_suggestion(site, facts, monkeypatch):
    def off(*args):
        raise ConnectionError

    monkeypatch.setattr(web.suggest, "find", off)
    site.post("/api/messages", {"text": "Sou canhoto"})
    assert suggestion(site) is None


def test_the_models_are_loaded_when_somebody_arrives(site, monkeypatch):
    loaded = queue.Queue()

    def off():
        loaded.put("search")
        raise ConnectionError  # Without Ollama nothing else happens.

    monkeypatch.setattr(web.llm, "load", lambda client: loaded.put("answers"))
    monkeypatch.setattr(web.meaning, "load", off)
    assert site.post("/api/wake", {}) == (200, {})
    assert [loaded.get(timeout=5), loaded.get(timeout=5)] == ["answers", "search"]


@pytest.fixture
def heard(monkeypatch):
    """A voice with fake models. Return what the listener was given."""
    given = []

    class Listener:
        def __init__(self, *args):
            pass

        def add(self, samples, busy):
            given.append((list(samples), busy))
            return {"text": "Olá"}

    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(voice, "load", lambda: None)
    monkeypatch.setattr(voice, "Detector", lambda: None)
    monkeypatch.setattr(voice, "say", lambda text: text.encode())
    monkeypatch.setattr(web.listen, "Listener", Listener)
    return given


def test_the_sound_reaches_the_listener(site, heard):
    page = site.post("/api/voice/start", {})[1]["id"]
    audio = base64.b64encode(voice.to_bytes([0, 0.5])).decode()
    body = {"id": page, "audio": audio, "busy": True}
    assert site.post("/api/voice/hear", body) == (200, {"text": "Olá"})
    [(samples, busy)] = heard
    assert samples == pytest.approx([0, 0.5], abs=0.001) and busy is True


def test_only_the_last_page_with_the_voice_on_is_heard(site, heard):
    assert site.post("/api/voice/hear", {"id": None, "audio": ""})[0] == 409
    first = site.post("/api/voice/start", {})[1]["id"]
    site.post("/api/voice/start", {})
    status, answer = site.post("/api/voice/hear", {"id": first, "audio": ""})
    assert status == 409 and "noutra página" in answer["error"]
    assert heard == []


def test_a_slow_start_does_not_take_the_place_of_a_newer_one(site, heard, monkeypatch):
    newer = []

    def load():
        if not newer:
            newer.append(None)
            newer[0] = site.session.start_voice()["id"]

    monkeypatch.setattr(voice, "load", load)
    older = site.session.start_voice()["id"]
    assert site.post("/api/voice/hear", {"id": newer[0], "audio": ""})[0] == 200
    assert site.post("/api/voice/hear", {"id": older, "audio": ""})[0] == 409


@pytest.mark.parametrize("path, body", [
    ("hear", {"audio": None}),
    ("hear", {"audio": "não"}),
    ("hear", {"audio": base64.b64encode(b"odd").decode()}),
    ("say", {}),
    ("say", {"text": " "}),
    ("say", {"text": "a" * (web.MAX_SAID + 1)}),
])
def test_invalid_voice_requests(site, heard, path, body):
    assert site.post(f"/api/voice/{path}", body)[0] == 400


def test_text_is_spoken(site, heard):
    response, content = site.request("POST", "/api/voice/say", {"text": "Olá"})
    assert (response.status, response.getheader("Content-Type"), content) == (200, "audio/wav", "Olá".encode())


def test_without_its_models_there_is_no_voice(site):
    assert json.loads(site.request("GET", "/api/state")[1])["voice"] is False
    for path in ("start", "hear", "say"):
        assert site.post(f"/api/voice/{path}", {"text": "Olá"})[0] == 404


@pytest.mark.parametrize("path", ["start", "hear", "say"])
def test_other_sites_cannot_use_the_microphone_or_the_voice(site, heard, path):
    response, _ = site.request("POST", f"/api/voice/{path}", {"text": "Olá"}, Origin="http://evil.example")
    assert response.status == 403


def test_a_spoken_answer_comes_in_sentences(site):
    def answer(client, conn, text, page):
        for piece in ("Olá. Est", "ás bom? Eu ", "também."):
            page.show_text(piece)
        page.confirm("Apagar?")
        page.show_text("Já está")
        return "fim"

    site.script(answer)
    events = site.events("/api/messages", {"text": "olá", "aloud": True})[1]
    said = [event["say"] for event in events if "say" in event]
    assert said == ["Olá.", "Estás bom?", "Eu também.", "Apagar?\nSim ou não?"]
    body = {"id": events[-1]["confirm"]["id"], "accepted": True}
    assert {"say": "Já está"} in site.events("/api/confirm", body)[1]


def test_a_written_question_is_not_spoken(site):
    site.script(lambda client, conn, text, page: page.show_text("Olá. ") or "Olá.")
    events = site.events("/api/messages", {"text": "olá"})[1]
    assert not any("say" in event for event in events)


def test_nothing_is_spoken_after_stopping(site):
    def answer(client, conn, text, page):
        page.session.stop()
        page.show_text("Olá. Adeus.")
        return "Parei."

    site.script(answer)
    events = site.events("/api/messages", {"text": "olá", "aloud": True})[1]
    assert not any("say" in event for event in events)


def test_agenda_for_the_page(site, monkeypatch):
    def look(days="2027-03-01/2027-03-31"):
        response, body = site.request("GET", f"/api/agenda/{days}")
        return response.status, json.loads(body)

    assert look() == (200, {"days": [], "problem": None})
    monkeypatch.setattr(config, "CALENDAR_URL", "https://calendar.example/secret")
    monkeypatch.setattr(web.agenda, "days", lambda first, last, now: [first.day, last.day])
    assert look()[1]["days"] == [1, 31]
    for wrong in ("", "2027-03-01", "2027-03-31/2027-03-01", "2027-01-01/2027-12-31", "a/b", "../../.env"):
        assert look(wrong)[0] == 400

    def fail(first, last, now):
        raise web.agenda.AgendaError("the calendar cannot be read right now.")

    monkeypatch.setattr(web.agenda, "days", fail)
    assert look()[1] == {"days": [], "problem": "Não consegui ler o calendário."}
    assert site.request("GET", "/api/agenda/2027-03-01/2027-03-31", Host="example.com")[0].status == 403


@pytest.fixture
def assist(site, monkeypatch):
    """Send what Home Assistant would, from its container."""
    monkeypatch.setattr(config, "ASSIST_TOKEN", "secret")

    def send(text="olá", conversation="phone", method="POST", **headers):
        headers = {"Host": "host.docker.internal:8000", "Origin": None, "Authorization": "Bearer secret"} | headers
        body = {"text": text, "conversation": conversation} if method == "POST" else None
        response, content = site.request(method, "/api/assist", body, **headers)
        return response.status, json.loads(content)

    return send


def test_home_assistant_gets_the_whole_answer(site, assist):
    def answer(client, conn, text, page):
        page.show_text("Olá, ")
        page.show_action(CARD)
        return f"Olá, {text}"

    site.script(answer)
    assert assist(" Rui ") == (200, {"answer": "Olá, Rui", "asks": False})


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("sent", [None, "", "secret", "Bearer ", "Bearer wrong", "Bearer sécret"])
def test_home_assistant_needs_the_token(site, assist, method, sent):
    site.script(lambda *args: pytest.fail("not allowed"))
    assert assist(method=method, Authorization=sent)[0] == 401


@pytest.mark.parametrize("sent", [None, "Bearer ", "Bearer secret"])
def test_home_assistant_is_off_without_a_token(site, assist, monkeypatch, sent):
    monkeypatch.setattr(config, "ASSIST_TOKEN", "")
    assert assist(Authorization=sent)[0] == 404
    assert assist(method="GET", Authorization=sent)[0] == 404


def test_the_token_opens_nothing_else(site, assist):
    headers = {"Host": "host.docker.internal:8000", "Origin": None, "Authorization": "Bearer secret"}
    assert site.request("GET", "/api/state", **headers)[0].status == 403
    assert site.request("POST", "/api/messages", {"text": "olá"}, **headers)[0].status == 403


def test_home_assistant_can_check_the_connection(site, assist):
    site.session.health_client = HealthClient(config.MODEL)
    assert assist(method="GET") == (200, {"model": config.MODEL, "problem": None})


@pytest.mark.parametrize(
    "said, expected",
    [("Sim", "Apagado"), ("sim, por favor", "Apagado"), ("não", "Nada apagado"), ("sim, mas espera", "Nada apagado")],
)
def test_home_assistant_confirms_with_the_next_message(site, assist, said, expected):
    site.script(delete_after_confirmation)
    assert assist("apaga") == (200, {"answer": "Apagar?\n  - Luz\nSim ou não?", "asks": True})
    assert assist(said) == (200, {"answer": expected, "asks": False})


def test_another_conversation_cannot_confirm(site, assist):
    site.script(delete_after_confirmation)
    assist("apaga", "phone")
    assert assist("sim", "tablet")[0] == 409
    assert assist("não", "phone")[1]["answer"] == "Nada apagado"


def test_a_late_yes_from_home_assistant_does_nothing(site, assist):
    site.script(delete_after_confirmation)
    site.session.confirm_seconds = 0.05
    for said, expected in (("sim", web.TOO_LATE), ("olá", "resposta")):
        site.script(delete_after_confirmation)
        assert assist("apaga")[1]["asks"]
        deadline = time.monotonic() + 5
        while site.session._busy.locked() and time.monotonic() < deadline:
            time.sleep(0.01)
        site.script(lambda *args: "resposta")
        assert assist(said) == (200, {"answer": expected, "asks": False})


@pytest.mark.parametrize("text, conversation", [("", "a"), (3, "a"), ("a" * 4001, "a"), ("olá", ""), ("olá", None)])
def test_invalid_requests_of_home_assistant(assist, text, conversation):
    assert assist(text, conversation)[0] == 400


def test_home_assistant_is_told_about_errors(site, assist):
    def fail(*args):
        raise ConnectionError

    site.script(fail)
    status, answer = assist()
    assert status == 200 and "Ollama" in answer["answer"]


@pytest.fixture
def house(monkeypatch):
    lamp = {"entity_id": "light.a", "state": "on", "attributes": {"friendly_name": "Hue 1"}}
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "secret")
    monkeypatch.setattr(home, "_request", lambda method, path, body=None: [lamp] if path == "states" else [])


def test_the_page_chooses_the_devices(site, house):
    listed = json.loads(site.request("GET", "/api/house")[1])
    assert listed["problem"] is None and listed["most"] == home.MAX_DEVICES
    assert [(item["device"], item["name"]) for item in listed["devices"]] == [("light.a", None)]
    assert "home" not in json.loads(site.request("GET", "/api/state")[1])["capabilities"]
    assert site.post("/api/house", {"device": "light.a", "name": " Luz "}) == (200, {"name": "Luz"})
    assert "home" in json.loads(site.request("GET", "/api/state")[1])["capabilities"]
    status, answer = site.post("/api/house", {"device": "light.b", "name": "Outra"})
    assert status == 400 and "não existe" in answer["error"]
    assert site.post("/api/house", {"device": "light.a", "name": None}) == (200, {"name": None})
    assert config.HOME_DEVICES == {}


@pytest.mark.parametrize("body", [{}, {"device": 1}, {"device": ""}, {"device": "a" * 256}, {"device": "a", "name": 1}])
def test_invalid_choices_of_devices(site, house, body):
    assert site.post("/api/house", body) == (400, {"error": "Pedido inválido."})


def test_problems_with_the_house_are_explained(site, house, monkeypatch):
    def refuse(*args):
        raise home.HomeError("off")

    monkeypatch.setattr(home, "_request", refuse)
    assert json.loads(site.request("GET", "/api/house")[1])["problem"] == web.NO_HOUSE
    assert site.post("/api/house", {"device": "light.a", "name": "Luz"}) == (502, {"error": web.NO_HOUSE})
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "")
    assert json.loads(site.request("GET", "/api/house")[1])["problem"] == web.NO_HOUSE_TOKEN


def test_other_sites_cannot_choose_devices(site, house):
    body = {"device": "light.a", "name": "Luz"}
    assert site.request("POST", "/api/house", body, Origin="http://other.example")[0].status == 403
    assert site.request("GET", "/api/house", Host="other.example")[0].status == 403
    assert config.HOME_DEVICES == {}


def test_the_last_answer_can_be_marked_as_wrong(site):
    calls = [{"tool": "calculate", "arguments": {"expression": "1+1"}}]

    def answer(client, conn, text, page):
        page.answered(db.save_exchange(conn, text, "3"), calls)
        return "3"

    site.script(answer)
    _, first = site.post("/api/messages", {"text": "1+1?"})
    _, last = site.post("/api/messages", {"text": "1+1?"})
    assert site.request("POST", "/api/report", {"exchange": first["exchange"]})[0].status == 409
    assert site.request("POST", "/api/report", {"exchange": "1"})[0].status == 400
    assert site.request("POST", "/api/report", {"exchange": last["exchange"]})[0].status == 200
    [report] = json.loads(site.request("GET", "/api/reports")[1])["reports"]
    assert (report["question"], report["answer"], report["calls"]) == ("1+1?", "3", calls)
    left = json.loads(site.request("POST", "/api/reports/delete", {"id": report["id"]})[1])
    assert left == {"reports": []}


def test_status_says_what_is_on_off_or_down_without_secrets(site, monkeypatch):
    monkeypatch.setattr(config, "CALENDAR_URL", "https://example.com/secret")
    monkeypatch.setattr(agenda, "_get", lambda link: b"not a calendar")
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "secret-token")
    monkeypatch.setattr(home, "_request", lambda method, path: {})
    site.session.health_client = HealthClient(config.MODEL)
    content = site.request("GET", "/api/status")[1].decode()
    states = {part["name"]: part["state"] for part in json.loads(content)["parts"]}
    assert states["Ollama"] == states["Modelo das respostas"] == states["Home Assistant"] == "on"
    assert states["Calendário"] == "down"
    assert states["Pesquisa na web"] == states["Voz"] == "off"
    assert "secret" not in content


def test_status_without_ollama(site):
    site.session.health_client = HealthClient(error=ConnectionError())
    parts = json.loads(site.request("GET", "/api/status")[1])["parts"]
    assert parts[0] == {"name": "Ollama", "state": "down", "detail": "Abre o Ollama."}


def test_routines_are_made_and_deleted_on_the_page(site, monkeypatch):
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "x")
    monkeypatch.setattr(config, "HOME_DEVICES", {"light.sala": "Luz da sala"})
    steps = [{"device": "light.sala", "action": "desligar"}]
    assert site.request("POST", "/api/routines", {"name": "cinema", "steps": []})[0].status == 409
    assert site.request("POST", "/api/routines", {"name": 1, "steps": steps})[0].status == 400
    saved = json.loads(site.request("POST", "/api/routines", {"name": "cinema", "steps": steps})[1])
    [routine] = saved["routines"]
    assert (routine["name"], routine["steps"]) == ("cinema", steps)
    assert saved["devices"] == [{"device": "light.sala", "name": "Luz da sala"}]
    left = json.loads(site.request("POST", "/api/routines/delete", {"id": routine["id"]})[1])
    assert left["routines"] == []


def test_status_shows_the_graphics_card(site, monkeypatch):
    monkeypatch.setattr(web.status, "_nvidia", lambda: "NVIDIA GeForce RTX 3050, 3993, 4096")
    client = HealthClient(config.MODEL)
    client.ps = lambda: SimpleNamespace(models=[SimpleNamespace(model=config.MODEL, size=100, size_vram=100)])
    site.session.health_client = client
    last = json.loads(site.request("GET", "/api/status")[1])["parts"][-1]
    assert last["detail"] == "GeForce RTX 3050: 3,9 de 4,0 GB ocupados. Do modelo, 100% está na placa."
