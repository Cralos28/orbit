"""Notice when a message says something lasting about the user, to ask if it should be remembered.

The model only points at a possible fact. The user always decides, so nothing is saved here.
"""

import json

import httpx

from orbit import config
from orbit.context import stem, subject_words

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


def find(client, text, known, interrupted):
    """Return a lasting fact that the message tells about the user, or None.

    `known` are the facts already saved or refused. Gives up when the user needs the model.
    """
    if len(text) > MAX_TEXT or len(text.split()) < 2:
        return None
    stream = client.chat(
        model=config.MODEL,
        messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
        format=SCHEMA,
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
        found = json.loads("".join(pieces))
    except (httpx.TransportError, ValueError):
        return None
    finally:
        stream.close()
    fact = " ".join(found["fact"].split())
    lasting = found["lasts"] == "years" and found["about"] in ("user", "family")
    return fact if fact and lasting and not _is_known(fact, known) else None


def _is_known(fact, known):
    """Tell whether one of the known facts already has all the subjects of this one."""
    subjects = _subjects(fact)
    return any(fact == other or (subjects and subjects <= _subjects(other)) for other in known)


def _subjects(fact):
    return {stem(word) for word in subject_words(fact)}
