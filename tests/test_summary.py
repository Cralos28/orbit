from datetime import datetime

import pytest

from orbit import config, db, summary, tools

NOW = datetime(2026, 12, 28, 14, 20)


def task(title, due_date=None, due_time=None):
    return {"id": 1, "title": title, "due_date": due_date, "due_time": due_time}


@pytest.mark.parametrize(
    "hour, hello", [(5, "Boa noite."), (6, "Bom dia."), (13, "Boa tarde."), (20, "Boa noite.")]
)
def test_greeting_depends_on_the_hour(hour, hello):
    assert summary.greeting(NOW.replace(hour=hour), []).startswith(hello)


def test_greets_by_name_only_if_it_is_known(monkeypatch):
    assert summary.hello(NOW) == "Boa tarde."
    monkeypatch.setattr(config, "USER_NAME", "Ana")
    assert summary.hello(NOW) == "Boa tarde, Ana."


def test_greeting_has_the_tasks_of_today_and_the_late_ones():
    tasks = [
        task("Renda", "2026-12-20"),
        task("Lixo", "2026-12-28", "07:00"),
        task("Dentista", "2026-12-28", "15:30"),
        task("Pão", "2026-12-28"),
        task("Amanhã", "2026-12-29"),
        task("Sem data"),
    ]
    assert summary.greeting(NOW, tasks) == (
        "Boa tarde. Hoje ainda tens “Dentista” às 15:30 e “Pão”. Em atraso: “Renda” e “Lixo”."
    )


def test_greeting_shortens_long_lists_and_says_when_there_is_nothing():
    late = [task(str(n), "2026-12-01") for n in range(5)]
    assert summary.greeting(NOW, late).endswith("Em atraso: “0”, “1”, “2” e mais 2.")
    assert summary.greeting(NOW, [task("x")]) == "Boa tarde. Não tens nada marcado para hoje."


def test_recent_actions_come_from_the_log(conn):
    def run(name, accept=True, **arguments):
        tools.run(conn, name, arguments, lambda question: accept)

    run("create_task", title="Luz: casa")
    run("complete_task", task_id=1)
    run("reopen_task", task_id=1)
    run("complete_task", task_id=9)  # An error.
    run("list_tasks")
    run("calculate", expression="2+2")
    run("delete_tasks", accept=False, task_ids=[1])
    run("delete_tasks", task_ids=[1])
    actions = summary.recent_actions(conn)
    assert [action["text"] for action in actions] == [
        "Apaguei “Luz: casa”",
        "Calculei 2+2 = 4",
        "Reabri “Luz: casa”",
        "Concluí “Luz: casa”",
        "Criei “Luz: casa”",
    ]
    assert len(actions[0]["at"]) == len("2026-12-28 14:20")
    assert len(summary.recent_actions(conn, limit=2)) == 2


def test_forgotten_memories_are_not_shown(conn):
    tools.run(conn, "save_memory", {"content": "Gosta de chá"}, None)
    assert summary.recent_actions(conn)[0]["text"] == "Guardei “Gosta de chá”"
    tools.run(conn, "delete_memories", {"memory_ids": [1]}, lambda question: True)
    assert [a["text"] for a in summary.recent_actions(conn)] == ["Esqueci o que pediste"]
