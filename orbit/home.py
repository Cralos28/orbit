"""The house, through Home Assistant. The model only knows the devices chosen in `home.json`, by their names.

Only lights and sockets can be turned on and off. The other devices can only be read.
"""

import re
import threading

import httpx

from orbit import config
from orbit.context import stem, stems

TIMEOUT = 15
MAX_DEVICES = 30
MAX_STATE = 60
CONTROLLED = ("light", "switch")
ACTIONS = {"ligar": ("turn_on", "on", "Ligado"), "desligar": ("turn_off", "off", "Desligado")}
DONE = tuple(done for _, _, done in ACTIONS.values())  # Start of the result when something changed.
NOW, LATER = "agora", "mais tarde"
# Without this choice, asked for a lamp that does not exist, the model turned on everything else.
NOT_LISTED = "outro aparelho"
NO_CONNECTION = "unavailable"
# What the user may want Orbit to know, in the order of the settings. The rest of Home Assistant is mostly internal.
USEFUL = ("light", "switch", "media_player", "vacuum", "climate", "fan", "cover", "lock", "person")
# The device that each of these belongs to. Home Assistant answers with the text of this template, which is JSON.
OWNERS = (
    "[{% for s in states if s.domain in " + str(list(USEFUL)) + " %}"
    "{{ [s.entity_id, device_id(s.entity_id)] | tojson }}{{ ',' if not loop.last }}{% endfor %}]"
)

ROOMS = {
    stem(room)
    for room in "cozinha sala quarto banho wc corredor escritório garagem varanda jardim entrada hall cave sótão "
    "despensa lavandaria marquise terraço".split()
}
LIGHTS = {"luz", "luzes", stem("lâmpada")}
EVERYTHING = {"tudo", stem("aparelhos"), stem("dispositivos")}

STATES = {
    "on": "ligado",
    "off": "desligado",
    "home": "em casa",
    "not_home": "fora de casa",
    "playing": "a reproduzir",
    "paused": "em pausa",
    "idle": "ligado, sem reproduzir nada",
    "open": "aberto",
    "closed": "fechado",
    "locked": "trancado",
    "unlocked": "destrancado",
    "docked": "na base",
    "cleaning": "a aspirar",
    "returning": "a voltar à base",
    "unknown": "estado desconhecido",
    NO_CONNECTION: "sem ligação",
}
# What "on" and "off" mean depends on what the sensor detects.
OPENINGS = ("door", "garage_door", "opening", "window")
PEOPLE = ("motion", "occupancy", "presence")


class HomeError(Exception):
    """The house could not be read or changed."""


class Refused(Exception):
    """A choice of the user that cannot be saved, explained in Portuguese."""


_choosing = threading.Lock()


def devices():
    """Return the name of each chosen device, without asking Home Assistant."""
    return dict(list(config.HOME_DEVICES.items())[:MAX_DEVICES]) if config.HOME_ASSISTANT_TOKEN else {}


def everything():
    """Return all that Home Assistant has, for the user to choose from. The model never sees this."""
    states, chosen = _request("GET", "states"), devices()
    try:
        found = {item["entity_id"]: item for item in states}
        inner = _inner_switches()
        listed = [_describe(device, found.get(device), chosen.get(device), inner) for device in {**found, **chosen}]
    except (AttributeError, KeyError, TypeError):
        raise HomeError("Home Assistant gave an answer that cannot be read.") from None
    return sorted(listed, key=lambda item: (_order(item["device"]), item["title"].lower(), item["device"]))


def choose(device, name):
    """Let Orbit know a device by this name or, without a name, stop knowing it."""
    with _choosing:
        try:
            # Read again, because the user may have changed the file by hand.
            chosen = config.read_devices(config.HOME_FILE)
        except ValueError as error:
            raise Refused(str(error)) from None
        if name is None:
            chosen.pop(device, None)
        else:
            name = " ".join(name.split())
            _check(device, name, chosen)
            chosen[device] = name
        try:
            config.save_devices(chosen)
        except OSError:
            raise Refused(f"Não consegui gravar o ficheiro {config.HOME_FILE.name}.") from None


def _check(device, name, chosen):
    if not 0 < len(name) <= config.MAX_DEVICE_NAME:
        raise Refused(f"O nome precisa de ter entre 1 e {config.MAX_DEVICE_NAME} letras.")
    if name.lower() == NOT_LISTED:
        raise Refused("Não posso usar esse nome. Escolhe outro.")
    if name.lower() in {other.lower() for known, other in chosen.items() if known != device}:
        raise Refused(f"Já há um dispositivo chamado “{name}”. Dá-lhe outro nome.")
    if device in chosen:
        return
    if len(chosen) >= MAX_DEVICES:
        raise Refused(f"Só posso conhecer {MAX_DEVICES} dispositivos. Tira o acesso a outro primeiro.")
    if device not in {found.get("entity_id") for found in _request("GET", "states")}:
        raise Refused("Esse dispositivo já não existe no Home Assistant.")


def _describe(device, found, name, inner):
    title = (found or {}).get("attributes", {}).get("friendly_name") or name or device
    return {
        "device": device,
        "title": _shorten(title, config.MAX_DEVICE_NAME),
        "name": name,  # None while Orbit does not know it.
        "state": _state(found),
        "controlled": device.split(".")[0] in CONTROLLED,
        "useful": bool(name) or (device.split(".")[0] in USEFUL and device not in inner),
    }


def _order(device):
    kind = device.split(".")[0]
    return USEFUL.index(kind) if kind in USEFUL else len(USEFUL)


def _inner_switches():
    """Return the switches that are only a setting of a lamp, a vacuum or another device, such as "do not disturb"."""
    try:
        owners = dict(_request("POST", "template", {"template": OWNERS}))
    except (HomeError, TypeError, ValueError):
        return set()  # Only an administrator may ask this. Without it, all the switches are shown.
    others = {owner for device, owner in owners.items() if owner and not device.startswith("switch.")}
    return {device for device, owner in owners.items() if device.startswith("switch.") and owner in others}


def controlled():
    """Return the names of the devices that can be turned on and off."""
    return [name for device, name in devices().items() if device.split(".")[0] in CONTROLLED]


def choices():
    """Return what the model can pick. The code refuses the devices that can only be read."""
    return [*devices().values(), NOT_LISTED]


def mentioned(text, names):
    """Return only the names that the user's message speaks of. The small model also picked similar devices.

    "Liga a luz da cozinha" does not speak of "Luz do quarto", and "as luzes todas" speaks of every light.
    """
    parts = [_words(part) for part in re.split(r"[,;.!?]|\be\b", text)]
    lights = {name for device, name in devices().items() if device.startswith("light.") or "luz" in _words(name)}

    def fits(name, said):
        words = _words(name)
        rooms = said & ROOMS
        if rooms and words & ROOMS and not rooms & words:
            return False
        return bool(said & (words | EVERYTHING) or (name in lights and said & LIGHTS))

    return [name for name in names if name == NOT_LISTED or any(fits(name, said) for said in parts)]


def _words(text):
    text = re.sub(r"\btv\b", "televisão", text.lower())
    # `stems` leaves out common words, but here "tudo" matters.
    return stems(text) | ({"tudo"} & set(text.split())) | ({"wc"} & set(text.split()))


def see():
    """Return one line in Portuguese for each chosen device, with its name and state."""
    found = _read()
    return "\n".join(f"- {name}: {_state(found.get(device))}" for device, name in devices().items())


def control(names, action, when=NOW):
    """Turn devices on or off, and return what really happened, in Portuguese."""
    if when != NOW:
        raise HomeError("nothing was done, because it can only be done now, not later. Choose reply and say so.")
    if action not in ACTIONS:
        raise HomeError(f"action must be one of {list(ACTIONS)}.")
    if NOT_LISTED in names:
        raise HomeError("nothing was done, because that device is not connected to you. Choose reply and say so.")
    if not names:
        raise HomeError(
            "nothing was done, because the message does not name a device connected to you. Choose reply and say so. "
            f"These are connected: {', '.join(controlled())}."
        )
    if set(names) - set(devices().values()):
        raise HomeError(f"devices must be some of {choices()}.")
    only_read = [name for name in names if name not in controlled()]
    if only_read:
        raise HomeError(f"nothing was done, because {only_read} can only be seen, not turned on or off.")
    service, wanted, done = ACTIONS[action]
    chosen = {device: name for device, name in devices().items() if name in names}
    found = _read()
    ready = [device for device in chosen if found.get(device, {}).get("state", NO_CONNECTION) != NO_CONNECTION]
    if ready:
        _request("POST", f"services/homeassistant/{service}", {"entity_id": ready})
        found = _read()
    right = [device for device in ready if found.get(device, {}).get("state") == wanted]
    lines = [f"{done}: {', '.join(chosen[device] for device in right)}."] if right else []
    lines += [
        f"Não consegui {action}: {name} ({_state(found.get(device))})."
        for device, name in chosen.items()
        if device not in right
    ]
    return "\n".join(lines)


def _read():
    """Return the state of the chosen devices. The others are thrown away here."""
    chosen = set(devices())
    try:
        return {found["entity_id"]: found for found in _request("GET", "states") if found["entity_id"] in chosen}
    except (KeyError, TypeError):
        raise HomeError("Home Assistant gave an answer that cannot be read.") from None


def _state(found):
    if found is None:
        return "não existe no Home Assistant"
    state, details = str(found["state"]), found.get("attributes", {})
    kind = details.get("device_class")
    if found["entity_id"].startswith("binary_sensor.") and state in ("on", "off"):
        if kind in OPENINGS:
            return "aberto" if state == "on" else "fechado"
        if kind in PEOPLE:
            return "sim" if state == "on" else "não"
    text = STATES.get(state, state)
    if state == "on" and isinstance(details.get("brightness"), (int, float)):
        text += f", com {round(details['brightness'] / 255 * 100)}% de brilho"
    unit = details.get("unit_of_measurement")
    return _shorten(f"{text} {unit}" if unit and state not in STATES else text, MAX_STATE)


def _request(method, path, body=None):
    try:
        response = httpx.request(
            method,
            f"{config.HOME_ASSISTANT_URL}/api/{path}",
            json=body,
            headers={"Authorization": f"Bearer {config.HOME_ASSISTANT_TOKEN}"},
            timeout=TIMEOUT,
        )
        if response.status_code == 401:
            raise HomeError("Home Assistant refused the token in .env.")
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise HomeError("Home Assistant is off or not answering.") from None


def _shorten(text, limit):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
