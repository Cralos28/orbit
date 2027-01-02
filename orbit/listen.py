"""Decide what to do with what is heard: whether it is for Orbit, and what was asked.

What is said before "Hey Orbit" is thrown away at once. It is never saved or given to the model.
"""

import re
import threading
import time
import unicodedata

# After an answer, Orbit keeps listening for this long. Then it needs to hear its name again.
CONVERSATION = 10
# To look for the name, the start of the phrase is enough. The television may talk for a long time.
NAME_SECONDS = 3
NAME_WORDS = 4

# The model writes the name in many ways: "Hey Orbit", "Airbit", "Olá Arbit", "A or beat".
NAME = re.compile(
    r"(?!sou|eusou|chamo|el[ea]|isto|este|esse|meu|pelo|com)[a-z]{0,6}?[aeiou]rb(i|e|ea|ee|ie|y|ei)(t|d|te|de|to|tt|th)"
    r"|(hey|hei|ei|ai|ola|em|ay|the|a|e|o)?(orbita|obit|orbi|orvit|iorb)"
    r"|(hey|hei|ei|ai|ola|em|ay|the|a|e|o)[aeiou]?r[aeo]?[bv]i(t|d)[eo]?"
)
# "Sou o Orbit" does not call it: Orbit may hear itself.
# "A órbita da Lua" and "O árbitro" are not the name.
NOT_THE_NAME = re.compile(r"[ao]?(orbita|arbitro)")
STOP = set("para parar podesparar cala calate calat kalat chega jachega silencio espera stop".split())
# Nothing else may follow the yes: "sim, mas espera" is not one.
YES = re.compile(
    r"(sim )?(sim|claro|confirmo|quero|pode ser|podes|podes apagar|apaga|troca)( por favor| obrigad[oa])?"
)
NO = re.compile(r"no|nao( \w+){0,3}|cancela|deixa estar|esquece")
# What may go with a yes that repeats the question, besides its words.
YES_FILLER = set("o a os as isso isto essa esse essas esses esta este estas estes por favor orbit podes pode entao la".split())

# "Ok, obrigado", "é tudo", "até logo": the conversation is over. The first words may be anything short, but
# "como se diz obrigado" is a question.
GOODBYE = re.compile(
    r"(\w+ ){0,2}?(muito )?(o?brigad[oa]|e tudo|era so isso|e so isso|adeus|ate (logo|ja|amanha|depois))"
    r"( orbit| por tudo| pela ajuda| (por|para) \w+| por agora| e tudo| adeus| ate (logo|ja|amanha|depois))*"
    r"|(\w+ )?(nao preciso de mais nada|(podes |vai )?(desligar|desliga|desliga te|dormir|descansar|dorme|descansa))"
)
A_QUESTION = re.compile(r"\b(como|que|quem|qual|quando|porque|diz|dizer|significa)\b")


def is_goodbye(text):
    """Tell whether the whole phrase only ends the conversation."""
    said = _words(text)
    return bool(GOODBYE.fullmatch(said)) and not A_QUESTION.search(said)


def after_name(text):
    """Return what was said after Orbit's name, or None if the phrase does not start with it."""
    words = list(re.finditer(r"[^\s,.;:!?…-]+", text))
    for count in range(1, min(NAME_WORDS, len(words)) + 1):
        start = _plain("".join(word.group() for word in words[:count]))
        if NAME.fullmatch(start) and not NOT_THE_NAME.fullmatch(start):
            return text[words[count - 1].end() :].lstrip(" ,.;:!?…-")
    return None


def yes_or_no(text):
    """Return True or False for a clear answer, and None for anything else."""
    said = _words(text)
    if NO.fullmatch(said):
        return False
    return True if YES.fullmatch(said) else None


def restates(text, question):
    """Tell whether a yes only repeats what is asked: "sim, apaga a memória".

    Only the words of the question itself count, not of what it lists: "sim, apaga o café" may mean that
    the rest of the list stays.
    """
    words = _words(text).split()
    if len(words) < 2 or words[0] not in ("sim", "claro", "confirmo"):
        return False
    asked = _words(question.split("\n")[0]).split()
    # "Apaga" is in "Apagar", and "memória" in "memórias".
    return all(
        word in YES_FILLER or word in asked or (len(word) > 3 and any(other.startswith(word) for other in asked))
        for word in words[1:]
    )


def _words(text):
    return " ".join(re.findall(r"\w+", _plain(text)))


def _plain(text):
    letters = unicodedata.normalize("NFD", text.lower())
    return "".join(letter for letter in letters if not unicodedata.combining(letter))


class Listener:
    """One conversation by voice. The page sends it the sound, a quarter of a second at a time."""

    def __init__(self, detector, hear, rate, clock=time.monotonic):
        self._detector = detector
        self._hear = hear  # Turns sound into text.
        self._start = int(NAME_SECONDS * rate)
        self._clock = clock
        self._lock = threading.Lock()
        self._over_orbit = False  # The current phrase was said while Orbit was working or speaking.
        self._ended = False  # The user ended the conversation, and the page is still stopping Orbit.
        self._until = clock() + CONVERSATION  # Whoever turns on the voice is about to speak.

    def add(self, samples, busy):
        """Take in more sound and tell the page what to do. `busy`: Orbit is working or speaking.

        `text` is what was asked, `called` that the name was said, `stop` that Orbit must be quiet,
        and `answer` a clear yes or no. `awake` and `speaking` are for the page to show.
        """
        with self._lock:
            self._ended = self._ended and busy
            awake = (busy and not self._ended) or self._clock() < self._until
            self._detector.add(samples)
            speaking = self._detector.speaking
            self._over_orbit = self._over_orbit or (busy and speaking)
            heard = {"text": None, "called": False, "stop": False, "answer": None}
            for phrase in self._detector.phrases():
                over_orbit = busy or self._over_orbit
                found = self._understand(phrase, awake and not over_orbit, over_orbit)
                self._over_orbit = False
                if found:
                    heard = found
                    awake = not found["stop"]
            if not speaking:
                self._over_orbit = False
            if heard["stop"]:
                self._until = 0
                self._ended = True
            elif awake and (busy or speaking or heard["called"] or heard["text"]):
                self._until = self._clock() + CONVERSATION
            return {**heard, "awake": awake, "speaking": speaking and awake}

    def _understand(self, phrase, expected, over_orbit):
        """Return what a phrase asks for, or None if it is not for Orbit."""
        text = self._hear(phrase) if expected else ""
        if text:
            rest = after_name(text)
        else:
            text, rest = self._called(phrase)
            if rest is None and expected:
                # Sometimes the first way hears nothing. A lone word of the other may be only a cough.
                text = self._hear(phrase, primed=False)
                if len(text.split()) == 1 and yes_or_no(text) is None:
                    return None
            elif rest is None and not (over_orbit and len(phrase) <= self._start and is_goodbye(text)):
                return None
        called = rest is not None
        text = (rest if called else text).strip()
        text = text[:1].upper() + text[1:]
        if not text and not called:
            return None
        ends = is_goodbye(text)
        # Short words are often misheard. Whoever says the name and one word over Orbit wants silence.
        stop = ends or _words(text).replace(" ", "") in STOP or (over_orbit and len(text.split()) == 1)
        return {
            "text": None if stop else text or None,
            "called": called,
            "stop": stop,
            "answer": yes_or_no(text),
        }

    def _called(self, phrase):
        """Look for the name at the start of a phrase. Return the text, and what follows the name or None."""
        start = phrase[: self._start]
        whole = self._hear(start)
        if after_name(whole) is None:
            # Each way of hearing finds some names that the other misses.
            other = self._hear(start, primed=False)
            if after_name(other) is None:
                return whole, None
            return other, after_name(other if len(phrase) <= self._start else self._hear(phrase, primed=False))
        if len(phrase) > self._start:
            whole = self._hear(phrase)
        return whole, after_name(whole)
