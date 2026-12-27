"""Local web interface. Listens only on this computer."""

import json
import os
import queue
import secrets
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ollama import Client, ResponseError

from orbit import config, db
from orbit.agent import ask, explain_error

HOST = "127.0.0.1"
CONFIRM_SECONDS = 60
MAX_BODY = 20_000
MAX_TEXT = 4_000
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

    `send` and `confirm` return the next thing to show: an answer, an error or a question.
    """

    def __init__(self, client, db_path, confirm_seconds=CONFIRM_SECONDS):
        self.client = client
        self.db_path = db_path
        self.confirm_seconds = confirm_seconds
        self._busy = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending = None  # (id, queue for the user's yes/no, queue for the next event)

    def send(self, text):
        if not self._busy.acquire(blocking=False):
            raise Busy
        events = queue.Queue()
        threading.Thread(target=self._work, args=(text, events), daemon=True).start()
        return events.get()

    def confirm(self, confirmation_id, accepted):
        with self._pending_lock:
            if self._pending is None or self._pending[0] != confirmation_id:
                raise Expired
            _, answers, events = self._pending
            self._pending = None
            answers.put(accepted is True)
        return events.get()

    def state(self):
        conn = db.connect(self.db_path)
        try:
            return {
                "messages": db.recent_messages(conn, config.HISTORY_LIMIT),
                "tasks": db.open_tasks(conn),
            }
        finally:
            conn.close()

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
                answer = ask(self.client, conn, text, lambda q: self._ask_user(q, events))
            finally:
                conn.close()
            return {"answer": answer}
        except (ConnectionError, ResponseError) as error:
            return {"error": explain_error(error)}
        except Exception:
            traceback.print_exc()
            return {"error": "Ocorreu um erro inesperado. Vê os detalhes no terminal."}

    def _ask_user(self, question, events):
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


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not self._is_own_host():
            return self._send_json(403, {"error": "Pedido recusado."})
        if self.path == "/api/state":
            return self._send_json(200, self.server.session.state())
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
                return self._send_json(200, session.send(text.strip()))
            if self.path == "/api/confirm":
                event = session.confirm(body.get("id"), body.get("accepted"))
                return self._send_json(200, event)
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

    def _send(self, status, body, content_type):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src data:; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass  # The page was closed while waiting.

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reusing the address would let two servers share the port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port, session):
        super().__init__((HOST, port), Handler)
        self.session = session


def main():
    session = Session(Client(host=config.OLLAMA_HOST), config.DB_PATH)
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
