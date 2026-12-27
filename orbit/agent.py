"""Loop between the model and the tools."""

import json
from datetime import datetime

from orbit import config, db, tools
from orbit.prompt import build_reply_prompt, build_system_prompt

MAX_ROUNDS = 5
# The model's own defaults (temperature 1, presence penalty 1.5) made it skip tools.
STEP_OPTIONS = {"temperature": 0, "presence_penalty": 0, "num_predict": 300}
REPLY_OPTIONS = {"temperature": 0.5, "presence_penalty": 0}
NOTHING_DELETED = "Não apaguei nada."
GAVE_UP = (
    "Não consegui terminar este pedido. Algumas ações podem já ter sido feitas, "
    "por isso confirma antes de repetir."
)


def explain_error(error):
    """Turn an Ollama failure into a message for the user."""
    if isinstance(error, ConnectionError):
        return "Não consigo ligar ao Ollama. Confirma que está aberto."
    return f"Erro do Ollama: {error.error}"


def ask(client, conn, text, confirm, on_action=lambda card: None):
    """Answer the user, running the tools the model asks for, and save the exchange.

    `confirm` asks the user a yes/no question before anything is deleted.
    `on_action` receives a card for each action done, see `tools.card`.
    """
    messages = [
        {
            "role": "system",
            "content": build_system_prompt(
                datetime.now(),
                tools.list_memories(conn),
                tools.list_tasks(conn),
                tools.list_completed(conn),
            ),
        },
        *db.recent_messages(conn, config.HISTORY_LIMIT),
        {"role": "user", "content": text},
    ]
    used = set()
    answer = _run_loop(client, conn, messages, confirm, used, on_action)
    db.save_exchange(conn, text, answer)
    if "delete_memories" in used:
        # This exchange names the forgotten fact too, so the model must not see it again.
        db.cut_history(conn)
    return answer


def _run_loop(client, conn, messages, confirm, used, on_action):
    """Let the model pick one tool at a time until it chooses to reply.

    With Ollama's normal tool calling, the local model often said "Criei a tarefa"
    without calling anything. Forcing a JSON choice at each step avoids that.
    """
    already_called = set()
    results = []
    for _ in range(MAX_ROUNDS):
        step = _chat(client, messages, STEP_OPTIONS, tools.step_schema(conn))
        try:
            choice = json.loads(step)
            name, arguments = choice["tool"], dict(choice["arguments"])
        except (ValueError, KeyError, TypeError):
            return _give_up(results)
        if name == tools.REPLY:
            return _reply(client, messages, results)

        key = (name, json.dumps(arguments, sort_keys=True))
        if key in already_called:
            result = f"You already did this. Choose {tools.REPLY}."
        else:
            already_called.add(key)
            result = tools.run(conn, name, arguments, confirm)
            results.append(result)
            if tools.succeeded(result):
                used.add(name)
            card = tools.card(conn, name, arguments, result)
            if card:
                on_action(card)
        messages.append({"role": "assistant", "content": step})
        messages.append({"role": "tool", "tool_name": name, "content": result})
        if result == tools.DECLINED:
            # A "no" ends the request, so the model cannot insist.
            return "\n".join([*_deleted(results), NOTHING_DELETED])
    return _give_up(results)


def _reply(client, messages, results):
    """Write the answer. What was deleted is always stated by the code, not the model."""
    deleted = _deleted(results)
    if deleted and len(deleted) == len(results):
        return "\n".join(deleted)
    messages.append({"role": "system", "content": build_reply_prompt(results)})
    return "\n".join([*deleted, _chat(client, messages, REPLY_OPTIONS) or GAVE_UP])


def _chat(client, messages, options, schema=None):
    response = client.chat(
        model=config.MODEL,
        messages=messages,
        format=schema,
        options=options,
        think=False,
    )
    return response.message.content


def _give_up(results):
    return "\n".join([*_deleted(results), GAVE_UP])


def _deleted(results):
    return [result for result in results if result.startswith(tools.DELETED)]
