from datetime import date

from orbit.prompt import build_system_prompt


def test_prompt_has_today_and_next_friday_across_new_year():
    prompt = build_system_prompt(date(2026, 12, 27), "", "", "")
    assert "Today is domingo, 27 de dezembro de 2026 = 2026-12-27." in prompt
    assert "- sexta-feira, 1 de janeiro de 2027 = 2027-01-01" in prompt
    assert "- domingo, 3 de janeiro de 2027" in prompt


def test_prompt_includes_memories_and_tasks():
    prompt = build_system_prompt(
        date(2026, 12, 27), "id 1: É alérgico a amendoim", "id 2: Luz", "id 3: Gás"
    )
    for text in ("id 1: É alérgico a amendoim", "id 2: Luz", "id 3: Gás"):
        assert text in prompt
