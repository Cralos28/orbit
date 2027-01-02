from datetime import date, timedelta

import pytest

from orbit import config, db, tools, weather
from orbit.dates import describe_day


def unexpected_confirm(question):
    raise AssertionError("no confirmation expected")


def run(conn, name, arguments):
    return tools.run(conn, name, arguments, unexpected_confirm)


@pytest.mark.parametrize(
    "name, arguments",
    [
        ("save_memory", {"content": "  "}),
        ("save_memory", {"content": 5}),
        ("save_memory", {}),
        ("save_memory", {"content": "x", "colour": "red"}),
        ("create_task", {"title": "Luz"}),  # Orbit has no tasks.
        ("delete_everything", {}),
    ],
)
def test_bad_calls_return_an_error_and_change_nothing(conn, name, arguments):
    assert run(conn, name, arguments).startswith("Error")
    assert db.list_memories(conn) == []


def test_memories_are_saved_once(conn):
    for _ in range(2):
        run(conn, "save_memory", {"content": "É alérgico a amendoim"})
    [memory] = db.list_memories(conn)
    assert (memory["id"], memory["content"]) == (1, "É alérgico a amendoim")
    assert (memory["created"], memory["until"]) == (date.today().isoformat(), None)
    assert f"(id 1), told on {describe_day(date.today())}" in tools.list_memories(conn)


def test_a_memory_with_an_end_leaves_by_itself(conn):
    today = date.today()
    tomorrow = describe_day(today + timedelta(days=1)).partition(", ")[2]
    cards = tools.run(conn, "save_memory", {"content": "Está de férias até amanhã"}, unexpected_confirm)
    assert cards == f"Memory saved: Está de férias até {tomorrow}"
    [memory] = db.list_memories(conn)
    assert memory["until"] == (today + timedelta(days=1)).isoformat()

    # The last day still counts.
    conn.execute("UPDATE memories SET until = ?", [today.isoformat()])
    assert len(db.list_memories(conn)) == 1
    conn.execute("UPDATE memories SET until = ?", [(today - timedelta(days=1)).isoformat()])
    assert db.list_memories(conn) == []
    assert tools.list_memories(conn) == "There are no memories."

    db.save_memory(conn, memory["content"], memory["until"])  # Told again.
    assert len(db.list_memories(conn)) == 1


def test_deleting_shows_and_hides_the_conversations_about_it(conn):
    db.save_memory(conn, "Gosta de chá verde")
    db.save_exchange(conn, "Olá", "Olá!")
    for n in range(8):
        db.save_exchange(conn, f"Pedido {n} " + "x" * 90, "Bebe um chá verde.")
    questions = []

    def confirm(question):
        questions.append(question)
        return True

    tools.run(conn, "delete_memories", {"memory_ids": [1]}, confirm)
    [question] = questions
    assert "Deixo também de usar estas conversas, que falam disso:" in question
    assert "Pedido 1" not in question and "Pedido 7" in question and "e mais 2" in question
    assert max(map(len, question.splitlines())) < 90
    assert [row[2] for row in db.exchanges(conn)] == ["Olá"]


def test_replacing_a_memory_keeps_the_old_conversations(conn):
    run(conn, "save_memory", {"content": "Vive em Braga"})
    db.save_exchange(conn, "Vivo em Braga", "Certo.")
    tools.drop_replaced_memory(conn, db.list_memories(conn)[0])
    assert db.list_memories(conn) == []
    assert len(db.exchanges(conn)) == 1
    assert "Braga" not in str(conn.execute("SELECT arguments, result FROM actions").fetchall())


def test_delete_asks_with_the_real_texts_and_deletes_only_those(conn):
    for content in ("Gosta de chá", "Tem um gato", "Mora em Braga"):
        db.save_memory(conn, content)
    questions = []

    def confirm(question):
        questions.append(question)
        return True

    result = tools.run(conn, "delete_memories", {"memory_ids": [1, 2, 1]}, confirm)
    assert questions == ["Apagar estas memórias?\n  - Gosta de chá\n  - Tem um gato"]
    assert result == "Apagado: Gosta de chá; Tem um gato."
    assert [m["content"] for m in db.list_memories(conn)] == ["Mora em Braga"]


@pytest.mark.parametrize("answer", [False, None, "sim", "não"])
def test_nothing_is_deleted_without_a_clear_yes(conn, answer):
    db.save_memory(conn, "Gosta de chá")
    result = tools.run(conn, "delete_memories", {"memory_ids": [1]}, lambda q: answer)
    assert result == tools.DECLINED
    assert len(db.list_memories(conn)) == 1


@pytest.mark.parametrize("ids", [[], [1, 99], "1", None])
def test_invalid_delete_never_asks(conn, ids):
    db.save_memory(conn, "Gosta de chá")
    result = tools.run(conn, "delete_memories", {"memory_ids": ids}, unexpected_confirm)
    assert result.startswith("Error")
    assert len(db.list_memories(conn)) == 1


def test_deleted_memory_leaves_no_trace_in_the_log(conn):
    content = 'Diz "olá" à Rita'
    run(conn, "save_memory", {"content": f" {content} "})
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


def test_actions_are_logged_including_refusals_and_errors(conn):
    run(conn, "save_memory", {"content": "Gosta de chá"})
    tools.run(conn, "delete_memories", {"memory_ids": [1]}, lambda q: False)
    run(conn, "calculate", {"expression": "1/0"})
    rows = conn.execute("SELECT tool, arguments, result FROM actions").fetchall()
    assert [row[0] for row in rows] == ["save_memory", "delete_memories", "calculate"]
    assert rows[1][1:] == ('{"memory_ids": [1]}', tools.DECLINED)
    assert rows[2][2].startswith("Error")


def schema_options(conn):
    return {
        option["properties"]["tool"]["const"]: option["properties"].get("arguments")
        for option in tools.step_schema(conn)["anyOf"]
    }


def test_model_must_choose_every_parameter_or_reply(conn, monkeypatch):
    monkeypatch.setattr(config, "WEATHER_ENABLED", True)
    db.save_memory(conn, "Gosta de chá")
    options = schema_options(conn)
    assert set(options) == {*tools.available(), tools.REPLY}
    assert options["get_weather"]["required"] == ["place", "day"]
    assert options[tools.REPLY] is None  # Nothing else to write.


def test_only_existing_memories_can_be_chosen_by_name(conn):
    assert "delete_memories" not in schema_options(conn)
    db.save_memory(conn, "Gosta de chá")
    db.save_memory(conn, "Tem um gato")
    assert schema_options(conn)["delete_memories"]["properties"]["memory_ids"] == {
        "type": "array",
        "items": {"enum": ["Gosta de chá (id 1)", "Tem um gato (id 2)"]},
        "minItems": 1,
    }


def test_names_picked_by_the_model_become_ids():
    names = ["Tem um gato (id 9) preto (id 3)", 4]
    assert tools.read_ids({"memory_ids": names}) == {"memory_ids": [3, 4]}
    assert tools.read_ids({"content": "Rever (id 5)"}) == {"content": "Rever (id 5)"}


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
    monkeypatch.setattr(config, "CALENDAR_URL", "https://calendar")
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "secret")
    monkeypatch.setattr(config, "HOME_DEVICES", {"light.quarto": "Luz"})
    db.save_memory(conn, "Gosta de chá")
    for name in tools.TOOLS:
        assert tools.uses(conn, name, {})[0] in ("memories", "sums", "weather", "web", "calendar", "home"), name
    assert tools.uses(conn, "list_memories", {}) == ("memories", [1])
    assert tools.uses(conn, "delete_memories", {"memory_ids": [1]}) == ("memories", [1])
    assert tools.uses(conn, "invented", {}) == (None, [])


@pytest.mark.parametrize("name, arguments", [("web_search", {"query": "password: Sol2024"}), ("get_weather", {"place": "pin 4821"})])
def test_secrets_never_leave_the_house(conn, monkeypatch, name, arguments):
    monkeypatch.setattr(config, "SEARXNG_URL", "http://127.0.0.1:8888")
    monkeypatch.setattr(config, "WEATHER_ENABLED", True)
    # conftest refuses any request, so reaching one would fail in another way.
    result = tools.run(conn, name, arguments, lambda question: True)
    assert result.startswith("Error") and "never sent outside" in result
