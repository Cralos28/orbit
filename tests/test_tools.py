from datetime import date, timedelta

import pytest

from orbit import db, tools

TOMORROW = (date.today() + timedelta(days=1)).isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def test_create_list_and_complete_task(conn):
    tools.run(conn, "create_task", {"title": "Ligar ao dentista"})
    tools.run(conn, "create_task", {"title": " Pagar a luz ", "due_date": TOMORROW})
    assert db.open_tasks(conn) == [
        {"id": 2, "title": "Pagar a luz", "due_date": TOMORROW},
        {"id": 1, "title": "Ligar ao dentista", "due_date": None},
    ]
    assert "Pagar a luz" in tools.run(conn, "complete_task", {"task_id": 2})
    assert [t["id"] for t in db.open_tasks(conn)] == [1]
    assert tools.run(conn, "complete_task", {"task_id": 2}).startswith("Error")


@pytest.mark.parametrize(
    "name, arguments",
    [
        ("create_task", {"title": "  "}),
        ("create_task", {"title": "x", "due_date": "sexta"}),
        ("create_task", {"title": "x", "due_date": "2027-02-30"}),
        ("create_task", {"title": "x", "due_date": YESTERDAY}),
        ("create_task", {}),
        ("create_task", {"title": "x", "colour": "red"}),
        ("complete_task", {"task_id": 99}),
        ("complete_task", {"task_id": "abc"}),
        ("save_memory", {"content": ""}),
        ("delete_everything", {}),
    ],
)
def test_bad_calls_return_an_error_and_change_nothing(conn, name, arguments):
    assert tools.run(conn, name, arguments).startswith("Error")
    assert db.open_tasks(conn) == []
    assert db.list_memories(conn) == []


def test_memories_are_saved_once(conn):
    for _ in range(2):
        tools.run(conn, "save_memory", {"content": "É alérgico a amendoim"})
    assert db.list_memories(conn) == ["É alérgico a amendoim"]


def test_tool_that_requires_confirmation_does_not_run(conn, monkeypatch):
    monkeypatch.setitem(tools.TOOLS["save_memory"], "requires_confirmation", True)
    result = tools.run(conn, "save_memory", {"content": "x"})
    assert "confirmation" in result
    assert db.list_memories(conn) == []


def schema_options(conn):
    return {
        option["properties"]["tool"]["const"]: option["properties"]["arguments"]
        for option in tools.step_schema(conn)["anyOf"]
    }


def test_model_must_choose_every_parameter_or_reply(conn):
    db.create_task(conn, "Luz")
    options = schema_options(conn)
    assert set(options) == {*tools.TOOLS, tools.REPLY}
    assert options["create_task"]["required"] == ["title", "due_date"]


def test_only_open_tasks_can_be_completed(conn):
    assert "complete_task" not in schema_options(conn)
    db.create_task(conn, "Luz")
    db.create_task(conn, "Dentista")
    db.complete_task(conn, 1)
    assert schema_options(conn)["complete_task"]["properties"]["task_id"] == {"enum": [2]}
