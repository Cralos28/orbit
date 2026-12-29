from datetime import date, datetime, timedelta

import pytest

from orbit import config, db, tools, weather

TOMORROW = (date.today() + timedelta(days=1)).isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def unexpected_confirm(question):
    raise AssertionError("no confirmation expected")


def run(conn, name, arguments):
    return tools.run(conn, name, arguments, unexpected_confirm)


def test_create_list_and_complete_task(conn):
    run(conn, "create_task", {"title": "Ligar ao dentista"})
    run(conn, "create_task", {"title": " Pagar a luz ", "due_date": TOMORROW, "due_time": None})
    assert db.open_tasks(conn) == [
        {"id": 2, "title": "Pagar a luz", "due_date": TOMORROW, "due_time": None},
        {"id": 1, "title": "Ligar ao dentista", "due_date": None, "due_time": None},
    ]
    assert "Pagar a luz" in run(conn, "complete_task", {"task_id": 2})
    assert [t["id"] for t in db.open_tasks(conn)] == [1]
    assert run(conn, "complete_task", {"task_id": 2}).startswith("Error")


@pytest.mark.parametrize(
    "name, arguments",
    [
        ("create_task", {"title": "  "}),
        ("create_task", {"title": "x", "due_date": "um dia"}),
        ("create_task", {"title": "x", "due_date": "2027-02-30", "due_time": None}),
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
        for option in tools.step_schema(conn, may_save=True)["anyOf"]
    }


def test_model_must_choose_every_parameter_or_reply(conn):
    db.create_task(conn, "Luz")
    db.create_task(conn, "Feita")
    db.complete_task(conn, 2)
    db.save_memory(conn, "Gosta de chá")
    options = schema_options(conn)
    assert set(options) == {*tools.available(), tools.REPLY}
    assert options["create_task"]["required"] == [
        "title",
        "due_date",
        "due_time",
        "in_minutes",
    ]


def test_only_existing_items_can_be_chosen_by_name(conn):
    assert not {"complete_task", "reopen_task", "delete_tasks", "delete_memories"} & set(
        schema_options(conn)
    )
    db.create_task(conn, "Luz")
    db.create_task(conn, "Dentista")
    db.complete_task(conn, 1)
    assert schema_options(conn)["complete_task"]["properties"]["task_id"] == {"enum": ["Dentista (id 2)"]}
    assert schema_options(conn)["delete_tasks"]["properties"]["task_ids"] == {
        "type": "array",
        "items": {"enum": ["Dentista (id 2)", "Luz (id 1)"]},
        "minItems": 1,
    }


def test_names_picked_by_the_model_become_ids():
    assert tools.read_ids({"task_id": "Ver (id 9) do João (id 2)"}) == {"task_id": 2}
    assert tools.read_ids({"memory_ids": ["Tem um gato (id 3)", 4]}) == {"memory_ids": [3, 4]}
    assert tools.read_ids({"title": "Rever (id 5)"}) == {"title": "Rever (id 5)"}


@pytest.fixture
def at_18h(monkeypatch):
    monkeypatch.setattr(tools, "_now", lambda: datetime(2026, 12, 27, 18, 5, 30))


@pytest.mark.parametrize(
    "due_date, due_time, alert",
    [
        ("2026-12-27", "18:05", "domingo, 27 de dezembro de 2026 at 18:05"),
        ("2026-12-28", "9:00", "segunda-feira, 28 de dezembro de 2026 at 09:00"),
        ("sexta-feira", "15:30", "sexta-feira, 1 de janeiro de 2027 at 15:30"),
        ("2026-12-28", None, f"segunda-feira, 28 de dezembro de 2026 at {config.REMINDER_TIME}"),
        ("2026-12-27", None, "no alert"),
        (None, None, "no alert"),
        (None, "19:00", "domingo, 27 de dezembro de 2026 at 19:00"),
        (None, "07:00", "segunda-feira, 28 de dezembro de 2026 at 07:00"),
    ],
)
def test_result_states_the_alert(conn, at_18h, due_date, due_time, alert):
    arguments = {"title": "Luz", "due_date": due_date, "due_time": due_time}
    assert alert in run(conn, "create_task", arguments)


@pytest.mark.parametrize(
    "due_date, due_time",
    [("2026-12-27", "18:04"), ("2026-12-28", "25:00"), ("2026-12-28", "nove")],
)
def test_bad_times_are_refused(conn, at_18h, due_date, due_time):
    arguments = {"title": "Luz", "due_date": due_date, "due_time": due_time}
    assert run(conn, "create_task", arguments).startswith("Error")
    assert db.open_tasks(conn) == []


def test_task_for_today_after_the_usual_hour_does_not_alert(conn, at_18h):
    run(conn, "create_task", {"title": "Luz", "due_date": "2026-12-27"})
    assert db.due_alerts(conn, datetime(2026, 12, 29), "09:00") == []


@pytest.mark.parametrize(
    "minutes, alert", [(45, "domingo, 27 de dezembro de 2026 at 18:50"), (360, "segunda-feira, 28 de dezembro de 2026 at 00:05")]
)
def test_minutes_from_now_are_added_by_the_code(conn, at_18h, minutes, alert):
    assert alert in run(conn, "create_task", {"title": "Luz", "in_minutes": minutes})


@pytest.mark.parametrize("minutes", [0, -5, True, "45", tools.MAX_MINUTES + 1])
def test_bad_minutes_are_refused(conn, minutes):
    result = run(conn, "create_task", {"title": "Luz", "in_minutes": minutes})
    assert result.startswith("Error")


def test_calculation_and_its_card(conn):
    arguments = {"expression": "3*19.90"}
    result = run(conn, "calculate", arguments)
    assert result == "3*19.90 = 59,7"
    assert tools.card(conn, "calculate", arguments, result)["text"] == result
    assert run(conn, "calculate", {"expression": "1/0"}) == "Error: cannot divide by zero."


def test_weather_is_off_until_enabled(conn, monkeypatch):
    assert "get_weather" not in schema_options(conn)
    assert "get_weather" not in tools.describe()
    assert run(conn, "get_weather", {"place": "Braga"}).startswith("Error: there is no tool")
    monkeypatch.setattr(config, "WEATHER_ENABLED", True)
    assert "get_weather" in schema_options(conn)
    assert "get_weather" in tools.describe()


def test_weather_place_and_day(conn, monkeypatch):
    monkeypatch.setattr(config, "WEATHER_ENABLED", True)
    monkeypatch.setattr(
        weather, "get_forecast", lambda place, day, today: f"{place} +{(day - today).days}"
    )
    assert run(conn, "get_weather", {"place": "Braga", "day": "amanhã"}) == "Braga +1"
    assert run(conn, "get_weather", {"place": None}).startswith("Error: no place is known")
    monkeypatch.setattr(config, "HOME_PLACE", "Viseu")
    assert run(conn, "get_weather", {"place": None, "day": "hoje"}) == "Viseu +0"
    assert run(conn, "get_weather", {"place": "Braga", "day": "um dia"}).startswith("Error: day")


def test_every_tool_lights_up_a_capability(conn, monkeypatch):
    monkeypatch.setattr(config, "WEATHER_ENABLED", True)
    monkeypatch.setattr(config, "SEARXNG_URL", "http://searxng")
    db.create_task(conn, "Luz")
    db.save_memory(conn, "Gosta de chá")
    for name in tools.TOOLS:
        assert tools.uses(conn, name, {})[0] in (
            "tasks", "memories", "sums", "weather", "web"
        ), name
    assert tools.uses(conn, "list_tasks", {}) == ("tasks", [1])
    assert tools.uses(conn, "delete_memories", {"memory_ids": [1]}) == ("memories", [1])
    assert tools.uses(conn, "invented", {}) == (None, [])
