import json
from types import SimpleNamespace

import httpx
import pytest

from orbit import agent, config, db, home, routines, tools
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
        ("Desliga tudo.", ["Luz do quarto", "Tomada"]),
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
    "text",
    [
        "Desliga as luzes todas.",
        "Apaga todas as luzes de casa, por favor",
        "Podes desligar as luzes?",
        "Desliga tudo",
        "Desliga as luzes todas do quarto",
        "Desliga todos os aparelhos",
    ],
)
def test_an_unknown_device_picked_with_all_of_them_is_ignored(house, text):
    assert home.mentioned(text, ["Luz do quarto", home.NOT_LISTED]) == ["Luz do quarto"]


@pytest.mark.parametrize(
    "text",
    [
        "Liga a luz da cozinha",
        "Liga a ventoinha",
        "Desliga todas as ventoinhas",
        "Desliga a luz do quarto e a ventoinha",
        "Desliga as luzes todas e a ventoinha",
        "Desliga tudo e a ventoinha",
        "Desliga as luzes todas da cozinha",
        "Desliga tudo na cozinha",
    ],
)
def test_an_order_for_something_unknown_still_changes_nothing(conn, house, text):
    picked = home.mentioned(text, ["Luz do quarto", "Tomada", home.NOT_LISTED])
    assert home.NOT_LISTED in picked
    assert run(conn, "control_home", order(*picked, action="desligar")).startswith("Error")
    assert house.orders == []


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


@pytest.mark.parametrize(
    "text, earlier, names",
    [
        ("Desliga-a", ["Liga a luz do quarto"], ["Luz do quarto"]),
        ("apaga-a, por favor", ["A luz do quarto está ligada?"], ["Luz do quarto"]),
        ("Ok, desliga isso e diz-me as horas", ["Liga a tomada"], ["Tomada"]),
        ("Volta a ligar", ["Liga a tomada", "Desliga-a", "Obrigado"], ["Tomada"]),
        ("Liga outra vez.", ["Liga a luz do quarto", "Desliga a tomada"], ["Tomada"]),
        ("Desliga-as", ["Liga a luz do quarto e a tomada"], ["Luz do quarto", "Tomada"]),
        ("Desliga-a", ["A TV está ligada?"], ["TV da sala"]),  # It can only be seen, and that is said.
        ("Desliga-a", ["Liga a luz do quarto", "Liga a ventoinha"], []),
        ("Desliga-a", ["Olá"], []),
        ("Desliga-a", [], []),
        ("Desliga a ventoinha", ["Liga a luz do quarto"], []),
        ("A ventoinha, desliga-a", ["Liga a luz do quarto"], []),
        ("Desliga-a, a ventoinha", ["Liga a luz do quarto"], []),
        ("Desliga-a daqui a dez minutos", ["Liga a luz do quarto"], []),
        ("Já a desligaste?", ["Liga a luz do quarto"], []),
        ("A tomada, desliga-a", ["Liga a luz do quarto"], []),  # It names one, which is used as always.
    ],
)
def test_an_order_can_speak_of_what_was_named_before(house, text, earlier, names):
    assert home.pointed_at(text, earlier) == names


@pytest.mark.parametrize("text", ["Desliga-a", "Apaga-a"])
@pytest.mark.parametrize("picked", [["Luz do quarto"], ["Tomada"], [home.NOT_LISTED], []])
def test_the_lamp_of_the_last_message_is_turned_off(conn, house, text, picked):
    db.save_exchange(conn, "Liga a luz do quarto", "Está ligada.")
    steps = [json.dumps({"tool": "control_home", "arguments": order(*picked, action="desligar")}), '{"tool": "reply"}', "Sim."]

    class Client:
        def chat(self, format=None, **request):
            assert not format or "control_home" in json.dumps(format)
            yield SimpleNamespace(message=SimpleNamespace(content=steps.pop(0)))

    agent.ask(Client(), conn, text, agent.Interface())
    assert house.orders == [("services/homeassistant/turn_off", [LAMP])]


@pytest.mark.parametrize("readings, said", [(3, "Ligado: Tomada."), (10**6, "Não consegui ligar: Tomada (desligado).")])
def test_a_slow_device_is_given_time(conn, house, monkeypatch, readings, said):
    now, left = [0.0], [readings]
    monkeypatch.setattr(home, "SETTLE", 3)
    monkeypatch.setattr(home.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(home.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    house.stuck = [SOCKET]
    plain = house.request

    def request(method, path, body=None):
        if path == "states" and house.orders:
            left[0] -= 1
            if not left[0]:
                house.states[SOCKET]["state"] = "on"
        return plain(method, path, body)

    monkeypatch.setattr(home, "_request", request)
    assert run(conn, "control_home", order("Tomada")) == said
    assert now[0] < 4 and len(house.orders) == 1


@pytest.mark.parametrize(
    "text, names",
    [
        ("Desliga tudo", ["Luz do quarto", "Tomada"]),
        ("Desliga todas as luzes", ["Luz do quarto"]),
        ("Desliga as luzes todas e a tomada", ["Luz do quarto", "Tomada"]),
        ("Desliga as luzes todas e a TV", ["Luz do quarto", "TV da sala"]),  # Named, so Orbit says that it cannot.
    ],
)
def test_what_can_only_be_seen_does_not_stop_an_order_for_everything(house, text, names):
    assert home.mentioned(text, ["Luz do quarto", "Tomada", "TV da sala", home.NOT_LISTED]) == names


@pytest.mark.parametrize(
    "text, names",
    [
        ("desliga a lu", ["Luz do quarto"]),
        ("apaga a lus do quarto", ["Luz do quarto"]),
        ("ligab a luz do quarto", ["Luz do quarto"]),
        ("liga a tomda, por favor", ["Tomada"]),
        ("desliga o quatro", ["Luz do quarto"]),
        ("desliga a luz do quarto", []),  # Nothing to correct.
        ("desliga a lus da cozinha", []),
        ("desliga a lus e a ventoinha", []),
        ("apaga a lus amanhã", []),
        ("já apagaste a lus?", []),
        ("desliga a tb", []),  # The TV can only be seen.
    ],
)
def test_typing_mistakes_are_understood_when_only_one_device_fits(house, text, names):
    assert home.misspelt(text) == names


def test_a_typing_mistake_never_picks_between_two_lamps(house, monkeypatch):
    monkeypatch.setitem(config.HOME_DEVICES, "light.sala", "Candeeiro da sala")
    assert home.misspelt("desliga a lus") == []
    assert home.misspelt("desliga a lus do quarto") == ["Luz do quarto"]


def test_an_order_with_a_typing_mistake_is_done(conn, house):
    steps = [json.dumps({"tool": "control_home", "arguments": order(home.NOT_LISTED, action="desligar")}), '{"tool": "reply"}', "Sim."]

    class Client:
        def chat(self, format=None, **request):
            assert not format or "control_home" in json.dumps(format)
            yield SimpleNamespace(message=SimpleNamespace(content=steps.pop(0)))

    agent.ask(Client(), conn, "apaga a lus do quarto", agent.Interface())
    assert house.orders == [("services/homeassistant/turn_off", [LAMP])]


@pytest.mark.parametrize(
    "text, runs",
    [
        ("modo cinema", True),
        ("Ativa o modo cinema, por favor.", True),
        ("liga o Modo Cinema!", True),
        ("desliga o modo cinema", False),
        ("não ligues o modo cinema", False),
        ("o que é o modo cinema?", False),
        ("modo cinema?", False),
    ],
)
def test_a_routine_runs_only_when_the_message_asks_for_it(conn, monkeypatch, text, runs):
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "x")
    monkeypatch.setattr(config, "HOME_DEVICES", {"light.sala": "Luz da sala"})
    routines.save(conn, "Modo cinema", [{"device": "light.sala", "action": "desligar"}])
    assert bool(routines.asked(conn, text)) is runs


@pytest.mark.parametrize(
    "name, steps",
    [
        ("x", [{"device": "light.sala", "action": "ligar"}]),
        ("Luz da sala", [{"device": "light.sala", "action": "ligar"}]),
        ("cinema", []),
        ("cinema", [{"device": "lock.porta", "action": "ligar"}]),
        ("cinema", [{"device": "light.sala", "action": "abrir"}]),
    ],
)
def test_a_routine_that_cannot_run_is_refused(conn, monkeypatch, name, steps):
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "x")
    monkeypatch.setattr(config, "HOME_DEVICES", {"light.sala": "Luz da sala", "lock.porta": "Porta"})
    with pytest.raises(home.Refused):
        routines.save(conn, name, steps)
    assert db.routines(conn) == []


def test_a_routine_says_what_really_happened(conn, monkeypatch):
    monkeypatch.setattr(config, "HOME_ASSISTANT_TOKEN", "x")
    monkeypatch.setattr(config, "HOME_DEVICES", {"light.sala": "Luz da sala", "switch.tv": "Tomada da TV"})
    states = {"light.sala": "on", "switch.tv": "off"}

    def request(method, path, body=None):
        if method == "POST":
            for device in body["entity_id"]:
                states[device] = "on" if path.endswith("turn_on") else "off"
        return [{"entity_id": device, "state": state} for device, state in states.items()]

    monkeypatch.setattr(home, "_request", request)
    steps = [{"device": "light.sala", "action": "desligar"}, {"device": "switch.tv", "action": "ligar"}]
    routines.save(conn, "cinema", steps)
    assert routines.run(routines.asked(conn, "cinema")) == "Ligado: Tomada da TV.\nDesligado: Luz da sala."
