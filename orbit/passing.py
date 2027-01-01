"""Tell which exchanges are of no use later, such as "Olá" or "desliga a luz".

They still count in the current conversation, and nothing is deleted. They are only left out of the
search of old conversations and of the page. When in doubt, an exchange is kept.
"""

import re
import unicodedata

from orbit import config, db

# What these tools give is only true at that moment, and can be asked again.
LIVE_TOOLS = {"get_weather", "see_home", "control_home", "see_calendar", "calculate"}
SMALL_TALK = set(
    "ola oi viva hey orbit bom boa dia tarde noite tudo bem como estas esta obrigado obrigada muito ok certo adeus ate amanha "
    "ja logo".split()
)
QUESTION = re.compile(r"\?|^(e )?(a |o |de |em |por |para |com )?(que|quem|qual|quais|quando|quant[oa]s?|onde|como|porque)\b")
# "Sou", "tenho" or any verb such as "fiquei", "comprei" and "corri", because the user tells something about them.
TELLS = re.compile(
    r"\b(sou|estou|tenho|tinha|vivo|moro|trabalho|ando|gosto|adoro|detesto|odeio|prefiro|uso|faco|quero|vou|fiz|tive|estive|somos"
    r"|temos|chamo-me|(?!(foi|vai|sai|cai|aqui|ali|daqui|dali|hoi|oi)\b)\w+i)\b"
)
ASKED_TIME = re.compile(r"^(e )?(que (dia|horas?|data)|a quantos)( (da|semana|mes|e|sao|estamos|temos|que|hoje|agora))*$")
# "O que podes fazer?" has another answer whenever Orbit changes. "Fa" and "fae" are for typing mistakes.
ABOUT_ORBIT = re.compile(
    r"^(e )?o que (podes|consegues|sabes) (fa\w*z\w*|(sobre|de) (mim+|ti))\b|^(a )?que \w+ tens\b|\btens acesso\b|^quem es\b"
)
# "O que sabes sobre mim?", "que memórias tens?", but not "o que sabes sobre o meu carro?" or "o que tens hoje para mim?".
ABOUT_USER = re.compile(
    r"^(ola,? |orbit,? |e |entao,? |(diz|conta|mostra)-me )*("
    r"(o que|que \w+) (\w+ )?(sabes|lembras|recordas|conheces|tens|guardaste) (\w+ )?(de|sobre) m+im+"
    r"|(que|tens( algumas?)?) (informac\w+|memorias?)( tens| guardaste)?( minhas| (de|sobre) m+im+)?"
    r"|(sabes|lembras-te|conheces) (\w+ )?(de|sobre) m+im+"
    r"|quem sou eu"
    r")( entao)?$"
)
# "Sou de que clube?" and "onde moro?" only ask for what was told before.
OWN_FACT = re.compile(
    r"^(e )?(eu )?(sou|moro|vivo|trabalho|chamo-me) (de |em |com |para )?(que|quem|qual|onde|como)( \w+)?$"
    r"|^(e )?(onde|como|(de|em|com|para) (que \w+|quem)) (e que )?(eu )?(sou|moro|vivo|trabalho|me chamo)$"
)
FAILED = re.compile(
    r"^(infelizmente, )?nao (te )?(consig|consegu|pude|posso|sei\b|encontrei|tenho (qualquer |nenhuma )?(informac|acesso|dados|memorias))|^parei\b"
)
# "Em que cidade?" or "podes indicar-me a cidade", but not "em que posso ajudar?".
ASKS = re.compile(r"\?|\b(indica|diz|confirma)-me\b|\bpodes (indicar|dizer|confirmar|especificar)\b|\bpreciso d[eo] (saber|nome)\b")
OFFERS = re.compile(r"\b(ajudar|ajude|util|mais algum\w*|servir|precisas)\b")


def plain(text):
    """Return the text in lower case and without accents."""
    letters = unicodedata.normalize("NFD", text.lower())
    return " ".join("".join(letter for letter in letters if not unicodedata.combining(letter)).split())


def is_passing(question, answer, used, before=""):
    """Tell whether an exchange is of no use later.

    `used` are the names of the tools that ran, and `before` is what Orbit had said just before.
    """
    said = plain(question)
    words = set(re.findall(r"\w+", said))
    asked = said.rstrip("?!. ")
    if words <= SMALL_TALK or asks_about_user(question) or OWN_FACT.match(asked):
        return True
    if tells(question):
        return False
    if asks(before) and not is_question(question) and "control_home" not in used:
        return False  # "Braga", after "em que cidade vives?".
    if used:
        return set(used) <= LIVE_TOOLS or bool(FAILED.match(plain(answer)))
    return bool(ASKED_TIME.match(asked) or ABOUT_ORBIT.search(asked) or FAILED.match(plain(answer)))


def asks_about_user(text):
    """Tell whether the user wants to know what Orbit knows about them."""
    return bool(ABOUT_USER.search(plain(text).rstrip("?!. ")))


def tells(text):
    """Tell whether some part of the message says something about the user, instead of asking."""
    parts = re.split(r"(?<=[,;.!?])\s|\be\b", plain(text))
    return any(TELLS.search(part) and not is_question(part) for part in parts)


def is_question(text):
    return bool(QUESTION.search(plain(text)))


def asks(answer):
    """Tell whether Orbit asked the user for something, which the next message may answer."""
    return any(ASKS.search(part) and not OFFERS.search(part) for part in re.split(r"(?<=[.!?])\s", plain(answer)))


def sort_old(conn):
    """Once, sort the conversations saved before Orbit did it. The log knows which tools ran.

    Those worth keeping are then read, one at a time, to offer what they tell about the user.
    """
    if not db.is_unsorted(conn):
        return
    found = [
        exchange
        for exchange, question, answer, before, used in db.exchanges_with_tools(conn, config.CONVERSATION_PAUSE)
        if is_passing(question, answer, used, before)
    ]
    db.finish_sorting(conn, found)
