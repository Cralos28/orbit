"""Notice what is worth asking the user about their memories.

`find` looks for something lasting in a message, and `outdated` for a memory that a new one makes
false. The model only points at them. The user always decides, so nothing is saved or deleted here.
"""

import json
import re
from datetime import date

from orbit import redact
from orbit import llm, passing
from orbit.context import stems
from orbit.dates import settle_end

# "Tem de entregar o IRS até sexta" is something to do, not a fact.
TO_DO = re.compile(r"(tem|terá) (de|que)|precisa|deve\b|falta", re.IGNORECASE)
UNTIL = re.compile(r"\baté\b", re.IGNORECASE)  # In an old message, that day may be over.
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

# "Braga" says nothing alone, but it does after "vai chover onde moro?" and "em que cidade moras?".
ANSWER_PROMPT = """Read a short talk between a user and an assistant. The assistant asked something and the user answered.
In "fact" write what the answer tells about the user's own life, as a short sentence in European Portuguese
without a subject, or "". Use the questions to understand it: when they speak of where the user lives or works, of their
family, or of what they have, do, like or cannot eat, the answer is a fact about that.
When the answer only chooses a place, a thing or a detail for this one request, the fact is "".
In "about" say whose life it is: "user", "family", "other" or "nobody".
In "lasts" say how long the fact stays true: "years", "days", or "none" when there is no fact.
Examples:
User: "Há farmácias abertas ao pé de minha casa?" Assistant: "Para procurar farmácias onde moras, podes dizer-me o nome da zona." User: "arroios, lisboa" -> {"fact": "Mora em Arroios, Lisboa", "about": "user", "lasts": "years"}
User: "Há farmácias abertas?" Assistant: "Em que zona?" User: "arroios, lisboa" -> {"fact": "", "about": "nobody", "lasts": "none"}
User: "Que livro ofereço ao meu pai?" Assistant: "Que temas lhe interessam?" User: "história" -> {"fact": "O pai gosta de história", "about": "family", "lasts": "years"}
User: "Sugere um livro." Assistant: "Sobre que tema?" User: "história" -> {"fact": "", "about": "nobody", "lasts": "none"}
User: "A que horas saio para a escola?" Assistant: "Onde estudas?" User: "em Tomar" -> {"fact": "Estuda em Tomar", "about": "user", "lasts": "years"}
User: "Sugere um chá." Assistant: "Dormes bem?" User: "não, acordo quase todas as noites" -> {"fact": "Acorda quase todas as noites", "about": "user", "lasts": "years"}
User: "Quando acaba?" Assistant: "O que é que acaba?" User: "a garantia do telemóvel" -> {"fact": "", "about": "nobody", "lasts": "none"}
User: "Quanto tempo demora a viagem?" Assistant: "De onde até onde?" User: "de Tomar a Lagos" -> {"fact": "", "about": "nobody", "lasts": "none"}"""
# The home is found by the code: with one typing mistake in the question, the model missed it.
HOME = re.compile(r"\b(moro|vivo|moras|vives)\b")
ASKED_PLACE = re.compile(r"\b(cidade|zona|localidade|terra|freguesia|concelho|onde (tu )?(moras|vives))\b")
PLACE = re.compile(r"(?:(?:moro|vivo|é|e|fica) )?(?:(em|no|na|nos|nas) )?([^\W\d][\w' -]+(?:, ?[^\W\d][\w' -]+)?)[.!]?", re.IGNORECASE)
NOT_A_PLACE = re.compile(r"^(sim|nao|ola|ok|deixa|esquece|obrigad\w|para|cancela|aqui|ali|em casa|na minha)\b")
SMALL_WORDS = {"de", "da", "do", "das", "dos", "e", "a", "o"}
ANSWERED = 'User: "{question}" Assistant: "{answer}" User: "{text}"'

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


def find(client, text, known, interrupted, before=None):
    """Return a lasting fact that the message tells about the user, or None.

    A fact also lasts when it says until when, as in "Está de férias até dia 10". `known` are the
    facts already saved or refused. `before` is the exchange before the message: if Orbit asked
    something in it, the message may be the answer. Gives up when the user needs the model.
    """
    answers = bool(before) and passing.asks(before[1]) and not passing.is_question(text)
    if len(text) > MAX_TEXT or (len(text.split()) < 2 and not answers):
        return None
    prompt = ANSWER_PROMPT if answers else PROMPT
    if answers:
        home = _home(before, text)
        if home:
            return None if _is_known(home, known) else home
        text = ANSWERED.format(question=before[0][:MAX_TEXT], answer=before[1][:MAX_TEXT], text=text)
    found = _ask(client, prompt, text, SCHEMA, interrupted)
    if found is None:
        return None
    fact, end = settle_end(" ".join(found["fact"].split()), date.today())
    lasts = found["lasts"] == "years" or (end and not TO_DO.match(fact))
    wanted = fact and lasts and found["about"] in ("user", "family")
    if wanted and redact.hide(fact) != fact:
        return None  # Never offered as a memory.
    return fact if wanted and not _is_known(fact, known) else None


def _home(before, text):
    """Return where the user lives, if that is what Orbit had asked, or None."""
    question, answer = map(passing.plain, before)
    place = PLACE.fullmatch(text.strip())
    if not (HOME.search(question) or HOME.search(answer)) or not ASKED_PLACE.search(answer) or not place:
        return None
    if NOT_A_PLACE.search(passing.plain(text)) or passing.tells(text) or len(text.split()) > 5:
        return None
    name = " ".join(word if word in SMALL_WORDS else word[0].upper() + word[1:] for word in place[2].split())
    return f"Vive {(place[1] or 'em').lower()} {name}"


def find_old(client, text, memories, known, interrupted, before=None):
    """Like `find`, for an old conversation. What is known now is newer, so it is right when they disagree."""
    fact = find(client, text, known, interrupted, before)
    if fact is None or UNTIL.search(fact) or outdated(client, fact, memories, interrupted):
        return None
    return fact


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
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": text}]
    stream = llm.write(client, messages, OPTIONS, schema)
    pieces = []
    try:
        for piece in stream:
            if interrupted():
                return None
            pieces.append(piece)
        return json.loads("".join(pieces))
    except (ConnectionError, ValueError):
        return None
    finally:
        stream.close()


def _is_known(fact, known):
    """Tell whether one of the known facts already has all the subjects of this one."""
    subjects = _subjects(fact)
    return any(fact == other or (subjects and subjects <= _subjects(other)) for other in known)


def _subjects(fact):
    """"Vive em Braga" and "Mora em Braga" are the same."""
    return {"vive" if stem == "mora" else stem for stem in stems(fact)}
