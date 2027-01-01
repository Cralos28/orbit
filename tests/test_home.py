import json
from types import SimpleNamespace

import httpx
import pytest

from orbit import agent, config, home, tools
from orbit.prompt import HOUSE_AS_IT_WAS, build_reply_prompt, build_system_prompt
from tests.test_tools import run

LAMP, SOCKET, TV, DOOR = "light.quarto", "switch.tomada", "media_player.sala", "binary_sensor.porta"

NAMES = {LAMP: "Luz do quarto", SOCKET: "Tomada", TV: "TV da sala", DOOR: "Porta"}


def order(*names, action="ligar", when="agora"):
    return {"devices": list(names), "action": action, "when": when}


def device(name, state, title, **details):
    return {"entity_id": name, "state": state, "attributes": {"friendly_name": title, **details}}


class House:
    """A Home Assistant that does what it is told, unless a device is stuck."""

    def __init__(self):
        self.states = {
            LAMP: device(LAMP, "on", "Hue 1", brightness=204),
            SOCKET: device(SOCKET, "off", "Tomada"),
            TV: device(TV, "off", "TV da sala"),
            DOOR: device(DOOR, "on", "Porta", device_class="door"),
            "lock.casa": device("lock.casa", "locked", "Segredo"),
        }
        self.stuck = ()
        self.orders = []

    def request(self, method, path, body=None):
        if path == "states":
            return list(self.states.values())
        self.orders.append((path, body["entity_id"]))
        for name in set(body["entity_id"]) - set(self.stuck):
            self.states[name]["state"] = "on" if path.endswith("turn_on") else "off"
        return []


@pytest.fixture
def house(monkeypatch):
    found = House()
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "secret")
    monkeypatch.setattr(config, "HOME_DEVICES", NAMES)
    monkeypatch.setattr(home, "_request", found.request)
    return found


def test_the_chosen_devices_are_listed_and_no_other(conn, house):
    assert run(conn, "see_home", {}).splitlines() == [
        "- Luz do quarto: ligado, com 80% de brilho",
        "- Tomada: desligado",
        "- TV da sala: desligado",
        "- Porta: aberto",
    ]


@pytest.mark.parametrize(
    "found, text",
    [
        (device("sensor.t", "21.5", "x", unit_of_measurement="°C"), "21.5 °C"),
        (device("sensor.t", "unknown", "x", unit_of_measurement="°C"), "estado desconhecido"),
        (device("person.rui", "not_home", "x"), "fora de casa"),
        (device("binary_sensor.x", "off", "x", device_class="presence"), "não"),
        (device("binary_sensor.x", "off", "x", device_class="window"), "fechado"),
        (device("sensor.x", "a\n" * 100, "x"), "a " * 29 + "a…"),
        (None, "não existe no Home Assistant"),
    ],
)
def test_states_in_portuguese(found, text):
    assert home._state(found) == text


def test_devices_are_turned_on_and_off(conn, house):
    assert run(conn, "control_home", order("Luz do quarto", "Tomada", action="desligar")) == (
        "Desligado: Luz do quarto, Tomada."
    )
    assert house.orders == [("services/homeassistant/turn_off", [LAMP, SOCKET])]
    assert run(conn, "control_home", order("Luz do quarto")) == "Ligado: Luz do quarto."


def test_what_did_not_happen_is_said(conn, house):
    house.stuck = [SOCKET]
    house.states[LAMP]["state"] = "unavailable"
    assert run(conn, "control_home", order("Luz do quarto", "Tomada")) == (
        "Não consegui ligar: Luz do quarto (sem ligação).\nNão consegui ligar: Tomada (desligado)."
    )
    assert house.orders == [("services/homeassistant/turn_on", [SOCKET])]


@pytest.mark.parametrize(
    "arguments",
    [
        order("TV da sala"),  # Only read.
        order("Luz do quarto", "TV da sala"),
        order("Luz do quarto", home.NOT_LISTED),
        order("Luz do quarto", when=home.LATER),
        order("Segredo"),
        order(LAMP),
        order("Luz do quarto", action="toggle"),
        order(),
        order("Luz do quarto") | {"devices": "Luz do quarto"},
        order(["Luz do quarto"]),
        {"devices": ["Luz do quarto"], "action": "ligar"},
    ],
)
def test_nothing_else_can_be_controlled(conn, house, arguments):
    assert run(conn, "control_home", arguments).startswith("Error")
    assert house.orders == []


def test_the_model_can_only_pick_the_chosen_devices(conn, house):
    schema = json.dumps(tools.step_schema(conn))
    assert "choices" not in schema and "Segredo" not in schema
    # With only the lamp and the socket, the model turned them off when asked to turn off the television.
    assert json.dumps([*NAMES.values(), home.NOT_LISTED]) in schema
    assert "They are: Luz do quarto, Tomada, TV da sala, Porta, outro aparelho." in tools.describe()


def test_without_lights_or_sockets_the_house_is_only_read(house, monkeypatch):
    monkeypatch.setattr(config, "HOME_DEVICES", {TV: "TV"})
    assert "see_home" in tools.available() and "control_home" not in tools.available()


@pytest.mark.parametrize("token, chosen", [("", {LAMP: "Luz"}), ("secret", {})])
def test_off_without_a_token_or_devices(monkeypatch, token, chosen):
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", token)
    monkeypatch.setattr(config, "HOME_DEVICES", chosen)
    assert not {"see_home", "control_home"} & set(tools.available())
    assert "_home" not in build_system_prompt(tools._now(), "")


def test_the_card_shows_what_was_done(conn, house):
    arguments = order("Luz do quarto")
    result = run(conn, "control_home", arguments)
    assert tools.card(conn, "control_home", arguments, result) == {"label": "Casa", "text": result}


@pytest.mark.parametrize(
    "answer, problem",
    [
        (httpx.Response(401), "token"),
        (httpx.Response(500), "not answering"),
        (httpx.Response(302, headers={"Location": "http://other"}), "not answering"),
        (httpx.Response(200, text="<html>"), "not answering"),
        (httpx.Response(200, json=["x"]), "cannot be read"),
        (httpx.ConnectError("secret"), "not answering"),
    ],
)
def test_problems_are_explained_without_the_token(conn, monkeypatch, answer, problem):
    def request(method, url, **params):
        assert params["headers"] == {"Authorization": "Bearer secret"}
        if isinstance(answer, Exception):
            raise answer
        answer.request = httpx.Request(method, url)
        return answer

    monkeypatch.undo()
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "secret")
    monkeypatch.setattr(config, "HOME_DEVICES", {LAMP: "Luz"})
    monkeypatch.setattr(httpx, "request", request)
    result = run(conn, "see_home", {})
    assert result.startswith("Error") and problem in result and "secret" not in result


@pytest.mark.parametrize(
    "question, results, reminded",
    [
        ("Tranca a porta.", [], True),
        ("Apaga a luz", ["Error: nothing was done"], True),
        ("Apaga a luz", ["Não consegui desligar: Luz (sem ligação)."], True),
        ("Apaga a luz", ["Desligado: Luz."], False),
        ("Apaga o que sabes do Rui", [], False),
        ("Que horas são?", [], False),
    ],
)
def test_the_model_is_told_when_nothing_changed(question, results, reminded):
    assert (HOUSE_AS_IT_WAS in build_reply_prompt(question, results, [], tools._now())) is reminded


@pytest.mark.parametrize(
    "text, found, problem",
    [
        ('{"light.a": " Luz ", "person.rui": "Rui"}', {"light.a": "Luz", "person.rui": "Rui"}, ""),
        ('\ufeff{"light.a": "Luz"}', {"light.a": "Luz"}, ""),  # Notepad may write this mark.
        ('{"light.a": "Luz",}', {}, "erro"),
        ('["light.a"]', {}, "nome"),
        ('{"light.a": ""}', {}, "nome"),
        ('{"light.a": {"name": "Luz"}}', {}, "nome"),
        ('{"light.a": "Luz", "light.b": "luz"}', {}, "mesmo nome"),
    ],
)
def test_the_file_of_the_devices(tmp_path, capsys, text, found, problem):
    file = tmp_path / "home.json"
    assert config._devices(file) == {}
    file.write_text(text, "utf-8")
    assert config._devices(file) == found
    said = capsys.readouterr().out
    assert problem in said if problem else not said


def test_the_example_can_be_read():
    assert config._devices(config.ROOT / "home.example.json")


@pytest.mark.parametrize(
    "text, names",
    [
        ("Liga a luz do quarto", ["Luz do quarto"]),
        ("Acende a luz", ["Luz do quarto"]),
        ("Liga a luz da cozinha", []),
        ("Desliga as luzes todas", ["Luz do quarto"]),
        ("Desliga tudo.", ["Luz do quarto", "Tomada", "TV da sala", "Porta"]),
        ("Apaga a TV e a luz do quarto", ["Luz do quarto", "TV da sala"]),
        ("Desliga a televisão", ["TV da sala"]),
        ("Liga a tomada da cozinha", ["Tomada"]),
        ("Liga o aquecimento", []),
    ],
)
def test_only_what_the_message_names_is_controlled(house, text, names):
    assert home.mentioned(text, list(NAMES.values())) == names
    assert home.mentioned(text, [home.NOT_LISTED]) == [home.NOT_LISTED]


@pytest.mark.parametrize(
    "text, orders",
    [
        ("Liga a luz do quarto", [("services/homeassistant/turn_on", [LAMP])]),
        ("Liga a luz da cozinha", []),
        ("Já ligaste a luz do quarto?", []),
        ("A luz do quarto está ligada?", []),
    ],
)
def test_the_code_decides_when_the_model_picks_wrong(conn, house, text, orders):
    steps = [json.dumps({"tool": "control_home", "arguments": order("Luz do quarto")}), '{"tool": "reply"}', "Está bem."]

    class Client:
        def chat(self, format=None, **request):
            # The model cannot pick a tool that was left out.
            if format and "control_home" not in json.dumps(format) and len(steps) == 3:
                steps.pop(0)
            yield SimpleNamespace(message=SimpleNamespace(content=steps.pop(0)))

    agent.ask(Client(), conn, text, agent.Interface())
    assert house.orders == orders
