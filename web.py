"""Local web interface. Listens only on this computer."""

import json
import os
import queue
import secrets
import sys
import threading
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from ollama import Client, ResponseError

from orbit import config, db, network, suggest, summary, taste, tools
from orbit.agent import Interface, ask, explain_error
from orbit.brief import Brief, day_of

HOST = "127.0.0.1"
CONFIRM_SECONDS = 60
LAST_EVENTS = {"answer", "error", "confirm"}
MAX_BODY = 20_000
MAX_TEXT = 4_000
HEALTH_SECONDS = 3
# Built from `frontend/` with `npm run build`.
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


class Busy(Exception):
    """Another message is still being handled."""


class Expired(Exception):
    """The confirmation is no longer waiting for an answer."""


class Session:
    """Handles one message at a time, in a thread that can pause for a confirmation.

    `send` and `confirm` return a queue of events to show. Each event is a dictionary with
    one key: `text`, `action` and `use` while working, then one of `LAST_EVENTS`.
    """

    def __init__(self, client, db_path, confirm_seconds=CONFIRM_SECONDS, health_client=None):
        self.client = client
        self.health_client = health_client or client
        self.db_path = db_path
        self.confirm_seconds = confirm_seconds
        db.connect(db_path).close()  # Update the database once, before requests arrive.
        self._busy = threading.Lock()
        self._looking = threading.Lock()  # Held while looking for something to remember.
        self.brief = Brief(client, db_path, lambda: self._busy.locked() or self._looking.locked())
        self._unread = None  # The last message, until it is searched for something to remember.
        self._saved = []  # New memories, until they are compared with the older ones.
        self._suggestion = None  # (id, fact, memory it replaces or None), waiting for the user.
        self._stop = threading.Event()
        self._pending_lock = threading.Lock()
        self._pending = None  # (id, queue for the user's yes/no, queue for the next event)

    def send(self, text):
        if not self._busy.acquire(blocking=False):
            raise Busy
        self._stop.clear()
        self._unread = self._suggestion = None
        self._saved = []
        events = queue.Queue()
        threading.Thread(target=self._work, args=(text, events), daemon=True).start()
        return events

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

    def state(self):
        conn = db.connect(self.db_path)
        try:
            tasks = db.open_tasks(conn)
            return {
                "hello": summary.hello(datetime.now()),
                "greeting": summary.greeting(datetime.now(), tasks),
                "messages": db.recent_messages(conn, config.HISTORY_LIMIT),
                "tasks": tasks,
                "completed": db.completed_today(conn),
                "memories": db.list_memories(conn),
                "topics": taste.topics(conn, datetime.now().date()),
                "actions": summary.recent_actions(conn),
                "network": network.build(conn, day_of(datetime.now())),
                "capabilities": sorted({tool["capability"] for tool in tools.available().values()}),
            }
        finally:
            conn.close()

    def alerts(self):
        conn = db.connect(self.db_path)
        try:
            return self._alerts(conn)
        finally:
            conn.close()

    def answer_alert(self, task_id, done):
        """Complete the task or just dismiss its alert. Return the alerts left."""
        conn = db.connect(self.db_path)
        try:
            if done:
                tools.run(conn, "complete_task", {"task_id": task_id}, lambda question: False)
            else:
                db.dismiss_alert(conn, task_id)
            return self._alerts(conn)
        finally:
            conn.close()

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

    def suggest(self):
        """Look for something to ask about the memories. The user's requests go first.

        It is a fact worth remembering in the last message or, when a memory has just been saved,
        an older one that is no longer true.
        """
        with self._looking:
            text, self._unread = self._unread, None
            saved, self._saved = self._saved, []
            if text is None and not saved:
                return {"suggestion": None}
            conn = db.connect(self.db_path)
            try:
                memories, refused = db.list_memories(conn), db.refused_memories(conn)
            finally:
                conn.close()
            try:
                fact, old = self._look(text, saved, memories, refused)
            except (ConnectionError, ResponseError):
                fact = None  # It was only a suggestion.
            if fact is None or self._busy.locked():
                return {"suggestion": None}
            self._suggestion = (secrets.token_hex(16), fact, old)
            replaces = old and old["content"]
            return {"suggestion": {"id": self._suggestion[0], "fact": fact, "replaces": replaces}}

    def _look(self, text, saved, memories, refused):
        """Return the fact to ask about and the memory it would replace. Both can be None."""
        for new in saved:
            older = [memory for memory in memories if memory not in saved]
            old = suggest.outdated(self.client, new["content"], older, self._busy.locked)
            if old:
                return new["content"], old
        if saved:
            return None, None
        known = [memory["content"] for memory in memories] + refused
        return suggest.find(self.client, text, known, self._busy.locked), None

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
                    delete = {"memory_ids": [old["id"]]}
                    tools.run(conn, "delete_memories", delete, lambda question: True)
            elif accepted:
                tools.run(conn, "save_memory", {"content": fact}, lambda question: False)
                self._saved = [m for m in db.list_memories(conn) if m["content"] == fact]
            else:
                db.refuse_memory(conn, fact)
        finally:
            conn.close()

    def _alerts(self, conn):
        return {"alerts": db.due_alerts(conn, datetime.now(), config.REMINDER_TIME)}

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

    def _work(self, text, events):
        try:
            event = self._answer(text, events)
        finally:
            self._busy.release()
        events.put(event)

    def _answer(self, text, events):
        try:
            conn = db.connect(self.db_path)
            try:
                page = Page(self, events)
                before = db.list_memories(conn)
                answer = ask(self.client, conn, text, page)
                if not self.stopped():
                    self._saved = [m for m in db.list_memories(conn) if m not in before]
                    if not page.used_memories:
                        self._unread = text
            finally:
                conn.close()
            return {"answer": answer}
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

    def __init__(self, session, events):
        self.session = session
        self.events = events
        self.used_memories = False

    def confirm(self, question):
        return self.session.ask_user(question, self.events)

    def show_action(self, card):
        self.events.put({"action": card})

    def show_use(self, capability, ids):
        self.used_memories = self.used_memories or capability == "memories"
        self.events.put({"use": {"capability": capability, "ids": ids}})

    def show_text(self, piece):
        self.events.put({"text": piece})

    def stopped(self):
        return self.session.stopped()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not self._is_own_host():
            return self._send_json(403, {"error": "Pedido recusado."})
        if self.path == "/api/state":
            return self._send_json(200, self.server.session.state())
        if self.path == "/api/alerts":
            return self._send_json(200, self.server.session.alerts())
        if self.path == "/api/brief":
            return self._send_json(200, self.server.session.brief.read())
        if self.path == "/api/health":
            return self._send_json(200, self.server.session.health())
        if self.path not in FILES:
            return self._send_json(404, {"error": "Não encontrado."})
        name, content_type = FILES[self.path]
        self._send(200, (config.ROOT / "static" / name).read_bytes(), content_type)

    def do_POST(self):
        if not self._is_own_host() or not self._is_own_page():
            return self._send_json(403, {"error": "Pedido recusado."})
        body = self._read_json()
        if body is None:
            return self._send_json(400, {"error": "Pedido inválido."})
        session = self.server.session
        try:
            if self.path == "/api/messages":
                text = body.get("text")
                if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
                    return self._send_json(400, {"error": "Mensagem vazia ou longa demais."})
                return self._send_events(session.send(text.strip()))
            if self.path == "/api/alerts":
                task_id, done = body.get("id"), body.get("done")
                if type(task_id) is not int or type(done) is not bool:
                    return self._send_json(400, {"error": "Pedido inválido."})
                return self._send_json(200, session.answer_alert(task_id, done))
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
            if self.path == "/api/stop":
                session.stop()
                return self._send_json(200, {})
        except Busy:
            return self._send_json(
                409, {"error": "Ainda estou a tratar do pedido anterior. Tenta daqui a pouco."}
            )
        except Expired:
            return self._send_json(
                409, {"error": "Esta confirmação já não é válida. Nada mais foi apagado."}
            )
        self._send_json(404, {"error": "Não encontrado."})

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
            "default-src 'self'; img-src data:; frame-ancestors 'none'",
        )
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reusing the address would let two servers share the port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port, session):
        super().__init__((HOST, port), Handler)
        self.session = session

    def handle_error(self, request, client_address):
        # Closing the browser drops its connections. That is not an error.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def main():
    session = Session(
        Client(host=config.OLLAMA_HOST),
        config.DB_PATH,
        health_client=Client(host=config.OLLAMA_HOST, timeout=HEALTH_SECONDS),
    )
    try:
        server = Server(config.WEB_PORT, session)
    except OSError as error:
        print(f"Não consigo usar a porta {config.WEB_PORT}: {error}")
        return
    print(f"Orbit pronto em http://localhost:{config.WEB_PORT} (Ctrl+C para terminar)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAté já!")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
