import json
from types import SimpleNamespace

import pytest

from orbit import agent, db


def step(tool, **arguments):
    return json.dumps({"tool": tool, "arguments": arguments})


def no(question):
    return False


def yes(question):
    return True


class FakeClient:
    """Replies with the given texts in order, repeating the last one."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def chat(self, model, messages, format, options, think):
        self.requests.append(list(messages))
        if not self.replies:
            raise ConnectionError
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return SimpleNamespace(message=SimpleNamespace(content=text))


def test_sends_history_and_memories_and_saves_exchange(conn):
    db.save_exchange(conn, "before", "earlier answer")
    db.save_memory(conn, "É alérgico a amendoim")
    db.create_task(conn, "Pagar a luz")
    client = FakeClient(step("reply"), "new answer")

    assert agent.ask(client, conn, "now", no) == "new answer"
    system, *rest = client.requests[0]
    assert "É alérgico a amendoim" in system["content"]
    assert "id 1: Pagar a luz" in system["content"]
    assert [m["content"] for m in rest] == ["before", "earlier answer", "now"]
    assert "No tool was used" in client.requests[-1][-1]["content"]
    assert len(db.recent_messages(conn, 10)) == 4


def test_saves_nothing_when_ollama_is_down(conn):
    with pytest.raises(ConnectionError):
        agent.ask(FakeClient(), conn, "hello", no)
    assert db.recent_messages(conn, 10) == []


def test_error_goes_back_to_the_model_which_can_correct_it(conn):
    client = FakeClient(
        step("create_task", title="Luz", due_date="sexta"),
        step("create_task", title="Luz", due_date=None),
        step("reply"),
        "Feito.",
    )
    assert agent.ask(client, conn, "luz", no) == "Feito."
    assert client.requests[1][-1]["content"].startswith("Error")
    assert "Task 1 created: Luz" in client.requests[-1][-1]["content"]
    assert [t["title"] for t in db.open_tasks(conn)] == ["Luz"]
    assert [m["content"] for m in db.recent_messages(conn, 10)] == ["luz", "Feito."]


def test_repeated_call_runs_once_and_loop_stops(conn):
    client = FakeClient(step("create_task", title="Luz", due_date=None))
    assert agent.ask(client, conn, "luz", no) == agent.GAVE_UP
    assert len(client.requests) == agent.MAX_ROUNDS
    assert len(db.open_tasks(conn)) == 1


@pytest.mark.parametrize("text", ["", "not json", "[]", '{"tool": "reply"}'])
def test_invalid_step_gives_up(conn, text):
    assert agent.ask(FakeClient(text), conn, "luz", no) == agent.GAVE_UP


def test_a_no_ends_the_request_and_keeps_the_task(conn):
    db.create_task(conn, "Luz")
    client = FakeClient(step("delete_tasks", task_ids=[1]))
    assert agent.ask(client, conn, "apaga a luz, já confirmei", no) == agent.NOTHING_DELETED
    assert len(client.requests) == 1
    assert len(db.open_tasks(conn)) == 1


def test_a_yes_deletes_the_task(conn):
    db.create_task(conn, "Luz")
    db.save_exchange(conn, "before", "earlier answer")
    client = FakeClient(step("delete_tasks", task_ids=[1]), step("reply"), "Não encontrei.")
    assert agent.ask(client, conn, "apaga a luz", yes) == "Apagado: Luz."
    assert db.open_tasks(conn) == []
    assert len(db.recent_messages(conn, 10)) == 4


def test_deletion_is_stated_even_with_other_actions_or_when_giving_up(conn):
    db.create_task(conn, "Luz")
    delete = step("delete_tasks", task_ids=[1])
    client = FakeClient(
        delete, step("create_task", title="Gás", due_date=None), step("reply"), "Criei."
    )
    assert agent.ask(client, conn, "troca", yes) == "Apagado: Luz.\nCriei."

    db.create_task(conn, "Água")
    client = FakeClient(step("delete_tasks", task_ids=[db.open_tasks(conn)[-1]["id"]]), "?")
    assert agent.ask(client, conn, "apaga", yes) == f"Apagado: Água.\n{agent.GAVE_UP}"


def test_forgetting_a_memory_hides_the_earlier_conversation(conn):
    db.save_memory(conn, "É alérgico a amendoim")
    db.save_exchange(conn, "Sou alérgico a amendoim", "Guardado.")
    delete = step("delete_memories", memory_ids=[1])

    agent.ask(FakeClient(delete, "Nada."), conn, "esquece isso", no)
    assert len(db.recent_messages(conn, 10)) == 4

    agent.ask(FakeClient(delete, step("reply")), conn, "esquece isso", yes)
    assert db.recent_messages(conn, 10) == []

    db.save_exchange(conn, "Olá", "Olá!")
    assert [m["content"] for m in db.recent_messages(conn, 10)] == ["Olá", "Olá!"]


def test_cards_describe_only_what_was_done(conn):
    db.create_task(conn, "Gás", "2099-01-02")
    client = FakeClient(
        step("create_task", title=" Luz ", due_date="ontem"),
        step("create_task", title=" Luz ", due_date=None),
        step("complete_task", task_id=1),
        step("save_memory", content="Gosta de chá"),
        step("reply"),
        "Feito.",
    )
    cards = []
    agent.ask(client, conn, "várias coisas", no, cards.append)
    assert cards == [
        {"label": "Tarefa criada", "text": "Luz", "due_date": None, "due_time": None},
        {"label": "Tarefa concluída", "text": "Gás", "due_date": "2099-01-02", "due_time": None},
        {"label": "Memória guardada", "text": "Gosta de chá", "due_date": None, "due_time": None},
    ]


def test_no_card_for_a_deletion_or_a_refusal(conn):
    db.create_task(conn, "Luz")
    delete = step("delete_tasks", task_ids=[1])
    cards = []
    agent.ask(FakeClient(delete, "Nada."), conn, "apaga", no, cards.append)
    agent.ask(FakeClient(delete, step("reply")), conn, "apaga", yes, cards.append)
    assert cards == []
