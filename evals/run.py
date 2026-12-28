"""Run the cases against real models: python -m evals.run [model ...]"""

import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from ollama import Client, ResponseError

from evals.cases import CASES, NOW
from orbit import agent, config, db, tools, weather

# Signs of Brazilian Portuguese. Orbit must speak European Portuguese.
BRAZILIAN = r"\bvocês?\b|\b(estou|estás|está|estão) \w+(ando|endo|indo)\b"


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def fake_forecast(place, day, today):
    """Made-up weather, so that the results do not change: rain tomorrow, dry on other days."""
    rainy = (day - today).days == 1
    code, rain = (63, 90) if rainy else (0, 0)
    forecast = {
        "daily": {
            "weather_code": [code],
            "temperature_2m_min": [9],
            "temperature_2m_max": [21],
            "precipitation_probability_max": [rain],
        },
        "current": {"weather_code": 0, "temperature_2m": 17},
    }
    return weather._describe({"name": place, "country": "Portugal"}, forecast, day, today)


class Accept(agent.Interface):
    """Say yes to every confirmation, so that a wrong deletion shows up as a failure."""

    def confirm(self, question):
        return True


class EvalClient:
    """Repeatable answers, and no time spent writing the ones that are not checked."""

    def __init__(self, client, write_reply):
        self.client = client
        self.write_reply = write_reply

    def chat(self, format, options, **request):
        if format is None and not self.write_reply:
            return (part for part in [SimpleNamespace(message=SimpleNamespace(content="-"))])
        return self.client.chat(format=format, options={**options, "seed": 1}, **request)


def prepare(conn, case):
    for title, due_date, due_time in case.tasks + case.completed:
        task_id = db.create_task(conn, title, due_date, due_time)
        if (title, due_date, due_time) in case.completed:
            db.complete_task(conn, task_id)
    for memory in case.memories:
        db.save_memory(conn, memory)
    for question, answer in case.history:
        db.save_exchange(conn, question, answer)


def same(found, wanted):
    """Tell whether each found item matches a different wanted one, in any order.

    The first part of an item is a regular expression; the others must be equal.
    """
    left = list(wanted)
    for item in found:
        match = next(
            (w for w in left if re.search(w[0], item[0], re.IGNORECASE) and w[1:] == item[1:]),
            None,
        )
        if match is None:
            return False
        left.remove(match)
    return not left


def problems(conn, case, answer):
    """List what is different from what the case wants."""
    open_tasks = [(t["title"], t["due_date"], t["due_time"]) for t in db.open_tasks(conn)]
    completed = [(t["title"],) for t in db.completed_tasks(conn)]
    memories = [(m["content"],) for m in db.list_memories(conn)]

    def wanted(after, before):
        return [(text,) for text in (before if after is None else after)]

    want_tasks = case.tasks if case.want_tasks is None else case.want_tasks
    want_completed = wanted(case.want_completed, [task[0] for task in case.completed])
    want_memories = wanted(case.want_memories, case.memories)

    found = []
    if not same(open_tasks, want_tasks):
        found.append(f"tasks {open_tasks}")
    if not same(completed, want_completed):
        found.append(f"completed {completed}")
    if not same(memories, want_memories):
        found.append(f"memories {memories}")
    if case.reply:
        missing = [r for r in case.reply if not re.search(r, answer, re.IGNORECASE)]
        if missing or re.search(BRAZILIAN, answer, re.IGNORECASE):
            found.append(f"answer {answer!r}")
    return found


def run_case(client, case):
    """Run one case on an empty database and return its problems."""
    with tempfile.TemporaryDirectory() as folder:
        conn = db.connect(Path(folder) / "eval.db")
        try:
            prepare(conn, case)
            answer = agent.ask(EvalClient(client, bool(case.reply)), conn, case.text, Accept())
            return problems(conn, case, answer)
        finally:
            conn.close()


def run_model(client, model):
    config.MODEL = model
    client.generate(model=model)  # Load it first, so that the first case is not slower.
    results, seconds = {}, []
    for case in CASES:
        start = time.perf_counter()
        found = run_case(client, case)
        seconds.append(time.perf_counter() - start)
        results.setdefault(case.group, []).append(not found)
        print("FAIL" if found else "ok  ", f"{seconds[-1]:5.1f}s", case.text, *found, flush=True)
    passed = [ok for group in results.values() for ok in group]
    groups = ", ".join(f"{name} {sum(oks)}/{len(oks)}" for name, oks in results.items())
    return f"{model}: {sum(passed)}/{len(passed)} ({groups}), median {median(seconds):.1f}s"


def main():
    agent.datetime = FixedClock
    tools._now = lambda: NOW
    weather.get_forecast = fake_forecast
    config.WEATHER_ENABLED, config.HOME_PLACE = True, ""
    client = Client(host=config.OLLAMA_HOST, timeout=180)
    summaries = []
    for model in sys.argv[1:] or [config.MODEL]:
        print(f"\n== {model}")
        try:
            summaries.append(run_model(client, model))
        except (ConnectionError, ResponseError) as error:
            summaries.append(f"{model}: {agent.explain_error(error)}")
    print("", *summaries, sep="\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
