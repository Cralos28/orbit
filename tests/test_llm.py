from types import SimpleNamespace

import httpx
import pytest
from ollama import ResponseError

from orbit import agent, config, llm


class Model:
    """Writes two pieces, or fails when all of it has to go to the graphics card."""

    def __init__(self, error=None, after=0):
        self.error, self.after, self.requests = error, after, []

    def chat(self, **request):
        self.requests.append(request)
        pieces = ["Olá", None]
        if self.error and "num_gpu" in request["options"]:
            pieces = pieces[: self.after]
        for piece in pieces:
            yield SimpleNamespace(message=SimpleNamespace(content=piece))
        if len(pieces) < 2:
            raise self.error

    def generate(self, **request):
        self.requests.append(request)


def write(model):
    return list(llm.write(model, [], {"temperature": 0}))


@pytest.fixture(autouse=True)
def full_gpu(monkeypatch):
    monkeypatch.setattr(config, "FULL_GPU", True)


def test_loading_and_writing_use_the_same_settings():
    model = Model()
    llm.load(model)
    assert write(model) == ["Olá", ""]
    loaded, written = model.requests
    assert loaded["options"] == {"num_ctx": config.CONTEXT_TOKENS, "num_gpu": llm.ALL_LAYERS}
    assert written["options"] == {"temperature": 0, **loaded["options"]}
    assert written["keep_alive"] == loaded["keep_alive"] == config.KEEP_LOADED


def test_a_model_that_does_not_fit_goes_back_to_what_ollama_decides():
    model = Model(ResponseError("out of memory", 500))
    assert write(model) == write(model) == ["Olá", ""]
    # It tries only once.
    assert ["num_gpu" in request["options"] for request in model.requests] == [True, False, False]


@pytest.mark.parametrize(
    "error, after, raised",
    [
        (ResponseError("no such model", 404), 0, ResponseError),
        (ResponseError("broken", 500), 1, ResponseError),  # Part of the answer is already shown.
        (httpx.ReadError("off"), 0, ConnectionError),
    ],
)
def test_other_problems_are_not_hidden(error, after, raised):
    model = Model(error, after)
    with pytest.raises(raised):
        write(model)
    assert len(model.requests) == 1
    assert config.FULL_GPU


def test_a_model_that_does_not_answer_is_given_up(monkeypatch):
    class Slow:
        def chat(self, **request):
            def parts():
                raise httpx.ReadTimeout("slow")
                yield

            return parts()

    with pytest.raises(llm.NotAnswering):
        list(llm.write(Slow(), [], {}))
    assert "demorou" in agent.explain_error(llm.NotAnswering())
