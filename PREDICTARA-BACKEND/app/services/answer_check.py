"""
Catches multiple-choice questions where two options are the same answer written differently, such as
1/2 and 3/6, 0.5 and 1/2, or 7,03,05,042 and 7030542. A student who picks the "other" one would be marked
wrong for a right answer.

Questions that are about the *form* of a number ("simplest form", "lowest terms", "standard form", "as an
improper fraction"...) are allowed equal values on purpose; only options written identically are refused there.
"""

import re
from fractions import Fraction
from typing import List, Optional, Tuple

# Indian (7,03,05,042) and international (7,030,542) digit grouping, or plain digits.
_INT = r"\d{1,3}(?:,\d{2,3})+|\d+"
_NUMBER = re.compile(
    rf"^(?P<sign>[-+]?)\s*(?:"
    rf"(?P<whole>{_INT})\s+(?P<mn>\d+)\s*/\s*(?P<md>\d+)"  # mixed number: 3 1/2
    rf"|(?P<fn>{_INT})\s*/\s*(?P<fd>{_INT})"  # fraction: 3/6
    rf"|(?P<int>{_INT})(?:\.(?P<dec>\d+))?"  # integer or decimal: 0.50
    rf"|\.(?P<bare>\d+)"  # .5
    rf")\s*(?P<unit>.*)$"
)
_FORM_WORDS = re.compile(
    r"simplest|lowest terms?|standard form|simplif|reduc|improper fraction|mixed (?:number|fraction)|"
    r"\bin (?:its |the )?\w+ form|expanded form|decimal form|written as",
    re.IGNORECASE,
)


def _digits(text: str) -> int:
    return int(text.replace(",", ""))


def numeric_value(text: str) -> Optional[Tuple[Fraction, str]]:
    """(value, unit) for an option that is a number with an optional unit, else None. '50%' keeps '%' as its unit."""
    t = re.sub(r"[\u2212\u2013\u2014]", "-", str(text or "")).strip().lower()
    m = _NUMBER.match(t)
    if not m:
        return None
    try:
        if m["whole"] is not None:
            value = _digits(m["whole"]) + Fraction(int(m["mn"]), int(m["md"]))
        elif m["fn"] is not None:
            value = Fraction(_digits(m["fn"]), _digits(m["fd"]))
        elif m["int"] is not None:
            value = Fraction(f"{_digits(m['int'])}.{m['dec'] or '0'}")
        else:
            value = Fraction(f"0.{m['bare']}")
    except ZeroDivisionError:
        return None
    unit = re.sub(r"\s+", " ", m["unit"]).strip().rstrip(".")
    # Only a plain unit may follow ("cm", "square cm", "%", "rupees"); "2 + 3" or "3 and 4" are not one number.
    if re.search(r"[0-9+*=<>()]|\band\b|\bor\b", unit):
        return None
    return (-value if m["sign"] == "-" else value), unit


def _written_same(a: str, b: str) -> bool:
    return re.sub(r"\s+", "", a.lower()) == re.sub(r"\s+", "", b.lower())


def equivalent_options_problem(prompt: str, options: List[str]) -> Optional[str]:
    """A reason the options are unfair (two of them are the same answer), or None if they are fine."""
    about_form = bool(_FORM_WORDS.search(prompt or ""))
    seen: List[Tuple[int, Tuple[Fraction, str]]] = []
    for i, text in enumerate(options):
        parsed = numeric_value(text)
        if parsed is None:
            continue
        for j, other in seen:
            if parsed == other and not (about_form and not _written_same(text, options[j])):
                return (f"Options {'ABCDEF'[j]} ({options[j]}) and {'ABCDEF'[i]} ({text}) are the same answer, "
                        "so a student could be marked wrong for a right answer. Change one of them.")
        seen.append((i, parsed))
    return None
