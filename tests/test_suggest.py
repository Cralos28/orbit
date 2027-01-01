import json
from types import SimpleNamespace

import httpx
import pytest

from orbit import suggest


class Model:
    """Answers with the given fields, one character at a time."""

    def __init__(self, fact="Tem dois gatos", about="user", lasts="years", raw=None, error=None):
        self.answer = raw or json.dumps({"fact": fact, "about": about, "lasts": lasts})
        self.error = error
        self.requests = []

    def chat(self, **request):
        self.requests.append(request)
        for letter in self.answer:
            yield SimpleNamespace(message=SimpleNamespace(content=letter))
        if self.error:
            raise self.error


def find(model, text="Tenho dois gatos.", known=(), interrupted=lambda: False):
    return suggest.find(model, text, known, interrupted)


def test_the_model_sees_only_the_message():
    model = Model()
    assert find(model) == "Tem dois gatos"
    [request] = model.requests
    assert [m["content"] for m in request["messages"]] == [suggest.PROMPT, "Tenho dois gatos."]


@pytest.mark.parametrize(
    "answer",
    [{"lasts": "days"}, {"lasts": "none"}, {"about": "other"}, {"about": "nobody"}, {"fact": " "}],
)
def test_only_lasting_facts_about_the_user_or_the_family(answer):
    assert find(Model(**answer)) is None


def test_a_passing_fact_with_an_end_can_be_remembered_but_not_a_task():
    assert find(Model(fact="Está de férias até 3 de maio de 2030", lasts="days"))
    assert find(Model(fact="Tem de entregar o IRS até 3 de maio de 2030", lasts="days")) is None
    assert find(Model(fact="Está fora até 3 de maio de 2030", lasts="days", about="other")) is None


@pytest.mark.parametrize("known", ["Tem dois gatos", "tem gatos, os dois pretos", "Tem um cão e dois gatos"])
def test_does_not_repeat_what_is_known(known):
    assert find(Model(), known=["É canhoto", known]) is None


def test_a_different_fact_about_the_same_subject_is_new():
    assert find(Model(fact="Tem dois gatos pretos"), known=["Tem dois gatos"])


@pytest.mark.parametrize("text", ["Obrigado", "a b " * 200])
def test_short_and_pasted_messages_do_not_use_the_model(text):
    model = Model()
    assert find(model, text) is None
    assert model.requests == []


def test_gives_up_when_the_user_needs_the_model_or_the_answer_is_broken():
    assert find(Model(), interrupted=lambda: True) is None
    assert find(Model(raw='{"fact": "Te')) is None
    assert find(Model(error=httpx.ReadError("off"))) is None


HOMES = [{"id": 1, "content": "Tem um gato"}, {"id": 2, "content": "Vive em Braga"}]


def outdated(closest, both_true=False, memories=HOMES, fact="Vive em Leiria", **options):
    model = Model(raw=json.dumps({"closest": closest, "both_true": both_true}))
    interrupted = options.get("interrupted", lambda: False)
    return suggest.outdated(model, fact, memories, interrupted), model


def test_finds_the_memory_that_is_no_longer_true():
    found, model = outdated("Vive em Braga")
    assert found == HOMES[1]
    [request] = model.requests
    choices = request["format"]["properties"]["closest"]["enum"]
    assert choices == ["Tem um gato", "Vive em Braga", "none"]


def test_keeps_memories_that_can_both_be_true():
    assert outdated("Vive em Braga", both_true=True)[0] is None
    assert outdated("none")[0] is None
    assert outdated("Vive em Braga", interrupted=lambda: True)[0] is None


def test_a_memory_is_not_compared_with_itself():
    found, model = outdated("none", memories=HOMES[1:], fact="Vive em Braga")
    assert (found, model.requests) == (None, [])


TALK = ("como vai estar o tepo onde moro?", "Para saber o tempo onde vives, podes indicar-me o nome da cidade.")


@pytest.mark.parametrize(
    "text, fact",
    [
        ("arcozelo, valença", "Vive em Arcozelo, Valença"),
        ("no Porto.", "Vive no Porto"),
        ("é vila nova de gaia", "Vive em Vila Nova de Gaia"),
    ],
)
def test_the_home_is_found_without_the_model(text, fact):
    model = Model()
    assert suggest.find(model, text, [], lambda: False, TALK) == fact
    assert suggest.find(model, text, [fact], lambda: False, TALK) is None
    assert model.requests == []


@pytest.mark.parametrize("text", ["não sei", "deixa estar", "moro em Braga", "Porto mas trabalho em Gaia", "4435 Rio Tinto"])
def test_other_answers_about_the_home_are_left_to_the_model(text):
    model = Model()
    suggest.find(model, text, [], lambda: False, TALK)
    assert len(model.requests) == 1


def test_the_model_reads_an_answer_with_what_was_asked():
    model = Model(fact="A mulher gosta de jardinagem", about="family")
    talk = ("Que prenda dou à minha mulher?", "De que é que ela gosta?")
    assert suggest.find(model, "jardinagem", [], lambda: False, talk) == "A mulher gosta de jardinagem"
    prompt, text = [m["content"] for m in model.requests[0]["messages"]]
    assert prompt == suggest.ANSWER_PROMPT
    assert all(part in text for part in (*talk, "jardinagem"))


def test_a_place_for_one_request_is_not_a_home():
    model = Model(fact="", about="nobody", lasts="none")
    assert suggest.find(model, "Évora", [], lambda: False, ("Que tempo faz amanhã?", "Em que cidade?")) is None


def test_what_orbit_offers_is_not_a_question_to_answer():
    model = Model()
    suggest.find(model, "Tenho dois gatos.", [], lambda: False, ("Olá", "Olá, Carlos. Como posso ajudar-te hoje?"))
    assert model.requests[0]["messages"][0]["content"] == suggest.PROMPT


def test_the_same_home_is_not_suggested_twice():
    assert suggest.find(Model(), "arcozelo, valenca", ["Mora em Arcozelo, em Valença"], lambda: False, TALK) is None


def test_an_old_fact_is_dropped_when_it_ends_or_something_newer_is_known(monkeypatch):
    memories = [{"content": "Vive em Faro"}]

    def old(fact, lasts="years"):
        return suggest.find_old(Model(fact=fact, lasts=lasts), "Uma mensagem antiga.", memories, [], lambda: False)

    monkeypatch.setattr(suggest, "outdated", lambda client, fact, memories, interrupted: memories[0] if "Vive" in fact else None)
    assert old("Tem dois gatos") == "Tem dois gatos"
    assert old("Vive em Braga") is None
    assert old("Está de férias até 3 de maio de 2030", "days") is None
