from datetime import date, timedelta

import pytest

from orbit import db, tools

TOMORROW = (date.today() + timedelta(days=1)).isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def unexpected_confirm(question):
    raise AssertionError("no confirmation expected")


def run(conn, name, arguments):
    return tools.run(conn, name, arguments, unexpected_confirm)


def test_create_list_and_complete_task(conn):
    run(conn, "create_task", {"title": "Ligar ao dentista"})
    run(conn, "create_task", {"title": " Pagar a luz ", "due_date": TOMORROW})
    assert db.open_tasks(conn) == [
        {"id": 2, "title": "Pagar a luz", "due_date": TOMORROW},
        {"id": 1, "title": "Ligar ao dentista", "due_date": None},
    ]
    assert "Pagar a luz" in run(conn, "complete_task", {"task_id": 2})
    assert [t["id"] for t in db.open_tasks(conn)] == [1]
    assert run(conn, "complete_task", {"task_id": 2}).startswith("Error")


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
    assert run(conn, name, arguments).startswith("Error")
    assert db.open_tasks(conn) == []
    assert db.list_memories(conn) == []


def test_memories_are_saved_once(conn):
    for _ in range(2):
        run(conn, "save_memory", {"content": "É alérgico a amendoim"})
    assert db.list_memories(conn) == [{"id": 1, "content": "É alérgico a amendoim"}]


def test_delete_asks_with_the_real_titles_and_deletes_only_those(conn):
    for title in ("Luz", "Dentista", "Plantas"):
        db.create_task(conn, title)
    db.complete_task(conn, 2)
    questions = []

    def confirm(question):
        questions.append(question)
        return True

    result = tools.run(conn, "delete_tasks", {"task_ids": [1, 2, 1]}, confirm)
    assert questions == ["Apagar estas tarefas?\n  - Luz\n  - Dentista"]
    assert result == "Apagado: Luz; Dentista."
    assert [t["title"] for t in db.open_tasks(conn)] == ["Plantas"]
    assert db.completed_tasks(conn) == []


@pytest.mark.parametrize("answer", [False, None, "sim", "não"])
def test_nothing_is_deleted_without_a_clear_yes(conn, answer):
    db.create_task(conn, "Luz")
    db.save_memory(conn, "Gosta de chá")
    for name, arguments in [
        ("delete_tasks", {"task_ids": [1]}),
        ("delete_memories", {"memory_ids": [1]}),
    ]:
        assert tools.run(conn, name, arguments, lambda q: answer) == tools.DECLINED
    assert len(db.open_tasks(conn)) == len(db.list_memories(conn)) == 1


@pytest.mark.parametrize("ids", [[], [1, 99], "1", None])
def test_invalid_delete_never_asks(conn, ids):
    db.create_task(conn, "Luz")
    result = tools.run(conn, "delete_tasks", {"task_ids": ids}, unexpected_confirm)
    assert result.startswith("Error")
    assert len(db.open_tasks(conn)) == 1


def test_delete_memory(conn):
    db.save_memory(conn, "Gosta de chá")
    tools.run(conn, "delete_memories", {"memory_ids": [1]}, lambda q: True)
    assert db.list_memories(conn) == []


def test_deleted_memory_leaves_no_trace_in_the_log(conn):
    content = 'Diz "olá" à Rita'
    run(conn, "save_memory", {"content": content})
    run(conn, "save_memory", {"content": "Gosta de chá"})
    run(conn, "list_memories", {})
    result = tools.run(conn, "delete_memories", {"memory_ids": [1]}, lambda q: True)
    assert result == f"Apagado: {content}."
    log = str(conn.execute("SELECT arguments, result FROM actions").fetchall())
    assert "Rita" not in log
    assert "Gosta de chá" in log


def test_every_delete_tool_asks_first():
    for name, tool in tools.TOOLS.items():
        if name.startswith("delete"):
            assert tool["confirmation"], name


def test_reopen_task(conn):
    db.create_task(conn, "Luz")
    run(conn, "complete_task", {"task_id": 1})
    assert "open again" in run(conn, "reopen_task", {"task_id": 1})
    assert [t["title"] for t in db.open_tasks(conn)] == ["Luz"]
    assert run(conn, "reopen_task", {"task_id": 1}).startswith("Error")


def test_actions_are_logged_including_refusals_and_errors(conn):
    run(conn, "create_task", {"title": "Luz"})
    tools.run(conn, "delete_tasks", {"task_ids": [1]}, lambda q: False)
    run(conn, "complete_task", {"task_id": 9})
    rows = conn.execute("SELECT tool, arguments, result FROM actions").fetchall()
    assert [row[0] for row in rows] == ["create_task", "delete_tasks", "complete_task"]
    assert rows[1][1:] == ('{"task_ids": [1]}', tools.DECLINED)
    assert rows[2][2].startswith("Error")


def schema_options(conn):
    return {
        option["properties"]["tool"]["const"]: option["properties"]["arguments"]
        for option in tools.step_schema(conn)["anyOf"]
    }


def test_model_must_choose_every_parameter_or_reply(conn):
    db.create_task(conn, "Luz")
    db.create_task(conn, "Feita")
    db.complete_task(conn, 2)
    db.save_memory(conn, "Gosta de chá")
    options = schema_options(conn)
    assert set(options) == {*tools.TOOLS, tools.REPLY}
    assert options["create_task"]["required"] == ["title", "due_date"]


def test_only_existing_ids_can_be_chosen(conn):
    assert not {"complete_task", "reopen_task", "delete_tasks", "delete_memories"} & set(
        schema_options(conn)
    )
    db.create_task(conn, "Luz")
    db.create_task(conn, "Dentista")
    db.complete_task(conn, 1)
    assert schema_options(conn)["complete_task"]["properties"]["task_id"] == {"enum": [2]}
    assert schema_options(conn)["delete_tasks"]["properties"]["task_ids"] == {
        "type": "array",
        "items": {"enum": [2, 1]},
        "minItems": 1,
    }
