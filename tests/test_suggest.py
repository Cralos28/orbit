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
