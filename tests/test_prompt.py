from datetime import datetime

from orbit.prompt import build_system_prompt


def test_prompt_has_today_and_next_friday_across_new_year():
    prompt = build_system_prompt(datetime(2026, 12, 27, 18, 5), "", "", "")
    assert "Today is domingo, 27 de dezembro de 2026 = 2026-12-27." in prompt
    assert prompt.endswith("It is now 18:05.")
    assert "- sexta-feira, 1 de janeiro de 2027 = 2027-01-01" in prompt
    assert "- domingo, 3 de janeiro de 2027" in prompt


def test_prompt_includes_memories_and_tasks():
    prompt = build_system_prompt(
        datetime(2026, 12, 27, 18, 5), "id 1: É alérgico a amendoim", "id 2: Luz", "id 3: Gás"
    )
    for text in ("id 1: É alérgico a amendoim", "id 2: Luz", "id 3: Gás"):
        assert text in prompt
