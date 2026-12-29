from datetime import datetime

import pytest

from orbit import config, db, summary, tools

NOW = datetime(2026, 12, 28, 14, 20)


@pytest.mark.parametrize(
    "hour, hello", [(5, "Boa noite."), (6, "Bom dia."), (13, "Boa tarde."), (20, "Boa noite.")]
)
def test_greeting_depends_on_the_hour(hour, hello):
    assert summary.hello(NOW.replace(hour=hour)) == hello


def test_greets_by_name_only_if_it_is_known(monkeypatch):
    assert summary.hello(NOW) == "Boa tarde."
    monkeypatch.setattr(config, "USER_NAME", "Ana")
    assert summary.hello(NOW) == "Boa tarde, Ana."


def test_recent_actions_come_from_the_log(conn):
    def run(name, accept=True, **arguments):
        tools.run(conn, name, arguments, lambda question: accept)

    db.log_action(conn, "create_task", '{"title": "Luz"}', "Task 1 created: Luz.")  # From old versions.
    run("save_memory", content="Gosta de chá")
    run("list_memories")
    run("calculate", expression="1/0")  # An error.
    run("calculate", expression="2+2")
    run("delete_memories", accept=False, memory_ids=[1])
    actions = summary.recent_actions(conn)
    assert [action["text"] for action in actions] == [
        "Calculei 2+2 = 4",
        "Guardei “Gosta de chá”",
    ]
    assert len(actions[0]["at"]) == len("2026-12-28 14:20")
    assert len(summary.recent_actions(conn, limit=1)) == 1


def test_forgotten_memories_are_not_shown(conn):
    tools.run(conn, "save_memory", {"content": "Gosta de chá"}, None)
    assert summary.recent_actions(conn)[0]["text"] == "Guardei “Gosta de chá”"
    tools.run(conn, "delete_memories", {"memory_ids": [1]}, lambda question: True)
    assert [a["text"] for a in summary.recent_actions(conn)] == ["Esqueci o que pediste"]
