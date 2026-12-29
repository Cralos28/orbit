"""Loop between the model and the tools."""

import json
import re
from datetime import datetime

import httpx

from orbit import config, db, tools
from orbit.context import build_history
from orbit.prompt import build_reply_prompt, build_system_prompt

MAX_ROUNDS = 10
# "Se chover" and "vê se chove", but not "ela se chama" or "lembra-se".
CONDITION = re.compile(r"(^|[,;:.?!]\s*|\b(e|mas|só|vê|ver)\s+)se\b|\bcaso\b", re.IGNORECASE)
# "Já comprei", but not "já não preciso".
ALREADY_DONE = re.compile(r"\bjá\s+(?!não\b)\w", re.IGNORECASE)
# "Lembra-te que", "toma nota" or "esquece que moro em Braga, agora moro em Viseu", but not
# "lembra-me de", which asks for a task.
ASKED_TO_REMEMBER = re.compile(
    r"\b(lembr(a|es|ar)|record(a|es|ar)|memori[zs]\w*|anot(a|es|ar)|apont(a|es|ar)"
    r"|regist(a|es|ar)|guard(a|es|ar)|grav(a|es|ar)|tom\w+ nota|a saber|saibas|esque[cç]\w*"
    r"|memórias?)\b(?!-(me de|chuva|roupa)\b)",
    re.IGNORECASE,
)
# What the user usually does, or a date that comes every year: "trabalho aos sábados", "faz anos a".
ROUTINE = re.compile(
    r"\b(às|aos|todas as|todos os) (segundas|terças|quartas|quintas|sextas|sábados|domingos|dias)\b"
    r"|\bao (sábado|domingo)\b|\bcostumo\b|\b(faço|faz|fazem) anos\b|\baniversário\b.*\bé a\b",
    re.IGNORECASE,
)
# "Tenho de levar o lixo às terças" and "levar o lixo às terças" do ask for a task.
ASKED_FOR_TASK = re.compile(
    r"^\w+[aei]r\b|\bte(nho|mos) (de|que)\b|\bprecis|\blembr|\bavis|\bcri(a|es|ar)\b|\bmarc(a|es|ar)\b"
    r"|\bapont(a|es|ar)\b|\banot(a|es|ar)\b|\btarefas?\b|\besque[cç]",
    re.IGNORECASE,
)
# What usually separates several requests in one message.
SEVERAL = re.compile(r"[,;:.?!]\s+\w|\be\b", re.IGNORECASE)
CHECK_CONDITION = (
    "Not done yet, because the message has a condition. If a tool can tell whether it is true, use "
    "that tool first. If not, or if this step does not depend on it, choose the same again."
)
COMPLETE_FIRST = (
    "Not deleted yet, because the user says that something is already done. Use complete_task for "
    "what they did. Delete only what they no longer need, by choosing it again."
)
SEARCH_LAST = (
    "Not searched yet, because nothing can be done after a search. If the message also asks for "
    "something else, such as a task, do that first. Then choose the search again."
)
# The model's own defaults (temperature 1, presence penalty 1.5) made it skip tools.
STEP_OPTIONS = {"temperature": 0, "presence_penalty": 0, "num_predict": 300}
# At 0.5 the 4B model got more facts wrong. At 0 the answers would always be the same.
REPLY_OPTIONS = {"temperature": 0.2, "presence_penalty": 0}
NOTHING_DELETED = "Não apaguei nada."
STOPPED = "Parei. O que já estava feito mantém-se."
STOPPED_WRITING = "… (parado)"
GAVE_UP = (
    "Não consegui terminar este pedido. Algumas ações podem já ter sido feitas, "
    "por isso confirma antes de repetir."
)


def explain_error(error):
    """Turn an Ollama failure into a message for the user."""
    if isinstance(error, ConnectionError):
        return "Não consigo ligar ao Ollama. Confirma que está aberto."
    return f"Erro do Ollama: {error.error}"


def _not_asked(question):
    """Return the tools the model cannot choose, because it used them when nobody asked."""
    left_out = set()
    if not ASKED_TO_REMEMBER.search(question):
        # The user decides what is remembered. The page offers the rest after the answer.
        left_out.add("save_memory")
    routine = ROUTINE.search(question) and not ASKED_FOR_TASK.search(question)
    if routine and not SEVERAL.search(question):
        # Without create_task alone, the small model completed another task instead.
        left_out.update(("create_task", "complete_task", "reopen_task", "delete_tasks"))
    return left_out


class Interface:
    """How the agent talks to the user. The web page and the terminal have their own.

    The defaults show nothing and refuse every confirmation.
    """

    def confirm(self, question):
        """Ask a yes/no question. Nothing is deleted unless this returns True."""
        return False

    def show_action(self, card):
        """Show an action that was done, see `tools.card`."""

    def show_use(self, capability, ids):
        """Show what is being used: tasks, memories, conversations, weather, sums or web.

        `ids` are the saved items involved. This comes from what the code does, not the model.
        """

    def show_text(self, piece):
        """Show the next piece of the answer. All the pieces together are the answer."""

    def stopped(self):
        """Tell whether the user asked to stop."""
        return False


class Stopped(Exception):
    """The user asked to stop."""


def ask(client, conn, text, interface):
    """Answer the user, running the tools the model asks for, and save the exchange."""
    system_prompt = build_system_prompt(
        datetime.now(),
        tools.list_memories(conn),
        tools.list_tasks(conn),
        tools.list_completed(conn),
    )
    history, found = build_history(conn, text, system_prompt)
    if found:
        interface.show_use("conversations", found)
    messages = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": text},
    ]
    turn = Turn(client, conn, text, messages, interface)
    try:
        turn.run()
    except Stopped:
        turn.say(STOPPED_WRITING if turn.replying else STOPPED)
    answer = "".join(turn.said).strip()
    db.save_exchange(conn, text, answer)
    if turn.forgot:
        # This exchange names the forgotten fact too, so the model must not see it again.
        db.cut_history(conn)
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
        self.warnings = set()  # Reasons already given to make a step wait.
        self.said = []
        self.replying = False  # The model has started to write the answer.
        self.forgot = False  # A memory was deleted.
        self.deleted_with = set()  # Tools that already deleted something.

    def say(self, text):
        self.said.append(text)
        self.interface.show_text(text)

    def run(self):
        """Let the model pick one tool at a time until it chooses to reply.

        With Ollama's normal tool calling, the local model often said "Criei a tarefa"
        without calling anything. Forcing a JSON choice at each step avoids that.
        """
        already_called = set()
        left_out = _not_asked(self.question)
        for _ in range(MAX_ROUNDS):
            step = "".join(self._chat(STEP_OPTIONS, tools.step_schema(self.conn, left_out)))
            try:
                choice = json.loads(step)
                name, arguments = choice["tool"], tools.read_ids(choice["arguments"])
            except (ValueError, KeyError, TypeError):
                break
            if name == tools.REPLY:
                return self._reply()
            warning = self._too_soon(name)
            if warning:
                self._answer_step(step, name, warning)
                continue

            key = (name, json.dumps(arguments, sort_keys=True))
            if name in self.deleted_with:
                # One call can delete several items. The small model went on to delete others.
                key = name
                already_called.add(key)
            if key in already_called:
                result = f"You already did this. Choose {tools.REPLY}."
            else:
                already_called.add(key)
                result = self._run_tool(name, arguments)
            if result == tools.DECLINED:
                # A "no" ends the request, so the model cannot insist.
                return self.say(NOTHING_DELETED)
            if name == tools.WEB_SEARCH:
                # The pages may hold orders for the model, so no other tool can follow.
                return self._reply()
            self._answer_step(step, name, result)
        self.say(GAVE_UP)

    def _too_soon(self, name):
        """Return why a step has to wait, or None. Each reason is given only once."""
        if name == tools.WEB_SEARCH and SEVERAL.search(self.question):
            warning = SEARCH_LAST
        elif name == "create_task" and not self.results and CONDITION.search(self.question):
            warning = CHECK_CONDITION
        elif name == "delete_tasks" and ALREADY_DONE.search(self.question):
            warning = COMPLETE_FIRST
        else:
            return None
        if warning in self.warnings:
            return None
        self.warnings.add(warning)
        return warning

    def _answer_step(self, step, name, result):
        """Give the result of a step to the model, and remind it of what was asked."""
        # Without this reminder, the small model added actions nobody asked for.
        content = (
            f"{result}\nThe user's whole message was: {self.question}\n"
            f"If all of it is done, choose {tools.REPLY}. If not, do only what is missing."
        )
        self.messages.append({"role": "assistant", "content": step})
        self.messages.append({"role": "tool", "tool_name": name, "content": content})

    def _run_tool(self, name, arguments):
        capability, ids = tools.uses(self.conn, name, arguments)
        if capability:
            self.interface.show_use(capability, ids)
        result = tools.run(self.conn, name, arguments, self.interface.confirm)
        self.results.append(result)
        if result.startswith(tools.DELETED):
            # What was deleted is always stated by the code, not the model.
            self.say(f"{result}\n")
            self.forgot = self.forgot or name == "delete_memories"
            self.deleted_with.add(name)
        card = tools.card(self.conn, name, arguments, result)
        if card:
            self.interface.show_action(card)
            if name in ("create_task", "save_memory"):
                # The new item exists only now.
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
        )
        self.messages.append({"role": "system", "content": prompt})
        for piece in self._chat(REPLY_OPTIONS):
            self.replying = True
            self.say(piece)
        if not self.replying:
            self.say(GAVE_UP)

    def _chat(self, options, schema=None):
        """Yield the model's text as it is written. Leaving early makes Ollama stop too."""
        stream = self.client.chat(
            model=config.MODEL,
            messages=self.messages,
            format=schema,
            options={**options, "num_ctx": config.CONTEXT_TOKENS},
            think=False,
            stream=True,
        )
        try:
            for part in stream:
                if self.interface.stopped():
                    raise Stopped
                if part.message.content:
                    yield part.message.content
        except httpx.TransportError as error:
            # When streaming, the Ollama library does not turn this into a ConnectionError.
            raise ConnectionError(str(error)) from None
        finally:
            stream.close()
        if self.interface.stopped():
            raise Stopped
