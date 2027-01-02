"""Hide passwords, codes, cards and keys before anything is kept.

The model still reads them in the message where they are said. The history, the log of actions and the
wrong answers keep HIDDEN in their place, and they are never saved as a memory.
"""

import re

HIDDEN = "[oculto]"

# "a palavra-passe do wifi é X": the name, what it belongs to, a word or sign that gives it, and the value.
_OF = r"(?:\s+(?:do|da|de|dos|das|no|na|para|o|a|meu|minha)\s+[\w-]+){0,3}"
# "é o 4821" and "portal: é X" have more than one of these before the value.
_GIVES = r"(?:(?:é|são|is|was|passou a ser|agora é|fica)(?!\w)(?:\s+(?:o|a)(?!\w))?|:|=)"
_IS = rf"\s*(?:{_GIVES}\s*)+"
_WORD = r"[^\s,;]*[^\s.,;!?]"
# All of it between quotes, or a word and the groups with numbers that follow it: "Sol 2024".
_VALUE = rf"\"[^\"\n]+\"|{_WORD}(?:\s+(?=[^\s,;]*\d){_WORD})*"
# Words that describe a password instead of being it.
_ABOUT = r"(?!(?:muito|pouco|a|o|é|são|is|um|uma|mesma|diferente|fácil|difícil|segura|fraca|forte|qual)(?!\w))"
_SECRET = r"(?:palavra[- ]?passe|password|passwd|senha|chave (?:de acesso|secreta)|token|api[ _-]?key)"
_PASSWORD = re.compile(rf"(\b{_SECRET}{_OF}{_IS}){_ABOUT}({_VALUE})", re.IGNORECASE)
# Without "é", only a word that mixes letters and numbers: "o wifi tem a password Sol2024".
_BARE = re.compile(
    rf"(\b{_SECRET}{_OF}\s+)((?=[^\s,;]*\d)(?=[^\s,;]*[^\W\d_])(?=[^\s,;]{{4}}){_WORD})", re.IGNORECASE
)
# A PIN or a code is only hidden when it has a number: "o código da estrada é importante".
_CODE = re.compile(
    rf"(\b(?:pin|puk|código){_OF}(?:{_IS}|\s+))((?:\d ){{3,}}\d|(?=[\w-]*\d)[\w-]{{3,}}\#?)", re.IGNORECASE
)
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?\d){11,27}\b", re.IGNORECASE)
# An address that works as a password, such as the private link of a calendar.
_LINK = re.compile(
    r"\b(?:https?|webcal)://\S*?(?:private-[\w-]{6,}|[?&#](?:key|token|api_?key|access_token|password|secret)=)\S*",
    re.IGNORECASE,
)
_KEY = re.compile(
    r"\b(?:(?:sk|pk|ghp|gho|github_pat|xox[abp])[-_][\w-]{12,}|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)"
)


def _is_card(digits):
    """The check that card numbers pass (Luhn), so that other long numbers stay."""
    total = 0
    for place, digit in enumerate(map(int, reversed(digits))):
        total += digit if place % 2 == 0 else sum(divmod(digit * 2, 10))
    return total % 10 == 0


def hide(text):
    if not isinstance(text, str):
        return text  # The database refuses it.
    text = _LINK.sub(HIDDEN, text)
    text = _PASSWORD.sub(rf"\1{HIDDEN}", text)
    text = _BARE.sub(rf"\1{HIDDEN}", text)
    text = _CODE.sub(rf"\1{HIDDEN}", text)
    text = _IBAN.sub(HIDDEN, text)
    text = _CARD.sub(lambda m: HIDDEN if _is_card(re.sub(r"\D", "", m[0])) else m[0], text)
    return _KEY.sub(HIDDEN, text)
