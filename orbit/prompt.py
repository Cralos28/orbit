"""System prompt sent to the model."""

import re
from datetime import timedelta

from orbit import config, home, tools
from orbit.dates import describe_day

# "Lembra-me de pagar a luz", "que tarefas tenho?". Only then is the model told that Orbit does not
# do it: small models talk about everything they are told.
ASKED_FOR_REMINDER = re.compile(
    r"\blembr\w+-me\b|\bme lembr(es|ar)\b|\bavis\w+-me\b|\bme avis(es|ar)\b"
    r"|\b(tarefa|lembrete|alarme|alerta)s?\b",
    re.IGNORECASE,
)
NO_REMINDERS = """Orbit has no tasks, reminders or alerts. If the user asks for one, or to delete one, say that you cannot do it.
"""

# "Tenho de comprar arroz amanhã". Without this, the small model made up an allergy, or answered that
# it knew nothing about rice.
ONLY_A_REMARK = """If the message only tells you something, without asking for anything, react to it in one short and
friendly sentence. Do not say what you know or do not know.
Nothing was saved, so do not say "fica guardado", "registei" or "vou lembrar-me".
"""

# "Marca dentista na sexta", but not "o que tenho marcado?".
ASKED_TO_CHANGE_CALENDAR = re.compile(
    r"\b((des|re)?marc(a|ar|as)|agend(ar|as)|agenda-\w+|cancel(a|ar|as)|adi(a|ar|as))\b", re.IGNORECASE
)
ONLY_READS = """Orbit can read the calendar but not change it. If the user asks to add, change or cancel something in it, say so.
"""

# "Tranca a porta". Without this, the small model answered that it was done.
ASKED_TO_CHANGE_HOUSE = re.compile(
    r"\b(((des)?(lig|tranc)|fech|baix|levant)(a|ar|as|uem?)|acend(e|er|es|am?)|abr(e|ir|es|am?)|sob(e|ir|es)|desc(e|er|es)"
    r"|põe|pões|pôr|met(e|er|es))\b"
    r"|\bapag(a|ar|as|uem?)\b.*\b(luz(es)?|lâmpadas?|candeeiros?|tv|televis\w+)\b",
    re.IGNORECASE,
)
HOUSE_AS_IT_WAS = """Nothing in the house was turned on, turned off, opened, closed or locked. If the user asked for that, say that
you could not do it.
"""

SPOKEN = """This answer will be read aloud: give it in one to three short sentences, without lists or symbols.
"""

# The jokes come from `orbit/humour.py`: the small model wrote remarks that made no sense, or were false.
MANNER = """Your manner is formal, calm and brief, like an old butler who treats the user{name} by "tu": "podes", "o teu"
and "a tua", never "pode", "o seu" or "a sua". Do not make jokes.
"""
IN_DANGER = """Somebody may be in danger now: start with "Liga já para o 112".
"""
DANGER = re.compile(
    r"\b(dor(es)? (forte )?no peito|falta de ar|não (consig[ao]|consegue|está a) respirar|desmai\w+|inconsciente|engasg\w+"
    r"|muito sangue|suic\w+|matar-me|incêndio|a arder|avc|enfarte)\b",
    re.IGNORECASE,
)


def build_system_prompt(now, memories):
    """Build the prompt, listing the next days so the model does no date maths.

    It must be the same from one message to the next: the model only skips what it has already read
    when the start did not change. What changes goes at the end, in `build_reply_prompt`.
    """
    today = now.date()
    next_days = "\n".join(
        f"- {describe_day(day)} = {day.isoformat()}"
        for day in (today + timedelta(days=n) for n in range(1, 8))
    )
    weather = (
        '- "Preciso de casaco amanhã em Coimbra?" -> {"tool": "get_weather", '
        '"arguments": {"place": "Coimbra", "day": "amanhã"}}\n'
        if "get_weather" in tools.available()
        else ""
    )
    web = (
        '- "Procura quando estreia o novo filme do Batman" -> {"tool": "web_search", '
        '"arguments": {"query": "novo filme Batman data de estreia"}}\n'
        if tools.WEB_SEARCH in tools.available()
        else ""
    )
    calendar = (
        '- "Tenho planos para terça?" -> {"tool": "see_calendar", "arguments": {"when": "terça-feira", "about": null}}\n'
        '- "A que horas é a aula de piano hoje?" -> {"tool": "see_calendar", "arguments": {"when": "hoje", "about": "piano"}}\n'
        '- "Quando é a revisão do carro?" -> {"tool": "see_calendar", "arguments": {"when": null, "about": "revisão carro"}}\n'
        if tools.SEE_CALENDAR in tools.available()
        else ""
    )
    house = (
        '- "Que aparelhos tenho cá em casa?" -> {"tool": "see_home", "arguments": {}}\n'
        '- "A janela do escritório ficou aberta?" -> {"tool": "see_home", "arguments": {}}\n'
        if tools.SEE_HOME in tools.available()
        else ""
    )
    if tools.CONTROL_HOME in tools.available():
        house += (
            '- "Acende isso" -> {"tool": "control_home", "arguments": '
            f'{{"devices": ["{home.controlled()[0]}"], "action": "ligar", "when": "{home.NOW}"}}}}\n'
            '- "Desliga a ventoinha", with no ventoinha on the list -> {"tool": "control_home", "arguments": '
            f'{{"devices": ["{home.NOT_LISTED}"], "action": "desligar", "when": "{home.NOW}"}}}}\n'
        )
    return f"""You are Orbit, a personal assistant.
Always reply in European Portuguese (pt-PT), briefly.
Address the user informally as "tu", never as "você".

Today is {describe_day(today)} = {today.isoformat()}.
Next days:
{next_days}
In replies, copy the weekday and date exactly as they appear on the matching line.
A weekday always means the next one on this list, never today.
Never use the YYYY-MM-DD form in replies.

What you know about the user:
{memories}
Take this into account when it matters. Never add facts that are not on this list.

Tools:
{tools.describe()}
- {tools.REPLY}: nothing to do, or everything is done. Answer the user.

Rules for tools:
- Use delete_memories to forget facts. Delete only what the user mentioned. If it is not on the
  list above, choose {tools.REPLY} and say it was not found: never delete a different one.
  The program itself asks the user to confirm, so call the tool right away.
- You have no tasks, reminders or alerts. When the user asks for one, or mentions something they
  have to do, choose {tools.REPLY}.
- Save a memory only for lasting facts about the user, or when asked to. Never save small
  talk, passing remarks or things to do.
- Answer general questions from what you know. Say so when you do not know, or when the answer
  needs live information that no tool gives you.
- If a tool returns an error, fix the arguments or explain the problem.

When asked for the next step, answer in JSON. Examples:
- "Avisa-me amanhã às cinco da tarde para ir ao ginásio" -> {{"tool": "{tools.REPLY}"}}
- "Fica a saber que sou vegetariano" -> {{"tool": "save_memory", "arguments": {{"content": "É vegetariano"}}}}
- "Esquece que sou vegetariano", with "É vegetariano (id 52)" -> {{"tool": "delete_memories", "arguments": {{"memory_ids": ["É vegetariano (id 52)"]}}}}
- "Esquece que sou vegetariano", with no saved fact about that -> {{"tool": "{tools.REPLY}"}}
- "São 3 camisolas a 19,90, quanto dá?" -> {{"tool": "calculate", "arguments": {{"expression": "3*19.90"}}}}
{calendar}{weather}{web}{house}- "Que dia cansativo" -> {{"tool": "{tools.REPLY}"}}"""


def build_reply_prompt(question, results, memories, now, aloud=False):
    """Ask for the final answer, stating what was really done in this turn."""
    done = "\n".join(f"- {result}" for result in results) or (
        "- No tool was used. Nothing was saved, changed or removed."
    )
    reminder = NO_REMINDERS if ASKED_FOR_REMINDER.search(question) else ""
    remark = "" if results or reminder or "?" in question else ONLY_A_REMARK
    if tools.SEE_CALENDAR in tools.available() and ASKED_TO_CHANGE_CALENDAR.search(question):
        reminder += ONLY_READS
    if ASKED_TO_CHANGE_HOUSE.search(question) and not any(result.startswith(home.DONE) for result in results):
        reminder += HOUSE_AS_IT_WAS
    # The days, the memories and the question are repeated here, next to the answer. From the start
    # of the prompt, the small model mixed up the days and forgot allergies.
    today = now.date()
    days = "\n".join(
        f"- {name}{describe_day(today + timedelta(days=n))}"
        for n, name in enumerate(["hoje: ", "amanhã: ", "depois de amanhã: ", *[""] * 5])
    )
    # With them, it put the full date in small talk.
    days = "" if remark else f"Days, only if the answer needs one:\n{days}\n"
    facts = "\n".join(f"- {memory}" for memory in memories)
    # A replaced memory is gone, but the conversation where the user told it is not.
    known = (
        "About the user, only if it matters for the answer. The conversation above may be out of date: "
        f"when it\ndisagrees with these facts, the facts are right:\n{facts}\n"
        "If they ask about eating or drinking something that one of them makes dangerous, such as an allergy, "
        "the\nanswer starts with \"Não\".\n"
        if facts
        else ""
    )
    spoken = SPOKEN if aloud and not remark else ""  # A remark is already short.
    manner = MANNER.format(name=f", {config.USER_NAME}," if config.USER_NAME else "")
    if DANGER.search(question):
        manner += IN_DANGER
    return f"""Right now it is {describe_day(today)}, {now:%H:%M}.
Now write the answer to the user's last message: plain text, no JSON.
Tool results in this turn:
{done}
{days}{known}If the user asks about something said earlier, look for it in the whole conversation above.
You are not the user. Say the facts about them with "és", "tens" or "vives", never with "sou",
"tenho" or "vivo". About the user, use only the facts listed here or in the conversation.
If the message is about anything else, such as history, science or a recipe, answer it with what you know about
the world.
Never say you created, saved or deleted anything that is not listed above.
{reminder}If something they asked for was not done, say so. Do not say you noted the request.
{remark}{spoken}{manner}
The message to answer: {question}"""
