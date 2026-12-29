"""Notice what is worth asking the user about their memories.

`find` looks for something lasting in a message, and `outdated` for a memory that a new one makes
false. The model only points at them. The user always decides, so nothing is saved or deleted here.
"""

import json
import re
from datetime import date

import httpx

from orbit import config
from orbit.context import stems
from orbit.dates import settle_end

# "Tem de entregar o IRS até sexta" is something to do, not a fact.
TO_DO = re.compile(r"(tem|terá) (de|que)|precisa|deve\b|falta", re.IGNORECASE)
MAX_TEXT = 600  # Longer messages are usually pasted from somewhere else.
OPTIONS = {"temperature": 0, "presence_penalty": 0, "num_predict": 100}
SCHEMA = {
    "type": "object",
    "properties": {
        "fact": {"type": "string"},
        "about": {"enum": ["user", "family", "other", "nobody"]},
        "lasts": {"enum": ["years", "days", "none"]},
    },
    "required": ["fact", "about", "lasts"],
}
# The fact comes first: the small model judges better what it has just written.
PROMPT = """Read one message the user sent to a personal assistant.
First write in "fact" what it tells about the user's own life, as a short sentence in European
Portuguese without a subject, or "" if it tells nothing. Keep the names, dates and numbers of the
message exactly. Leave out what the message asks for.
In "about" say whose life it is: "user", "family" (husband, wife, children, parents, pets),
"other" people, or "nobody".
In "lasts" say how long the fact stays true: "years" for birthdays, health, food, home, job, family, things
they own, habits, what they do every week, hobbies and tastes; "days" for moods, pains, plans,
tasks, appointments and what happened today; "none" when there is no fact.
Examples:
"Sou vegetariano, onde almoço?" -> {"fact": "É vegetariano", "about": "user", "lasts": "years"}
"Vivo em Faro." -> {"fact": "Vive em Faro", "about": "user", "lasts": "years"}
"O meu irmão chama-se Rui." -> {"fact": "O irmão chama-se Rui", "about": "family", "lasts": "years"}
"O meu avô faz anos a 8 de junho." -> {"fact": "O avô faz anos a 8 de junho", "about": "family", "lasts": "years"}
"Não tenho carro, que autocarro apanho?" -> {"fact": "Não tem carro", "about": "user", "lasts": "years"}
"Ando a aprender alemão, dá-me um exercício." -> {"fact": "Está a aprender alemão", "about": "user", "lasts": "years"}
"Treino judo às segundas." -> {"fact": "Treina judo às segundas", "about": "user", "lasts": "years"}
"Comecei a trabalhar num banco há um mês." -> {"fact": "Trabalha num banco", "about": "user", "lasts": "years"}
"Preciso de lavar o carro." -> {"fact": "Precisa de lavar o carro", "about": "user", "lasts": "days"}
"Estou com sono." -> {"fact": "Está com sono", "about": "user", "lasts": "days"}
"A Sofia tem um barco." -> {"fact": "A Sofia tem um barco", "about": "other", "lasts": "years"}
"Quanto custa um barco?" -> {"fact": "", "about": "nobody", "lasts": "none"}"""

OUTDATED_PROMPT = """A personal assistant keeps facts about its user. A new fact has just been saved.
In "closest" copy the old fact that speaks of the same thing as the new one, or "none".
In "both_true" say whether that old fact can still be true now that the new one is.
Someone has one home, one main job, one age, and one answer to "how many" or "at what time".
Where someone was born is not where they live, and two things can happen on the same day.
Someone can have several pets, relatives, tastes, allergies, hobbies, languages and vehicles.
Examples:
Old: "Mora em Évora", "Tem um papagaio". New: "Mora em Faro" -> {"closest": "Mora em Évora", "both_true": false}
Old: "Mora em Évora", "Tem um papagaio". New: "Tem uma tartaruga" -> {"closest": "Tem um papagaio", "both_true": true}
Old: "Joga xadrez". New: "Deixou de jogar xadrez" -> {"closest": "Joga xadrez", "both_true": false}
Old: "Joga xadrez". New: "É arquiteto" -> {"closest": "none", "both_true": true}"""
NONE = "none"


def find(client, text, known, interrupted):
    """Return a lasting fact that the message tells about the user, or None.

    A fact also lasts when it says until when, as in "Está de férias até dia 10". `known` are the
    facts already saved or refused. Gives up when the user needs the model.
    """
    if len(text) > MAX_TEXT or len(text.split()) < 2:
        return None
    found = _ask(client, PROMPT, text, SCHEMA, interrupted)
    if found is None:
        return None
    fact, end = settle_end(" ".join(found["fact"].split()), date.today())
    lasts = found["lasts"] == "years" or (end and not TO_DO.match(fact))
    wanted = fact and lasts and found["about"] in ("user", "family")
    return fact if wanted and not _is_known(fact, known) else None


def outdated(client, fact, memories, interrupted):
    """Return the memory that can no longer be true now that `fact` is, or None."""
    others = {memory["content"]: memory for memory in memories if memory["content"] != fact}
    if not others:
        return None
    schema = {
        "type": "object",
        "properties": {
            "closest": {"enum": [*others, NONE]},
            "both_true": {"type": "boolean"},
        },
        "required": ["closest", "both_true"],
    }
    old = ", ".join(f'"{content}"' for content in others)
    found = _ask(client, OUTDATED_PROMPT, f'Old: {old}. New: "{fact}"', schema, interrupted)
    return None if found is None or found["both_true"] else others.get(found["closest"])


def _ask(client, prompt, text, schema, interrupted):
    """Return the model's answer, or None if it is broken or the user needs the model."""
    stream = client.chat(
        model=config.MODEL,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
        format=schema,
        # The same context size as the agent, or Ollama would load the model again.
        options={**OPTIONS, "num_ctx": config.CONTEXT_TOKENS},
        think=False,
        stream=True,
    )
    pieces = []
    try:
        for part in stream:
            if interrupted():
                return None
            pieces.append(part.message.content or "")
        return json.loads("".join(pieces))
    except (httpx.TransportError, ValueError):
        return None
    finally:
        stream.close()


def _is_known(fact, known):
    """Tell whether one of the known facts already has all the subjects of this one."""
    subjects = stems(fact)
    return any(fact == other or (subjects and subjects <= stems(other)) for other in known)
