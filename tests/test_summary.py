from datetime import datetime

import pytest

from orbit import config, summary

NOW = datetime(2026, 12, 28, 14, 20)


@pytest.mark.parametrize(
    "hour, hello", [(5, "Boa noite."), (6, "Bom dia."), (13, "Boa tarde."), (20, "Boa noite.")]
)
def test_greeting_depends_on_the_hour(hour, hello):
    assert summary.hello(NOW.replace(hour=hour)) == hello


def test_greets_by_name_only_if_it_is_known(monkeypatch):
    assert summary.hello(NOW) == "Boa tarde."
    monkeypatch.setattr(config, "USER_NAME", "Ana")
    assert summary.hello(NOW) == "Boa tarde, Ana."
