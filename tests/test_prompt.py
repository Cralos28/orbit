from datetime import datetime

import pytest

from orbit import config
from orbit.prompt import (
    NO_REMINDERS, ONLY_READS,
    ONLY_A_REMARK,
    SPOKEN,
    build_reply_prompt,
    build_system_prompt,
)


def test_prompt_has_today_and_next_friday_across_new_year():
    prompt = build_system_prompt(datetime(2026, 12, 27, 18, 5), "")
    assert "Today is domingo, 27 de dezembro de 2026 = 2026-12-27." in prompt
    # The time is apart: with it here, the model would read everything again every minute.
    assert prompt == build_system_prompt(datetime(2026, 12, 27, 18, 6), "")
    reply = build_reply_prompt("Que horas são?", [], [], datetime(2026, 12, 27, 18, 5))
    assert reply.startswith("Right now it is domingo, 27 de dezembro de 2026, 18:05.")
    assert "- sexta-feira, 1 de janeiro de 2027 = 2027-01-01" in prompt
    assert "- domingo, 3 de janeiro de 2027" in prompt


def test_prompt_includes_memories():
    prompt = build_system_prompt(datetime(2026, 12, 27, 18, 5), "É alérgico a amendoim (id 1)")
    assert "É alérgico a amendoim (id 1)" in prompt


def test_reply_prompt_has_the_days_and_what_was_done():
    prompt = build_reply_prompt(
        "Quanto é?", ["2+2 = 4"], ["Gosta de chá"], datetime(2026, 12, 27, 18, 5)
    )
    assert "- hoje: domingo, 27 de dezembro de 2026\n" in prompt
    assert "- amanhã: segunda-feira, 28 de dezembro de 2026\n" in prompt
    assert "- domingo, 3 de janeiro de 2027\n" in prompt
    assert "- 2+2 = 4" in prompt
    assert "the facts are right:\n- Gosta de chá\n" in prompt
    assert prompt.endswith("Quanto é?")


def test_only_a_spoken_answer_is_asked_to_be_short():
    now = datetime(2026, 12, 27, 18, 5)
    assert SPOKEN in build_reply_prompt("Que horas são?", [], [], now, aloud=True)
    assert SPOKEN not in build_reply_prompt("Que horas são?", [], [], now)


@pytest.mark.parametrize("question, danger", [
    ("Estou com dores no peito", True),
    ("O meu pai não consegue respirar", True),
    ("O meu gato está doente", False),
    ("Dói-me a cabeça", False),
])
def test_only_danger_brings_the_emergency_number(question, danger):
    assert ("112" in build_reply_prompt(question, [], [], datetime(2026, 12, 27, 18, 5))) is danger


def test_the_manner_uses_the_name_of_the_user(monkeypatch):
    now = datetime(2026, 12, 27, 18, 5)
    assert 'the user by "tu"' in build_reply_prompt("Hoje está frio", [], [], now)
    monkeypatch.setattr(config, "USER_NAME", "Rita")
    assert 'the user, Rita, by "tu"' in build_reply_prompt("Hoje está frio", [], [], now)


@pytest.mark.parametrize("question, link, told", [
    ("Marca dentista na sexta", "https://calendar", True),
    ("Cancela a reunião de amanhã", "https://calendar", True),
    ("O que tenho marcado na agenda?", "https://calendar", False),
    ("Marca dentista na sexta", "", False),
])
def test_orbit_says_that_it_only_reads_the_calendar(monkeypatch, question, link, told):
    monkeypatch.setattr(config, "CALENDAR_URL", link)
    assert (ONLY_READS in build_reply_prompt(question, [], [], datetime(2026, 12, 27, 18, 5))) is told


def test_reply_prompt_does_not_mention_missing_memories():
    assert "the facts are right" not in build_reply_prompt("Olá", [], [], datetime(2026, 12, 27, 18, 5))


@pytest.mark.parametrize("question, told", [
    ("Lembra-me de pagar a luz", True),
    ("Quero que me avises às 9h", True),
    ("Que tarefas tenho?", True),
    ("Lembra-te que gosto de chá", False),
    ("O que é um avisador?", False),
])
def test_only_a_request_for_a_reminder_mentions_them(question, told):
    prompt = build_reply_prompt(question, [], [], datetime(2026, 12, 27, 18, 5))
    assert (NO_REMINDERS in prompt) is told


@pytest.mark.parametrize("question, results, told", [
    ("Hoje está frio", [], True),
    ("Que dia é hoje?", [], False),
    ("Soma 2 e 2", ["2+2 = 4"], False),
    ("Já está, apaga a tarefa", [], False),
])
def test_a_message_that_asks_nothing_gets_a_short_reaction(question, results, told):
    prompt = build_reply_prompt(question, results, [], datetime(2026, 12, 27, 18, 5))
    assert (ONLY_A_REMARK in prompt) is told
    assert ("- amanhã: " in prompt) is not told
