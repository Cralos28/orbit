"""Routines such as "modo cinema": several lights and sockets changed by one name.

The user makes them on the page, and the code recognises them, without the model. They run only when asked:
nothing is scheduled. Only devices that Orbit already controls can be in one.
"""

import re

from orbit import db, home
from orbit.passing import plain

MAX_NAME = 40
# The whole message must be the name, alone or after one of these. "Desliga o modo cinema" does not run it.
ASKED = r"(?:(?:ativa|ativar|liga|ligar|faz|fazer|inicia|iniciar|corre|mete|poe) )?(?:[oa] )?(?:rotina )?"
POLITE = r"(?: (?:por favor|se faz favor|orbit))?"


def _said(text):
    return " ".join(re.findall(r"\w+", plain(text)))


def asked(conn, text):
    """Return the routine that the message asks for, or None."""
    if text.rstrip().endswith("?") or not home.devices():
        return None
    said = _said(text)
    for routine in db.routines(conn):
        if re.fullmatch(ASKED + re.escape(_said(routine["name"])) + POLITE, said):
            return routine
    return None


def save(conn, name, steps):
    """Create a routine, or replace the one with the same name. `steps` are {device, action}."""
    name = " ".join(name.split())
    said = _said(name)
    if not 2 < len(said) or len(name) > MAX_NAME:
        raise home.Refused(f"O nome precisa de ter entre 3 e {MAX_NAME} letras.")
    # "Liga a luz da sala" must stay an order for that lamp.
    if said in {_said(device) for device in home.devices().values()}:
        raise home.Refused("Já há um aparelho com esse nome. Escolhe outro.")
    able = _able()
    chosen = {}
    for step in steps:
        if not isinstance(step, dict) or step.get("device") not in able or step.get("action") not in home.ACTIONS:
            raise home.Refused("Uma rotina só pode ligar ou desligar aparelhos que o Orbit controla.")
        chosen[step["device"]] = step["action"]
    if not chosen:
        raise home.Refused("Escolhe pelo menos um aparelho.")
    db.save_routine(conn, name, [{"device": device, "action": action} for device, action in chosen.items()])


def _able():
    """Return the name of each device that can be turned on and off."""
    return {device: name for device, name in home.devices().items() if name in home.controlled()}


def run(routine):
    """Change the devices and return what really happened, in Portuguese."""
    able = _able()
    lines = []
    for action in home.ACTIONS:
        names = [able[step["device"]] for step in routine["steps"] if step["action"] == action and step["device"] in able]
        if names:
            try:
                lines.append(home.control(names, action))
            except home.HomeError:
                lines.append(f"Não consegui {action}: {', '.join(names)}. O Home Assistant não responde.")
    if any(step["device"] not in able for step in routine["steps"]):
        lines.append("Esta rotina tem aparelhos que já não controlo. Podes refazê-la nas Definições.")
    return "\n".join(lines)
