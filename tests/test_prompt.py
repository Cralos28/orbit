from datetime import datetime

import pytest

from orbit.prompt import NO_REMINDERS, build_reply_prompt, build_system_prompt


def test_prompt_has_today_and_next_friday_across_new_year():
    prompt = build_system_prompt(datetime(2026, 12, 27, 18, 5), "")
    assert "Today is domingo, 27 de dezembro de 2026 = 2026-12-27." in prompt
    assert prompt.endswith("Right now it is domingo, 27 de dezembro de 2026, 18:05.")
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
    assert "About the user, only if it matters for the answer:\n- Gosta de chá\n" in prompt
    assert prompt.endswith("Quanto é?")


def test_reply_prompt_does_not_mention_missing_memories():
    assert "About the user" not in build_reply_prompt("Olá", [], [], datetime(2026, 12, 27, 18, 5))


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
