from datetime import datetime

from orbit.prompt import build_reply_prompt, build_system_prompt


def test_prompt_has_today_and_next_friday_across_new_year():
    prompt = build_system_prompt(datetime(2026, 12, 27, 18, 5), "", "", "")
    assert "Today is domingo, 27 de dezembro de 2026 = 2026-12-27." in prompt
    assert prompt.endswith("Right now it is domingo, 27 de dezembro de 2026, 18:05.")
    assert "- sexta-feira, 1 de janeiro de 2027 = 2027-01-01" in prompt
    assert "- domingo, 3 de janeiro de 2027" in prompt


def test_prompt_includes_memories_and_tasks():
    prompt = build_system_prompt(
        datetime(2026, 12, 27, 18, 5), "É alérgico a amendoim (id 1)", "Luz (id 2)", "Gás (id 3)"
    )
    for text in ("É alérgico a amendoim (id 1)", "Luz (id 2)", "Gás (id 3)"):
        assert text in prompt


def test_reply_prompt_has_the_days_and_what_was_done():
    prompt = build_reply_prompt(
        "Paga a luz", ["Task 1 created: Luz."], ["Gosta de chá"], datetime(2026, 12, 27, 18, 5)
    )
    assert "- hoje: domingo, 27 de dezembro de 2026\n" in prompt
    assert "- amanhã: segunda-feira, 28 de dezembro de 2026\n" in prompt
    assert "- domingo, 3 de janeiro de 2027\n" in prompt
    assert "- Task 1 created: Luz." in prompt
    assert "About the user, only if it matters for the answer:\n- Gosta de chá\n" in prompt
    assert prompt.endswith("Paga a luz")


def test_reply_prompt_does_not_mention_missing_memories():
    assert "About the user" not in build_reply_prompt("Olá", [], [], datetime(2026, 12, 27, 18, 5))
