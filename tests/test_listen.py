import pytest

from orbit.listen import CONVERSATION, Listener, after_name, is_goodbye, restates, yes_or_no

QUIET = {"text": None, "called": False, "stop": False, "answer": None}


@pytest.mark.parametrize("heard, rest", [
    ("Hey Orbit, que horas são?", "que horas são?"),
    ("Ei orbit.", ""),
    ("Olá Arbit, tudo bem.", "tudo bem."),
    ("Orbit para", "para"),
    ("A or beat vai chover", "vai chover"),
    ("Airbit, qual é a capital da Noruega?", "qual é a capital da Noruega?"),
    ("Que horas são, Orbit?", None),
    ("Sou o Orbit.", None),
    ("A órbita da Lua", None),
    ("O árbitro marcou penálti", None),
    ("Ele orbit à volta dela", None),
    ("Habito em Lisboa", None),
    ("Olá Roberto", None),
    ("Obrigado", None),
    ("", None),
])
def test_the_name_must_come_first(heard, rest):
    assert after_name(heard) == rest


@pytest.mark.parametrize("said, answer", [
    ("Sim.", True),
    ("Sim, por favor.", True),
    ("Sim, podes apagar.", True),
    ("Não.", False),
    ("Não, obrigado.", False),
    ("Cancela", False),
    ("Sim, mas espera.", None),
    ("Sim, não sei", None),
    ("Que horas são?", None),
    ("", None),
])
def test_only_a_clear_answer_counts(said, answer):
    assert yes_or_no(said) is answer


@pytest.mark.parametrize("said, over", [
    ("Ok, obrigado!", True),
    ("Obrigada.", True),
    ("Está bem, muito obrigado.", True),
    ("Não, obrigado.", True),
    ("Obrigado, Orbit, até logo.", True),
    ("Pronto, é tudo.", True),
    ("Não preciso de mais nada.", True),
    ("Podes desligar.", True),
    ("Ok.", False),
    ("Como se diz obrigado?", False),
    ("O que é tudo?", False),
    ("Obrigado, e amanhã?", False),
    ("Desliga a luz.", False),
    ("Quanto é tudo junto?", False),
])
def test_thanks_and_goodbyes_end_the_conversation(said, over):
    assert is_goodbye(said) is over


class Room:
    """A listener where each sound is the text of the phrase that ends there."""

    def __init__(self):
        self.now = 100
        self.speaking = False
        self.phrase = None
        self.listener = Listener(self, lambda sound, primed=True: sound, 16_000, lambda: self.now)

    def add(self, samples):
        self.phrase = samples or None

    def phrases(self):
        return [self.phrase] if self.phrase else []

    def say(self, text="", busy=False):
        result = self.listener.add(text, busy)
        return {key: result[key] for key in QUIET}, result["awake"]


@pytest.fixture
def room():
    return Room()


def test_the_name_is_needed_after_a_silence(room):
    assert room.say("Que horas são?") == ({**QUIET, "text": "Que horas são?"}, True)
    room.now += CONVERSATION + 1
    assert room.say("Que horas são?") == (QUIET, False)
    assert room.say("Hey Orbit, que horas são?") == ({**QUIET, "text": "Que horas são?", "called": True}, True)
    room.now += CONVERSATION - 1
    assert room.say("E amanhã?")[0]["text"] == "E amanhã?"


def test_the_conversation_lasts_while_orbit_speaks(room):
    for _ in range(5):
        room.now += CONVERSATION - 1
        assert room.say(busy=True) == (QUIET, True)
    room.now += CONVERSATION - 1
    assert room.say("E amanhã?")[0]["text"] == "E amanhã?"


def test_only_the_name_interrupts_orbit(room):
    # Orbit may hear itself.
    assert room.say("A capital é Oslo.", busy=True) == (QUIET, True)
    assert room.say("Orbit, e a da Suécia?", busy=True)[0]["text"] == "E a da Suécia?"


def test_a_phrase_that_started_while_orbit_spoke_is_ignored(room):
    room.speaking = True
    room.say(busy=True)
    room.speaking = False
    assert room.say("A capital é Oslo.")[0] == QUIET
    assert room.say("E a da Suécia?")[0]["text"] == "E a da Suécia?"


def test_the_name_alone_wakes_orbit(room):
    room.now += CONVERSATION + 1
    assert room.say("Hey Orbit") == ({**QUIET, "called": True}, True)
    assert room.say("Que horas são?")[0]["text"] == "Que horas são?"


def test_stop_ends_the_conversation(room):
    assert room.say("Orbit, para!", busy=True) == ({**QUIET, "called": True, "stop": True}, False)
    assert room.say("Que horas são?") == (QUIET, False)


def test_one_word_over_orbit_is_a_misheard_stop(room):
    assert room.say("Orbit, cara.", busy=True)[0]["stop"] is True
    assert room.say("Orbit, amanhã?")[0]["text"] == "Amanhã?"


@pytest.mark.parametrize("other, text", [("Esquece isso.", "Esquece isso."), ("Yeah.", None), ("No.", "No.")])
def test_the_other_way_of_hearing_is_used_when_the_first_hears_nothing(room, other, text):
    room.listener._hear = lambda sound, primed=True: "" if primed else other
    assert room.say("sound")[0]["text"] == text


def test_a_goodbye_needs_no_name(room):
    assert room.say("Ok, obrigado!")[0]["stop"] is True
    assert room.say("Que horas são?") == (QUIET, False)
    assert room.say("Obrigado.") == (QUIET, False)


def test_a_goodbye_over_orbit_also_ends_the_conversation(room):
    assert room.say("Ok, obrigado!", busy=True)[0]["stop"] is True
    # The page takes a moment to stop Orbit.
    assert room.say(busy=True) == (QUIET, False)
    assert room.say("Que horas são?") == (QUIET, False)
    assert room.say("Hey Orbit, que horas são?")[0]["text"] == "Que horas são?"


def test_an_answer_is_told_apart(room):
    assert room.say("Sim.")[0] == {**QUIET, "text": "Sim.", "answer": True}


@pytest.mark.parametrize(
    "said, expected",
    [
        ("Sim, apaga a memória.", True),
        ("sim, podes apagar essas memórias", True),
        ("sim, mas não apagues", False),
        ("não, apaga a memória", False),
        ("sim, apaga o café", False),
        ("apaga a memória", False),
        ("sim, espera", False),
    ],
)
def test_a_yes_may_repeat_the_question(said, expected):
    assert restates(said, "Apagar estas memórias?\n  - Gosta de café") is expected
