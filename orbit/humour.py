"""The dry remarks of Orbit, written by hand. The small model tells the facts, but its own jokes made no sense."""

import random
import re

MAX_LENGTH = 80  # Of a message that only tells something. A longer one may hold something serious.

SERIOUS = re.compile(
    r"\b(dor(es)?|d[oó][ei]|doen(te|ça)s?|morr\w+|morte|falec\w+|funeral|hospital|médic\w+|urgências?|ambulância|cancro"
    r"|acidente|alergi\w+|alérgic\w+|medo|trist\w+|chor\w+|ansios\w+|ansiedade|deprimid\w+|depressão|sozinh[oa]"
    r"|despedid\w+|divórcio|suic\w+|incêndios?|inundaç\w+|perd\w+|caí|partiu)\b",
    re.IGNORECASE,
)

RAIN = (
    "Como seria de esperar.",
    "O guarda-chuva agradece a atenção.",
    "Os patos, pelo menos, ficam satisfeitos.",
    "O estendal fica para outro dia.",
)
COLD = (
    "O casaco deixou de ser uma sugestão.",
    "As mantas estão a postos.",
    "Os pinguins não se queixariam.",
)
HOT = (
    "O alcatrão já pondera mudar de estado.",
    "A sombra vai estar muito concorrida.",
    "Recomendo água e poucas ambições.",
)
CLEAR = (
    "Convém aproveitar, antes que alguém repare.",
    "O guarda-chuva tem o dia de folga.",
    "Quase custa ficar a trabalhar.",
    "Acabaram-se as desculpas para ficar em casa.",
)
CLOUDY = (
    "O céu ainda não tomou uma decisão.",
    "Nem bom nem mau. Muito diplomático.",
    "O sol existe, segundo consta.",
)
FOG = (
    "A vista fica para outra altura.",
    "Dom Sebastião não teria escolhido melhor.",
)
SNOW = (
    "Convém procurar as luvas que desapareceram no inverno passado.",
    "Um boneco de neve deixa de ser impossível.",
)
SUMS = (
    "A matemática continua a não aceitar reclamações.",
    "Sem surpresas, felizmente.",
    "Os números não pediram desculpa.",
    "A tabuada mantém-se firme.",
)
# What the user may only be telling, and the remarks about it. The first one found counts.
TOLD = [
    (r"obrigad[oa]", ("É para isso que me mantêm ligado.", "Faz parte do ofício.")),
    (r"trânsito|engarrafamento", (
        "Toda a gente teve a mesma ideia, à mesma hora.",
        "A pé, dizem, não há filas.",
    )),
    (r"reuni(ão|ões)", ("Quase sempre podia ter sido um email.",)),
    (r"segunda-feira", ("Acontece todas as semanas.", "Insiste em aparecer.")),
    (r"dormi (muito |tão )?mal", ("O café terá um dia exigente.",)),
    (r"dormi (muito |tão )?bem", ("A almofada cumpriu o seu dever.",)),
    (r"(acabei|terminei)(?! com| de)", ("Proponho cinco minutos de descanso. Talvez seis.", "Fica para a história.")),
    (r"chuva|chove|chover", ("As nuvens não aceitam reclamações.", "Os patos têm outra opinião.")),
    (r"frio", COLD),
    (r"calor", HOT[1:]),
    (r"bom dia", ("Resta saber se o dia concorda.",)),
]
FORECAST = re.compile(r": ([^:]+), mínima -?\d+ °C, máxima (-?\d+) °C")


def about_weather(results):
    """Return the remarks that fit one forecast. None fits a storm, or several days or places."""
    found = FORECAST.search(results[0]) if len(results) == 1 else None
    if not found:
        return ()
    condition, highest = found[1], int(found[2])
    if re.search(r"fort|trovoada|gelad|geada", condition):
        return ()  # It may be dangerous.
    for words, remarks in (("neve", SNOW), ("nevoeiro", FOG), ("chuv|aguaceiros", RAIN)):
        if re.search(words, condition):
            return remarks
    if highest >= 33:
        return HOT
    if highest <= 10:
        return COLD
    return CLEAR if condition in ("céu limpo", "céu pouco nublado") else CLOUDY if "nublado" in condition else ()


def remark(question, used, results, recent):
    """Return a dry remark to end the answer with, or an empty text.

    `used` has the capabilities of the tools that ran, and `recent` the text of the conversation, so that
    the same remark does not come twice in a row.
    """
    if SERIOUS.search(question):
        return ""
    if used == {"weather"}:
        options = about_weather(results)
    elif used == {"sums"} and len(results) == 1:
        options = _sometimes(SUMS)
    elif not used and "?" not in question and len(question) <= MAX_LENGTH:
        told = (remarks for words, remarks in TOLD if re.search(rf"\b({words})\b", question, re.IGNORECASE))
        options = _sometimes(next(told, ()))
    else:
        options = ()
    options = [option for option in options if option not in recent]
    return random.choice(options) if options else ""


def _sometimes(options):
    """A joke every time stops being one."""
    return options if random.random() < 0.6 else ()
