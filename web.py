"""Local web interface. Listens only on this computer."""

import binascii
import hmac
import json
import os
import queue
import secrets
import sys
import threading
import traceback
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from ollama import Client, ResponseError

from orbit import agenda, config, db, home, listen, llm, meaning, network, passing, routines, status, suggest, summary, taste, tools, voice
from orbit.agent import Interface, ask, explain_error
from orbit.brief import Brief, day_of
from orbit.speech import Sentences

HOST = "127.0.0.1"
CONFIRM_SECONDS = 60
LAST_EVENTS = {"answer", "error", "confirm"}
MAX_BODY = 20_000
MAX_TEXT = 4_000
MAX_SAID = 1_000
MAX_NAME = 100  # Of a conversation of Home Assistant.
MAX_ID = 255  # Of a device of Home Assistant.
MAX_DAYS = 45  # Of the calendar, in one request. A month takes up to six weeks.
KEY_BYTES = 32
HEALTH_SECONDS = 3
OLD_AT_ONCE = 10  # Old conversations read after each answer, until all were read once.
NO_KEY = "Falta a chave de acesso. Abre o Orbit pelo link que aparece no terminal quando ele arranca."
BUSY = "Ainda estou a tratar do pedido anterior. Tenta daqui a pouco."
TOO_LATE = "Esperei demasiado por essa resposta. Não apaguei nada."
NO_HOUSE_TOKEN = "Falta o token do Home Assistant. Cola-o em HOME_ASSISTANT_TOKEN, no ficheiro .env, e reinicia o Orbit."
NO_HOUSE = "Não consegui ler o Home Assistant. Confirma que está ligado e que o token no ficheiro .env está certo."
# Built from `frontend/` with `npm run build`.
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/icon.png": ("icon.png", "image/png"),
    "/microphone.js": ("microphone.js", "text/javascript; charset=utf-8"),
    "/doto.woff2": ("doto.woff2", "font/woff2"),
    "/share-tech-mono.woff2": ("share-tech-mono.woff2", "font/woff2"),
}


def read_key(path):
    """Return the secret that the page must send, made the first time.

    Listening only on this computer is not enough: Docker containers and other programs reach it too,
    and they can write any `Host` and `Origin`.
    """
    try:
        key = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        key = ""
    if len(key) < KEY_BYTES:
        key = secrets.token_urlsafe(KEY_BYTES)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as file:
            file.write(key)
    return key


class Busy(Exception):
    """Another message is still being handled."""


class Expired(Exception):
    """The confirmation is no longer waiting for an answer."""


class Session:
    """Handles one message at a time, in a thread that can pause for a confirmation.

    `send` and `confirm` return a queue of events to show. Each event is a dictionary with
    one key: `text`, `action` and `use` while working, then one of `LAST_EVENTS`. When the answer is to
    be spoken there is also `say`, with one sentence at a time.
    """

    def __init__(self, client, db_path, confirm_seconds=CONFIRM_SECONDS, health_client=None):
        self.client = client
        self.health_client = health_client or client
        self.db_path = db_path
        self.confirm_seconds = confirm_seconds
        conn = db.connect(db_path)  # Update the database once, before requests arrive.
        passing.sort_old(conn)
        conn.close()
        self._busy = threading.Lock()
        self._looking = threading.Lock()  # Held while looking for something to remember.
        self.brief = Brief(client, db_path, lambda: self._busy.locked() or self._looking.locked())
        # (message, the exchange before it or None), until it is searched for something to remember.
        self._unread = None
        self._saved = []  # New memories, until they are compared with the older ones.
        self._answered = None  # (exchange, calls) of the last answer, which the user may say is wrong.
        self._suggestion = None  # (id, fact, memory it replaces or None), waiting for the user.
        self._listening = (None, None)  # (id, Listener) of the page that has the voice on.
        self._asked = {}  # Conversation of Home Assistant to the confirmation it must answer.
        self._stop = threading.Event()
        self._pending_lock = threading.Lock()
        self._pending = None  # (id, queue for the user's yes/no, queue for the next event)
        self._question = ""  # What the last confirmation asked.

    def send(self, text, aloud=False):
        if not self._busy.acquire(blocking=False):
            raise Busy
        self._stop.clear()
        self._unread = self._suggestion = None
        self._saved = []
        events = queue.Queue()
        threading.Thread(target=self._work, args=(text, aloud, events), daemon=True).start()
        return events

    def wake(self):
        """Load the models while the user is still writing, and keep them loaded for longer."""
        if not self._busy.locked():
            threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            llm.load(self.client)
            meaning.load()
        except (ConnectionError, ResponseError, httpx.HTTPError):
            pass  # The page already says when there is a problem.

    def start_voice(self):
        """Start to listen for one page. Another one that was listening is left out."""
        # The turn is taken before the slow part, so the last page to ask is the one that stays.
        listening_id = secrets.token_hex(16)
        self._listening = (listening_id, None)
        voice.load()
        listener = listen.Listener(voice.Detector(), voice.hear, voice.RATE)
        if self._listening[0] == listening_id:
            self._listening = (listening_id, listener)
        return {"id": listening_id}

    def hear(self, listening_id, sound, busy):
        current, listener = self._listening
        if listener is None or current != listening_id:
            raise NotListening
        heard = listener.add(voice.from_bytes(sound), busy)
        if self._pending and heard["answer"] is None and listen.restates(heard["text"] or "", self._question):
            heard["answer"] = True
        return heard

    def stop(self):
        """Ask the current message to stop. Actions already done are kept."""
        self._stop.set()

    def confirm(self, confirmation_id, accepted):
        with self._pending_lock:
            if self._pending is None or self._pending[0] != confirmation_id:
                raise Expired
            _, answers, events = self._pending
            self._pending = None
            answers.put(accepted is True)
        return events

    def assist(self, text, conversation):
        """Answer Home Assistant, which gets the whole answer at once.

        A confirmation comes back with `asks`, and the next message of the same conversation answers it.
        Anything other than a clear yes means no.
        """
        events = None
        confirmation_id = self._asked.pop(conversation, None)
        if confirmation_id:
            answer = listen.yes_or_no(text)
            if answer is None and listen.restates(text, self._question):
                answer = True
            try:
                events = self.confirm(confirmation_id, answer is True)
            except Expired:
                if answer is not None:
                    return {"answer": TOO_LATE, "asks": False}
        if events is None:
            events = self.send(text)
        event = events.get()
        while not LAST_EVENTS & event.keys():
            event = events.get()
        if "confirm" in event:
            self._asked = {conversation: event["confirm"]["id"]}
            return {"answer": f"{event['confirm']['question']}\nSim ou não?", "asks": True}
        return {"answer": event["answer"] if "answer" in event else event["error"], "asks": False}

    def state(self):
        conn = db.connect(self.db_path)
        try:
            used = {tool["capability"] for tool in tools.available().values()}
            return {
                "hello": summary.hello(datetime.now()),
                "memories": db.list_memories(conn),
                "topics": taste.topics(conn, datetime.now().date()),
                "network": network.build(conn, day_of(datetime.now())),
                "voice": voice.available(),
                "capabilities": sorted(used | ({"news"} if config.NEWS_ENABLED else set())),
            }
        finally:
            conn.close()

    def agenda(self, first, last):
        """Return the events of these days. This is for the page: the model does not see it."""
        if not config.CALENDAR_URL:
            return {"days": [], "problem": None}
        try:
            return {"days": agenda.days(first, last, datetime.now()), "problem": None}
        except agenda.AgendaError:
            return {"days": [], "problem": "Não consegui ler o calendário."}

    def house(self):
        """Return all the devices, for the user to choose. This is for the page: the model does not see it."""
        if not config.HOME_ASSISTANT_TOKEN:
            return {"devices": [], "most": home.MAX_DEVICES, "problem": NO_HOUSE_TOKEN}
        try:
            return {"devices": home.everything(), "most": home.MAX_DEVICES, "problem": None}
        except home.HomeError:
            return {"devices": [], "most": home.MAX_DEVICES, "problem": NO_HOUSE}

    def rate_news(self, news_id, interesting):
        conn = db.connect(self.db_path)
        try:
            db.rate_news(conn, news_id, interesting)
        finally:
            conn.close()

    def forget_topic(self, topic):
        conn = db.connect(self.db_path)
        try:
            db.forget_topic(conn, topic)
        finally:
            conn.close()

    def report(self, exchange):
        """Keep the last answer as a wrong one. Older ones are no longer on the page."""
        answered = self._answered
        if answered is None or answered[0] != exchange:
            raise Expired
        conn = db.connect(self.db_path)
        try:
            db.report_exchange(conn, *answered)
        finally:
            conn.close()

    def reports(self):
        conn = db.connect(self.db_path)
        try:
            return {"reports": db.reports(conn)}
        finally:
            conn.close()

    def delete_report(self, report_id):
        conn = db.connect(self.db_path)
        try:
            db.delete_report(conn, report_id)
        finally:
            conn.close()

    def suggest(self):
        """Look for something to ask about the memories. The user's requests go first.

        It is a fact worth remembering in the last message or, when a memory has just been saved,
        an older one that is no longer true. When there is neither, it may be a fact told long ago.
        """
        with self._looking:
            unread, self._unread = self._unread, None
            saved, self._saved = self._saved, []
            if unread is None and not saved:
                return {"suggestion": None}
            conn = db.connect(self.db_path)
            try:
                memories, refused = db.list_memories(conn), db.refused_memories(conn)
                fact, old = self._look(unread, saved, memories, refused)
                if fact is None:
                    fact = self._look_back(conn, memories, refused)
            except (ConnectionError, ResponseError):
                fact = None  # It was only a suggestion.
            finally:
                conn.close()
            if fact is None or self._busy.locked():
                return {"suggestion": None}
            self._suggestion = (secrets.token_hex(16), fact, old)
            replaces = old and old["content"]
            return {"suggestion": {"id": self._suggestion[0], "fact": fact, "replaces": replaces}}

    def _look(self, unread, saved, memories, refused):
        """Return the fact to ask about and the memory it would replace. Both can be None."""
        for new in saved:
            older = [memory for memory in memories if memory not in saved]
            old = suggest.outdated(self.client, new["content"], older, self._busy.locked)
            if old:
                return new["content"], old
        if saved:
            return None, None
        known = [memory["content"] for memory in memories] + refused
        text, before = unread
        if text is None:
            return None, None
        return suggest.find(self.client, text, known, self._busy.locked, before), None

    def _look_back(self, conn, memories, refused):
        """Return a fact from the conversations of before Orbit asked about them, each one read only once."""
        known = [memory["content"] for memory in memories] + refused
        for _ in range(OLD_AT_ONCE):
            talk = db.next_unread(conn, config.CONVERSATION_PAUSE)
            if talk is None or self._busy.locked():
                return None
            exchange, text, before = talk
            fact = suggest.find_old(self.client, text, memories, known, self._busy.locked, before)
            if self._busy.locked():
                return None  # It was interrupted, so it is read again later.
            db.mark_read(conn, exchange)
            if fact:
                return fact
        return None

    def answer_suggestion(self, suggestion_id, accepted):
        """Do what the user chose: save the fact or never suggest it again, or replace a memory."""
        with self._pending_lock:
            if self._suggestion is None or self._suggestion[0] != suggestion_id:
                raise Expired
            _, fact, old = self._suggestion
            self._suggestion = None
        conn = db.connect(self.db_path)
        try:
            if old:
                if accepted:
                    # The page has already asked, naming both memories.
                    tools.drop_replaced_memory(conn, old)
            elif accepted:
                tools.run(conn, "save_memory", {"content": fact}, lambda question: False)
                self._saved = [m for m in db.list_memories(conn) if m["content"] == fact]
            else:
                db.refuse_memory(conn, fact)
        finally:
            conn.close()

    def health(self):
        """Tell whether Ollama is running and has the model."""
        try:
            installed = {model.model for model in self.health_client.list().models}
        except (ConnectionError, ResponseError, httpx.HTTPError):
            return {"model": config.MODEL, "problem": "O Ollama está desligado."}
        # Ollama lists a model without a tag as ":latest".
        if not installed & {config.MODEL, f"{config.MODEL}:latest"}:
            problem = f"O modelo {config.MODEL} não está instalado no Ollama."
            return {"model": config.MODEL, "problem": problem}
        return {"model": config.MODEL, "problem": None}

    def status(self):
        return {"parts": status.check(self.health_client)}

    def routines(self):
        conn = db.connect(self.db_path)
        try:
            able = home.controlled()
            devices = [{"device": device, "name": name} for device, name in home.devices().items() if name in able]
            return {"routines": db.routines(conn), "devices": devices}
        finally:
            conn.close()

    def save_routine(self, name, steps):
        conn = db.connect(self.db_path)
        try:
            routines.save(conn, name, steps)
        finally:
            conn.close()

    def delete_routine(self, routine_id):
        conn = db.connect(self.db_path)
        try:
            db.delete_routine(conn, routine_id)
        finally:
            conn.close()

    def _work(self, text, aloud, events):
        try:
            event = self._answer(text, aloud, events)
        finally:
            self._busy.release()
        events.put(event)

    def _answer(self, text, aloud, events):
        try:
            conn = db.connect(self.db_path)
            try:
                page = Page(self, events, aloud)
                before = db.list_memories(conn)
                talk = [message["content"] for message in db.recent_messages(conn, 2, config.CONVERSATION_PAUSE)]
                answer = ask(self.client, conn, text, page)
                page.say_the_rest()
                if not self.stopped():
                    self._saved = [m for m in db.list_memories(conn) if m not in before]
                    # After using the memories there is nothing new in the message, only in old conversations.
                    self._unread = (None, None) if page.used_memories else (text, talk or None)
            finally:
                conn.close()
            self._answered = page.answer
            saved = {"exchange": page.answer[0]} if page.answer else {}
            return {"answer": answer, **saved}
        except (ConnectionError, ResponseError) as error:
            return {"error": explain_error(error)}
        except Exception:
            traceback.print_exc()
            return {"error": "Ocorreu um erro inesperado. Vê os detalhes no terminal."}

    def stopped(self):
        return self._stop.is_set()

    def ask_user(self, question, events):
        """Show the question and wait. No answer in time means no."""
        answers = queue.Queue()
        confirmation_id = secrets.token_hex(16)
        with self._pending_lock:
            self._pending = (confirmation_id, answers, events)
            self._question = question
        events.put(
            {
                "confirm": {
                    "id": confirmation_id,
                    "question": question,
                    "seconds": self.confirm_seconds,
                }
            }
        )
        try:
            return answers.get(timeout=self.confirm_seconds)
        except queue.Empty:
            with self._pending_lock:
                self._pending = None
            # An answer may have arrived just before the lock was taken.
            return False if answers.empty() else answers.get()


class Page(Interface):
    """Sends what the agent shows to the web page."""

    def __init__(self, session, events, aloud=False):
        self.session = session
        self.events = events
        self.aloud = aloud
        self.used_memories = False
        self.answer = None  # (exchange, calls), once it is saved.
        self._sentences = Sentences()

    def confirm(self, question):
        if self.aloud:
            self._say(self._sentences.finish() + [f"{question}\nSim ou não?"])
        return self.session.ask_user(question, self.events)

    def answered(self, exchange, calls):
        self.answer = (exchange, calls)

    def show_action(self, card):
        self.events.put({"action": card})

    def show_use(self, capability, ids):
        self.used_memories = self.used_memories or capability == "memories"
        self.events.put({"use": {"capability": capability, "ids": ids}})

    def show_text(self, piece):
        self.events.put({"text": piece})
        if self.aloud:
            self._say(self._sentences.add(piece))

    def say_the_rest(self):
        self._say(self._sentences.finish())

    def _say(self, sentences):
        if not self.stopped():
            for sentence in sentences:
                self.events.put({"say": sentence})

    def stopped(self):
        return self.session.stopped()


class NotListening(Exception):
    """The voice is off, or on in another page."""


def _read_days(text):
    """Read "2027-03-01/2027-03-31", or return None if it is not a short range of days."""
    try:
        first, last = map(date.fromisoformat, text.split("/"))
    except ValueError:
        return None
    return (first, last) if 0 <= (last - first).days <= MAX_DAYS else None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/assist":  # Home Assistant checks the address and the token.
            return self._send_json(200, self.server.session.health()) if self._may_assist() else None
        if not self._is_own_host():
            return self._send_json(403, {"error": "Pedido recusado."})
        if self.path.startswith("/api/") and not self._has_key():
            return self._send_json(401, {"error": NO_KEY})
        if self.path == "/api/state":
            return self._send_json(200, self.server.session.state())
        if self.path == "/api/brief":
            return self._send_json(200, self.server.session.brief.read())
        if self.path.startswith("/api/agenda/"):
            days = _read_days(self.path.removeprefix("/api/agenda/"))
            if days is None:
                return self._send_json(400, {"error": "Pedido inválido."})
            return self._send_json(200, self.server.session.agenda(*days))
        if self.path == "/api/house":
            return self._send_json(200, self.server.session.house())
        if self.path == "/api/status":
            return self._send_json(200, self.server.session.status())
        if self.path == "/api/routines":
            return self._send_json(200, self.server.session.routines())
        if self.path == "/api/reports":
            return self._send_json(200, self.server.session.reports())
        if self.path == "/api/health":
            return self._send_json(200, self.server.session.health())
        if self.path not in FILES:
            return self._send_json(404, {"error": "Não encontrado."})
        name, content_type = FILES[self.path]
        self._send(200, (config.ROOT / "static" / name).read_bytes(), content_type)

    def do_POST(self):
        if self.path == "/api/assist":
            return self._assist() if self._may_assist() else None
        if not self._is_own_host() or not self._is_own_page():
            return self._send_json(403, {"error": "Pedido recusado."})
        body = self._read_json()  # Read even without the key, or Windows may drop the answer.
        if not self._has_key():
            return self._send_json(401, {"error": NO_KEY})
        if body is None:
            return self._send_json(400, {"error": "Pedido inválido."})
        session = self.server.session
        try:
            if self.path == "/api/messages":
                text = body.get("text")
                if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
                    return self._send_json(400, {"error": "Mensagem vazia ou longa demais."})
                return self._send_events(session.send(text.strip(), body.get("aloud") is True))
            if self.path.startswith("/api/voice/"):
                return self._voice(self.path.removeprefix("/api/voice/"), body)
            if self.path == "/api/brief":
                session.brief.start()
                return self._send_json(200, session.brief.read())
            if self.path == "/api/news":
                news_id, interesting = body.get("id"), body.get("interesting")
                if type(news_id) is not int or type(interesting) not in (bool, type(None)):
                    return self._send_json(400, {"error": "Pedido inválido."})
                session.rate_news(news_id, interesting)
                return self._send_json(200, session.brief.read())
            if self.path == "/api/topics/forget":
                topic = body.get("topic")
                if not isinstance(topic, str) or not topic:
                    return self._send_json(400, {"error": "Pedido inválido."})
                session.forget_topic(topic)
                return self._send_json(200, session.state())
            if self.path == "/api/house":
                return self._choose_device(body.get("device"), body.get("name"))
            if self.path == "/api/routines":
                name, steps = body.get("name"), body.get("steps")
                if not isinstance(name, str) or not isinstance(steps, list) or len(steps) > home.MAX_DEVICES:
                    return self._send_json(400, {"error": "Pedido inválido."})
                try:
                    session.save_routine(name, steps)
                except home.Refused as error:
                    return self._send_json(409, {"error": str(error)})
                return self._send_json(200, session.routines())
            if self.path == "/api/routines/delete":
                if type(body.get("id")) is not int:
                    return self._send_json(400, {"error": "Pedido inválido."})
                session.delete_routine(body["id"])
                return self._send_json(200, session.routines())
            if self.path == "/api/report":
                if type(body.get("exchange")) is not int:
                    return self._send_json(400, {"error": "Pedido inválido."})
                session.report(body["exchange"])
                return self._send_json(200, {})
            if self.path == "/api/reports/delete":
                if type(body.get("id")) is not int:
                    return self._send_json(400, {"error": "Pedido inválido."})
                session.delete_report(body["id"])
                return self._send_json(200, session.reports())
            if self.path == "/api/suggestion":
                return self._send_json(200, session.suggest())
            if self.path == "/api/suggestion/answer":
                accepted = body.get("accepted")
                if type(accepted) is not bool:
                    return self._send_json(400, {"error": "Pedido inválido."})
                session.answer_suggestion(body.get("id"), accepted)
                return self._send_json(200, session.state())
            if self.path == "/api/confirm":
                events = session.confirm(body.get("id"), body.get("accepted"))
                return self._send_events(events)
            if self.path == "/api/wake":
                session.wake()
                return self._send_json(200, {})
            if self.path == "/api/stop":
                session.stop()
                return self._send_json(200, {})
        except Busy:
            return self._send_json(409, {"error": BUSY})
        except NotListening:
            problem = "A voz foi ligada noutra página, ou o Orbit reiniciou. Liga outra vez o microfone."
            return self._send_json(409, {"error": problem})
        except Expired:
            if self.path == "/api/report":
                return self._send_json(409, {"error": "Essa resposta já não é a última. Não a guardei."})
            return self._send_json(
                409, {"error": "Esta confirmação já não é válida. Nada mais foi apagado."}
            )
        self._send_json(404, {"error": "Não encontrado."})

    def _choose_device(self, device, name):
        """Save a name, or take the device away from Orbit when there is none."""
        if not isinstance(device, str) or not 0 < len(device) <= MAX_ID or not isinstance(name, (str, type(None))):
            return self._send_json(400, {"error": "Pedido inválido."})
        try:
            home.choose(device, name)
        except home.Refused as error:
            return self._send_json(400, {"error": str(error)})
        except home.HomeError:
            return self._send_json(502, {"error": NO_HOUSE})
        self._send_json(200, {"name": config.HOME_DEVICES.get(device)})

    def _may_assist(self):
        """Tell whether the request has the token of Home Assistant, and refuse it if not.

        Home Assistant may run in a container, where this computer has another name, so the name is not checked.
        """
        if not config.ASSIST_TOKEN:
            self._send_json(404, {"error": "Não encontrado."})
            return False
        if self._sent(config.ASSIST_TOKEN):
            return True
        self._send_json(401, {"error": "Pedido recusado."})
        return False

    def _assist(self):
        body = self._read_json() or {}
        text, conversation = body.get("text"), body.get("conversation")
        if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
            return self._send_json(400, {"error": "Mensagem vazia ou longa demais."})
        if not isinstance(conversation, str) or not 0 < len(conversation) <= MAX_NAME:
            return self._send_json(400, {"error": "Pedido inválido."})
        try:
            self._send_json(200, self.server.session.assist(text.strip(), conversation))
        except Busy:
            self._send_json(409, {"error": BUSY})

    def _voice(self, action, body):
        if not voice.available():
            return self._send_json(404, {"error": "A voz não está instalada."})
        if action == "start":
            return self._send_json(200, self.server.session.start_voice())
        if action == "hear":
            try:
                sound = binascii.a2b_base64(body.get("audio"), strict_mode=True)
                if len(sound) % 2:
                    raise ValueError
            except (TypeError, ValueError):
                return self._send_json(400, {"error": "Pedido inválido."})
            busy = body.get("busy") is True
            return self._send_json(200, self.server.session.hear(body.get("id"), sound, busy))
        if action == "say":
            text = body.get("text")
            if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_SAID:
                return self._send_json(400, {"error": "Pedido inválido."})
            return self._send(200, voice.say(text), "audio/wav")
        self._send_json(404, {"error": "Não encontrado."})

    def _sent(self, secret):
        sent = self.headers.get("Authorization", "")
        return hmac.compare_digest(sent.encode(), f"Bearer {secret}".encode())

    def _has_key(self):
        return self._sent(self.server.key)

    def _own_hosts(self):
        port = self.server.server_port
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _is_own_host(self):
        """Refuse other names pointing at this computer (DNS rebinding)."""
        return self.headers.get("Host") in self._own_hosts()

    def _is_own_page(self):
        """Refuse requests sent by other sites open in the browser."""
        origins = {f"http://{host}" for host in self._own_hosts()}
        return (
            self.headers.get("Origin") in origins
            and self.headers.get_content_type() == "application/json"
        )

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 < length <= MAX_BODY:
                raise ValueError
            body = json.loads(self.rfile.read(length))
        except ValueError:
            self.close_connection = True
            return None
        return body if isinstance(body, dict) else None

    def _send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self._send(status, body, "application/json; charset=utf-8")

    def _send_events(self, events):
        """Send each event as a line of JSON, as soon as it happens."""
        try:
            self._send_headers(200, "application/x-ndjson; charset=utf-8")
            while True:
                event = events.get()
                self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
                if LAST_EVENTS & event.keys():
                    break
        except ConnectionError:
            pass  # The page was closed. The answer is still saved in the history.
        self.close_connection = True

    def _send(self, status, body, content_type):
        try:
            self._send_headers(status, content_type, len(body))
            self.wfile.write(body)
        except ConnectionError:
            pass  # The page was closed while waiting.

    def _send_headers(self, status, content_type, length=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
        )
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reusing the address would let two servers share the port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port, session, key):
        super().__init__((HOST, port), Handler)
        self.session = session
        self.key = key

    def handle_error(self, request, client_address):
        # Closing the browser drops its connections. That is not an error.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def main():
    session = Session(
        Client(host=config.OLLAMA_HOST, timeout=llm.SECONDS),
        config.DB_PATH,
        health_client=Client(host=config.OLLAMA_HOST, timeout=HEALTH_SECONDS),
    )
    key = read_key(config.DB_PATH.parent / "web.key")
    try:
        server = Server(config.WEB_PORT, session, key)
    except OSError as error:
        print(f"Não consigo usar a porta {config.WEB_PORT}: {error}")
        return
    # After "#", the browser does not send it to any server. The page keeps it.
    print(f"Orbit pronto em http://localhost:{config.WEB_PORT}/#key={key}")
    print("Abre este link uma vez em cada browser, e não o dês a ninguém. (Ctrl+C para terminar)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAté já!")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
