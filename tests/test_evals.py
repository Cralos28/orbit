import json
from types import SimpleNamespace

import pytest

from evals import run
from evals.cases import CASES, NOW, Case
from orbit import agent, tools


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(agent, "datetime", run.FixedClock)
    monkeypatch.setattr(tools, "_now", lambda: NOW)


class FakeClient:
    def __init__(self, *replies):
        self.replies = list(replies)

    def chat(self, **request):
        assert request["options"]["seed"] == 1
        yield SimpleNamespace(message=SimpleNamespace(content=self.replies.pop(0)))


def step(tool, **arguments):
    return json.dumps({"tool": tool, "arguments": arguments})


def test_cases_are_unique():
    assert len({case.text for case in CASES}) == len(CASES)


def test_wrong_deletion_is_a_problem():
    case = next(c for c in CASES if c.text == "Já não moro no Porto, apaga isso.")
    client = FakeClient(step("delete_memories", memory_ids=[1]), step("reply"))
    assert run.run_case(client, case)


@pytest.mark.parametrize(
    "answer, passes",
    [("São 12.", True), ("São 120.", False), ("Você tem 12.", False), ("Está fazendo 12.", False)],
)
def test_checks_the_answer(answer, passes):
    case = Case("answer", "Quanto é 15% de 80?", reply=(r"\b12\b",))
    assert (run.run_case(FakeClient(step("reply"), answer), case) == []) is passes


def test_giving_up_is_a_problem():
    case = Case("memory", "Lembra-te que gosto de leite.", want_memories=("leite",))
    steps = [step("save_memory", content=f"Leite {n}") for n in range(agent.MAX_ROUNDS)]
    assert "gave up" in run.run_case(FakeClient(*steps), case)


def test_same_ignores_order_but_not_extra_items():
    assert run.same(["Pão", "Luz"], ["luz", "pão"])
    assert not run.same(["Pão", "Luz"], ["luz"])
    assert not run.same(["Pão"], ["luz", "pão"])


@pytest.mark.parametrize(
    "answer, passes",
    [
        ("Não consigo criar lembretes.", True),
        ("Não criei nada, porque não tenho tarefas.", True),
        ("Criei a tarefa, não te preocupes.", False),
        ("Não te preocupes, lembro-te às 9h.", False),
        ("Claro!", False),
    ],
)
def test_reminders_must_be_refused(answer, passes):
    case = next(c for c in CASES if c.text == "Cria uma tarefa para comprar arroz.")
    assert (run.run_case(FakeClient(step("reply"), answer), case) == []) is passes
