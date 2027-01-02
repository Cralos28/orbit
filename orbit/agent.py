"""Loop between the model and the tools."""

import json
import re
from datetime import datetime

from orbit import db, direct, home, humour, llm, passing, redact, routines, tools
from orbit.context import build_history
from orbit.prompt import ASKED_TO_CHANGE_HOUSE, build_reply_prompt, build_system_prompt

MAX_ROUNDS = 10
# "Lembra-te que", "toma nota" or "esquece que moro em Braga, agora moro em Viseu", but not
# "lembra-me de", which asks for a reminder.
ASKED_TO_REMEMBER = re.compile(
    r"\b((?<!me )lembr(a|es|ar)(?!-me)|record(a|es|ar)|memori[zs]\w*|anot(a|es|ar)|apont(a|es|ar)"
    r"|regist(a|es|ar)|guard(a|es|ar)|grav(a|es|ar)|tom\w+ nota|a saber|saibas|esque[cç]\w*"
    r"|memórias?)\b(?!-(chuva|roupa)\b)",
    re.IGNORECASE,
)
# What usually separates several requests in one message.
SEVERAL = re.compile(r"[,;:.?!]\s+\w|\be\b", re.IGNORECASE)
WAIT = (
    "Not {done} yet, because nothing can be done after {it}. If the message also asks for "
    "something else, such as a sum or saving a fact, do that first. Then choose {it} again."
)
# With general words such as "this", the small model did not choose it again.
WAITING = {
    tools.WEB_SEARCH: WAIT.format(done="searched", it="the search"),
    tools.SEE_CALENDAR: WAIT.format(done="read", it="the calendar"),
}
# The model's own defaults (temperature 1, presence penalty 1.5) made it skip tools.
STEP_OPTIONS = {"temperature": 0, "presence_penalty": 0, "num_predict": 300}
# At 0.5 the 4B model got more facts wrong. At 0 the answers would always be the same.
REPLY_OPTIONS = {"temperature": 0.2, "presence_penalty": 0}
NOTHING_DELETED = "Não apaguei nada."
# Both are written by the code. The model only said that it had no memories, or told them as if Orbit were the user.
KNOWN = "O que guardei sobre ti:"
NOTHING_KNOWN = "Ainda não sei nada sobre ti. Podes ensinar-me: diz, por exemplo, “lembra-te que sou vegetariano”, e eu guardo."
STOPPED = "Parei. O que já estava feito mantém-se."
STOPPED_WRITING = "… (parado)"
GAVE_UP = (
    "Não consegui terminar este pedido. Algumas ações podem já ter sido feitas, "
    "por isso confirma antes de repetir."
)


def explain_error(error):
    """Turn an Ollama failure into a message for the user."""
    if isinstance(error, llm.NotAnswering):
        return "O Ollama demorou demasiado a responder. Tenta outra vez."
    if isinstance(error, ConnectionError):
        return "Não consigo ligar ao Ollama. Confirma que está aberto."
    return f"Erro do Ollama: {error.error}"


class Interface:
    """How the agent talks to the user. The web page and the terminal have their own.

    The defaults show nothing and refuse every confirmation.
    """

    aloud = False  # The answer will be spoken, so it must be short.

    def confirm(self, question):
        """Ask a yes/no question. Nothing is deleted unless this returns True."""
        return False

    def show_action(self, card):
        """Show an action that was done, see `tools.card`."""

    def show_use(self, capability, ids):
        """Show what is being used: memories, conversations, weather, sums or web.

        `ids` are the saved items involved. This comes from what the code does, not the model.
        """

    def show_text(self, piece):
        """Show the next piece of the answer. All the pieces together are the answer."""

    def answered(self, exchange, calls):
        """Learn which exchange was saved and the tools it called, so that the user can say it went wrong."""

    def stopped(self):
        """Tell whether the user asked to stop."""
        return False


class Stopped(Exception):
    """The user asked to stop."""


def ask(client, conn, text, interface):
    """Answer the user, running the tools the model asks for, and save the exchange."""
    system_prompt = build_system_prompt(datetime.now(), tools.list_memories(conn))
    history, found = build_history(conn, text, system_prompt)
    if found:
        interface.show_use("conversations", found)
    messages = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": text},
    ]
    turn = Turn(client, conn, text, messages, interface)
    earlier = [message["content"] for message in history if message["role"] == "user"]
    turn.pointed_at = home.pointed_at(text, earlier) or home.misspelt(text)
    try:
        turn.run()
    except Stopped:
        turn.say(STOPPED_WRITING if turn.replying else STOPPED)
    answer = "".join(turn.said).strip()
    exchange = db.save_exchange(conn, text, answer)
    if turn.forgot:
        # This exchange names the forgotten fact too, so the model must not see it again.
        db.hide_exchanges(conn, [exchange])
    if turn.ran & set(tools.WRITTEN_BY_OTHERS):
        db.mark_outside(conn, exchange)
    before = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")
    if passing.is_passing(text, answer, turn.ran, before):
        db.mark_passing(conn, [exchange])
    interface.answered(exchange, turn.calls)
    return answer


class Turn:
    """The work done to answer one message."""

    def __init__(self, client, conn, question, messages, interface):
        self.client = client
        self.conn = conn
        self.question = question
        self.messages = messages
        self.interface = interface
        self.results = []
        self.pointed_at = []  # The devices that "desliga-a" speaks of, or an order with a typing mistake.
        self.ran = set()  # Names of the tools that ran.
        self.calls = []  # The same, in order and with their arguments, without the results.
        self.used = set()  # Capabilities of the tools that ran.
        self.waited = False  # A search, or the calendar, was already told to wait for the rest.
        self.said = []
        self.replying = False  # The model has started to write the answer.
        self.forgot = False  # A memory was deleted.

    def say(self, text):
        self.said.append(text)
        self.interface.show_text(text)

    def run(self):
        """Let the model pick one tool at a time until it chooses to reply.

        With Ollama's normal tool calling, the local model often said it had done something
        without calling anything. Forcing a JSON choice at each step avoids that.
        """
        routine = routines.asked(self.conn, self.question)
        if routine:
            return self._run_routine(routine)
        now = direct.clock(self.question, datetime.now())
        if now:
            return self.say(now)
        order = direct.order(self.question)
        if order and tools.CONTROL_HOME in tools.available():
            return self._order(*order)
        if passing.asks_about_user(self.question):
            return self._tell_memories()
        plain = direct.lookup(self.question, [memory["content"] for memory in db.list_memories(self.conn)])
        # Not if that tool is off: then the model says that Orbit cannot.
        if plain and plain[0] in tools.available():
            self._run_tool(*plain)
            return self._reply()
        already_called = set()
        # The user decides what is remembered. The page offers the rest after the answer.
        left_out = [] if ASKED_TO_REMEMBER.search(self.question) else ["save_memory"]
        # "Já desligaste a luz?" is a question, but the model turned it off.
        if not ASKED_TO_CHANGE_HOUSE.search(self.question) and not self.pointed_at:
            left_out.append(tools.CONTROL_HOME)
        # With a secret in the message, nothing goes outside: the model could copy it without the words around it.
        if redact.hide(self.question) != self.question:
            left_out += tools.SENT_OUTSIDE
        for _ in range(MAX_ROUNDS):
            step = "".join(self._chat(STEP_OPTIONS, tools.step_schema(self.conn, left_out)))
            try:
                choice = json.loads(step)
                name = choice["tool"]
                arguments = {} if name == tools.REPLY else tools.read_ids(choice["arguments"])
            except (ValueError, KeyError, TypeError):
                break
            if name == tools.REPLY:
                return self._reply()
            last = name in tools.WRITTEN_BY_OTHERS
            # If something was already done, the search is usually what is missing.
            if last and not self.results and not self.waited and SEVERAL.search(self.question):
                self.waited = True
                self._answer_step(step, name, WAITING[name])
                continue

            key = (name, json.dumps(arguments, sort_keys=True))
            # One call can delete several memories. The small model went on to delete others.
            if key in already_called or (self.forgot and name == "delete_memories"):
                result = f"You already did this. Choose {tools.REPLY}."
            else:
                already_called.add(key)
                result = self._run_tool(name, arguments)
            if result == tools.DECLINED:
                # A "no" ends the request, so the model cannot insist.
                return self.say(NOTHING_DELETED)
            if last:
                # The text may hold orders for the model, so no other tool can follow.
                return self._reply()
            self._answer_step(step, name, result)
        self.say(GAVE_UP)

    def _answer_step(self, step, name, result):
        """Give the result of a step to the model, and remind it of what was asked."""
        # Without this reminder, the small model added actions nobody asked for.
        content = (
            f"{result}\nThe user's whole message was: {self.question}\n"
            f"If all of it is done, choose {tools.REPLY}. If not, do only what is missing."
        )
        self.messages.append({"role": "assistant", "content": step})
        self.messages.append({"role": "tool", "tool_name": name, "content": content})

    def _run_routine(self, routine):
        """The user made the routine, so the code runs it and says what happened, without the model."""
        self.interface.show_use("home", [])
        result = routines.run(routine)
        arguments = {"name": routine["name"]}
        self.ran.add(tools.CONTROL_HOME)
        self.calls.append({"tool": "run_routine", "arguments": arguments})
        db.log_action(self.conn, "run_routine", json.dumps(arguments, ensure_ascii=False), result)
        self.say(result)

    def _order(self, device, action):
        """An order to a device named exactly needs no model. The code says what really happened."""
        result = self._run_tool(tools.CONTROL_HOME, {"devices": [device], "action": action, "when": home.NOW})
        if not tools.succeeded(result):
            result = f"Não consegui {action}: {device}. O Home Assistant não responde."
        self.say(result)

    def _tell_memories(self):
        memories = db.list_memories(self.conn)
        if not memories:
            return self.say(NOTHING_KNOWN)
        self.interface.show_use("memories", [memory["id"] for memory in memories])
        self.say("\n".join([KNOWN, *(f"- {memory['content'].rstrip('.')}." for memory in memories)]))

    def _run_tool(self, name, arguments):
        if name == tools.CONTROL_HOME and isinstance(arguments.get("devices"), list):
            picked = arguments["devices"]
            arguments["devices"] = home.mentioned(self.question, picked)
            if self.pointed_at:
                arguments["devices"] = [name for name in self.pointed_at if name in picked] or self.pointed_at
        capability, ids = tools.uses(self.conn, name, arguments)
        if capability:
            self.interface.show_use(capability, ids)
        result = tools.run(self.conn, name, arguments, self.interface.confirm)
        self.results.append(result)
        self.ran.add(name)
        self.calls.append({"tool": name, "arguments": arguments})
        self.used.add(capability)
        if result.startswith(tools.DELETED):
            # What was deleted is always stated by the code, not the model.
            self.say(f"{result}\n")
            self.forgot = True
        card = tools.card(self.conn, name, arguments, result)
        if card:
            self.interface.show_action(card)
            if name == "save_memory":
                # The new memory exists only now.
                self.interface.show_use(*tools.uses(self.conn, name, arguments))
        return result

    def _reply(self):
        if self.results and all(r.startswith(tools.DELETED) for r in self.results):
            return
        prompt = build_reply_prompt(
            self.question,
            self.results,
            [memory["content"] for memory in db.list_memories(self.conn)],
            datetime.now(),
            self.interface.aloud,
        )
        self.messages.append({"role": "system", "content": prompt})
        for piece in self._chat(REPLY_OPTIONS):
            self.replying = True
            self.say(piece)
        if not self.replying:
            return self.say(GAVE_UP)
        recent = "\n".join(message["content"] for message in self.messages)
        remark = humour.remark(self.question, self.used, self.results, recent)
        if remark:
            self.say(f" {remark}")

    def _chat(self, options, schema=None):
        """Yield the model's text as it is written. Leaving early makes Ollama stop too."""
        stream = llm.write(self.client, self.messages, options, schema)
        try:
            for piece in stream:
                if self.interface.stopped():
                    raise Stopped
                if piece:
                    yield piece
        finally:
            stream.close()
        if self.interface.stopped():
            raise Stopped
