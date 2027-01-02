"""The house, through Home Assistant. The model only knows the devices chosen in `home.json`, by their names.

Only lights and sockets can be turned on and off. The other devices can only be read.
"""

import re
import threading
import time

import httpx

from orbit import config
from orbit.context import stem, stems

TIMEOUT = 15
SETTLE = 3  # Seconds that a device may take to say that it changed.
LOOK_AGAIN = 0.3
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
# "Desliga-a", "apaga isso" or "liga outra vez" speak of something named before.
ORDER = re.compile(r"\b((des)?lig(a|ar|as|uem?)|acend(e|er|es|am?)|apag(a|ar|as|uem?))\b", re.IGNORECASE)
POINTING = {
    stem(word)
    for word in "a o as os la lo las los ela ele elas eles isso isto essa esse esta este agora já então outra vez de novo "
    "novamente volta também por favor se faz faxavor podes lá mas ok sim orbit hey".split()
}
ORDERS = ("liga", "ligar", "desliga", "desligar", "apaga", "apagar", "acende", "acender")
EVERYTHING = {"tudo", stem("aparelhos"), stem("dispositivos")}
# Besides names and POINTING, all that an order for every light or device may say.
WHOLE_HOUSE = LIGHTS | EVERYTHING | {stem(word) for word in "todas todos toda todo de da do das dos na no em casa e".split()}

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

    found = [name for name in names if name == NOT_LISTED or any(fits(name, said) for said in parts)]
    known = [name for name in found if name != NOT_LISTED]
    if not known or not _asks_for_all(text, known):
        return found
    # Asked for all the lights, the model also picked "outro aparelho", which refused the whole order. So did a TV,
    # which can only be seen, when the message does not name it.
    named = set().union(*parts) - ROOMS
    return [name for name in known if name in controlled() or _words(name) & named] or known


def _asks_for_all(text, known):
    """Tell whether the message asks for all the lights, or everything, and speaks of nothing that is unknown."""
    said = re.findall(r"\w+", ORDER.sub(" ", re.sub(r"\btv\b", "televisão", text.lower())))
    plain = {stem(word) for word in said}
    every = {"tudo", "luzes"} & set(said) or ({"todas", "todos"} & set(said) and plain & (LIGHTS | EVERYTHING))
    return bool(every) and plain <= WHOLE_HOUSE | POINTING | set().union(*map(_words, known))


def pointed_at(text, earlier):
    """Return the devices that an order such as "desliga-a" speaks of, or nothing if it names one or is not an order.

    `earlier` are the messages of the user in this conversation, oldest first. An order for something that Orbit
    does not know also counts: after "liga a ventoinha", "desliga-a" must not turn off the lamp named before it.
    """
    names = [name for device, name in devices().items() if not device.startswith("person.")]
    if not _points_back(text) or mentioned(text, names):
        return []
    for said in reversed(earlier):
        if _points_back(said) and not mentioned(said, names):
            continue
        found = mentioned(said, names)
        if found or ORDER.search(said):
            return found
    return []


def misspelt(text):
    """Return the device of an order with typing mistakes, such as "apaga a lus", or nothing.

    Only if every other word is understood and a single device fits. Anything else is left to the model.
    """
    able = controlled()
    right = {word for name in able for word in re.findall(r"\w+", name.lower()) if len(word) > 3} | {"luz", "luzes", *ORDERS}
    known = WHOLE_HOUSE | POINTING | {stem(word) for word in "meu minha nosso nossa eu".split()}
    known |= {stem(word) for name in able for word in re.findall(r"\w+", name.lower())}
    words, fixed = re.findall(r"\w+", text.lower()), []
    for word in words:
        if stem(word) not in known and not ORDER.fullmatch(word):
            close = {other for other in right if _one_mistake(word, other)}
            # "Liga" and "ligar" are the same order.
            if stem(word) in ROOMS or len({stem(other).rstrip("r") for other in close}) != 1:
                return []
            word = min(close)
        fixed.append(word)
    text = " ".join(fixed)
    found = mentioned(text, able) if fixed != words and ORDER.search(text) else []
    return found if len(found) == 1 else []


def _one_mistake(word, right):
    """Tell whether one letter was changed, missed, added or swapped with the next. Not the first one."""
    if len(word) < 2 or word[0] != right[0] or abs(len(word) - len(right)) > 1:
        return False
    start = next((n for n, (a, b) in enumerate(zip(word, right)) if a != b), min(len(word), len(right)))
    rest, wanted = word[start:], right[start:]
    return wanted[1:] == rest[1:] or wanted[1:] == rest or wanted == rest[1:] or wanted[:2][::-1] + wanted[2:] == rest


def _points_back(text):
    """Tell whether there is an order, and nothing up to it that may be the name of something."""
    clauses = re.split(r"[;.!?]|\be\b", text)
    orders = [place for place, clause in enumerate(clauses) if ORDER.search(clause)]
    if not orders:
        return False
    said = ORDER.sub(" ", " ".join(clauses[: orders[-1] + 1]))
    return all(stem(word) in POINTING for word in re.findall(r"\w+", said.lower()))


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
        found = _read_changed(ready, wanted)
    right = [device for device in ready if found.get(device, {}).get("state") == wanted]
    lines = [f"{done}: {', '.join(chosen[device] for device in right)}."] if right else []
    lines += [
        f"Não consegui {action}: {name} ({_state(found.get(device))})."
        for device, name in chosen.items()
        if device not in right
    ]
    return "\n".join(lines)


def _read_changed(changed, wanted):
    """Read the devices after an order. Some lamps take a moment to answer, so they are given time to do it."""
    end = time.monotonic() + SETTLE
    while True:
        found = _read()
        if all(found.get(device, {}).get("state") == wanted for device in changed) or time.monotonic() >= end:
            return found
        time.sleep(LOOK_AGAIN)


def answers():
    """Ask Home Assistant only whether it is there and takes the token."""
    _request("GET", "")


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
