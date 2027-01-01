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


@pytest.fixture
def chooser(house, monkeypatch):
    """The house, with the devices saved in a file and the answer of Home Assistant about which belong together."""
    config.save_devices(dict(NAMES))
    house.states["switch.quarto_suave"] = device("switch.quarto_suave", "on", "Transições suaves")
    house.states["sensor.x"] = device("sensor.x", "3", "Uso interno")
    owners = [[LAMP, "a"], ["switch.quarto_suave", "a"], [SOCKET, "b"], [TV, "c"], ["lock.casa", None]]
    plain = house.request
    monkeypatch.setattr(
        home, "_request", lambda method, path, body=None: owners if path == "template" else plain(method, path, body)
    )
    return house


def saved():
    return json.loads(config.HOME_FILE.read_text("utf-8"))


def test_the_user_sees_everything_and_first_what_matters(chooser):
    listed = home.everything()
    assert [item["device"] for item in listed][:3] == [LAMP, SOCKET, "switch.quarto_suave"]
    found = {item["device"]: item for item in listed}
    assert found[LAMP] == {
        "device": LAMP,
        "title": "Hue 1",
        "name": "Luz do quarto",
        "state": "ligado, com 80% de brilho",
        "controlled": True,
        "useful": True,
    }
    assert found["lock.casa"]["name"] is None and not found["lock.casa"]["controlled"]
    # The setting of a lamp is not a socket. A door that was chosen matters, although other sensors do not.
    assert {name for name, item in found.items() if not item["useful"]} == {"switch.quarto_suave", "sensor.x"}


def test_every_switch_is_shown_when_home_assistant_does_not_tell_them_apart(house, monkeypatch):
    plain = house.request

    def request(method, path, body=None):
        if path == "template":
            raise home.HomeError("refused")
        return plain(method, path, body)

    monkeypatch.setattr(home, "_request", request)
    assert all(item["useful"] for item in home.everything() if item["device"].startswith("switch."))


def test_a_chosen_device_that_is_gone_can_still_be_removed(chooser):
    del chooser.states[TV]
    found = {item["device"]: item for item in home.everything()}
    assert found[TV]["state"] == "não existe no Home Assistant" and found[TV]["useful"]
    home.choose(TV, "Televisão")
    home.choose(TV, None)
    assert TV not in saved()


def test_the_choice_is_saved_and_used_at_once(conn, chooser):
    home.choose("lock.casa", "  Porta   da rua ")
    home.choose(LAMP, None)
    assert saved() == config.HOME_DEVICES == config.read_devices(config.HOME_FILE)
    assert saved()["lock.casa"] == "Porta da rua" and LAMP not in saved()
    seen = run(conn, "see_home", {})
    assert "- Porta da rua: trancado" in seen and "Luz do quarto" not in seen
    assert run(conn, "control_home", order("Luz do quarto")).startswith("Error")
    assert [path.name for path in config.HOME_FILE.parent.glob("home.*")] == ["home.json"]


@pytest.mark.parametrize(
    "chosen, name, problem",
    [
        ("lock.casa", "tv DA sala", "Já há"),
        (LAMP, "Tomada", "Já há"),
        ("lock.casa", "  ", "letras"),
        ("lock.casa", "a" * 61, "letras"),
        ("lock.casa", "Outro aparelho", "esse nome"),
        ("light.nova", "Nova", "já não existe"),
    ],
)
def test_choices_that_are_refused(chooser, chosen, name, problem):
    with pytest.raises(home.Refused, match=problem):
        home.choose(chosen, name)
    assert saved() == config.HOME_DEVICES == NAMES


def test_there_is_a_limit_of_devices(chooser, monkeypatch):
    monkeypatch.setattr(home, "MAX_DEVICES", len(NAMES))
    with pytest.raises(home.Refused, match="Só posso"):
        home.choose("lock.casa", "Porta da rua")
    home.choose(LAMP, "Candeeiro")  # Changing a name is still possible.
    assert saved()[LAMP] == "Candeeiro"


def test_a_file_with_a_mistake_is_not_replaced(chooser):
    config.HOME_FILE.write_text('{"light.a": "Luz",}', "utf-8")
    with pytest.raises(home.Refused, match="erro"):
        home.choose(LAMP, "Luz")
    assert config.HOME_FILE.read_text("utf-8") == '{"light.a": "Luz",}'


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
