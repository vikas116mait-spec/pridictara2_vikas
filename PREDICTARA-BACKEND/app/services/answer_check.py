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


# Only solve complete, unambiguous prompts. Unsupported word problems still require teacher review.
_NUM = r"\d{1,10}(?:\.\d{1,6})?"
_LENGTH = rf"({_NUM})\s*(km|cm|mm|m)\b"
_ARITH = re.compile(rf"(?:what is |calculate |evaluate |find (?:the value of )?)?({_NUM})\s*([+×*÷/−-])\s*({_NUM})\s*(?:=\s*)?[?.]?")
_SHAPE = re.compile(r"(?:a |the )?(triangle|rectangle|square) (?:has |with |is )(.+?)[.?]\s*(?:what is|find|calculate) (?:its |the )?(area|perimeter)(?: of (?:the|this) \1)?[?.]?")


def _unit(text: str) -> str:
    return re.sub(r"\b(?:sq\.?|square)\s*(km|cm|mm|m)\b", r"\1²",
                  re.sub(r"\b(km|cm|mm|m)\s*\^?2\b", r"\1²", text.lower()))


def _math_problem(prompt: str, key: str) -> Optional[str]:
    text = " ".join(prompt.lower().split())
    expr = _ARITH.fullmatch(text)
    shape = _SHAPE.fullmatch(text)
    unit = ""
    if expr:
        a, op, b = expr.groups()
        x, y = Fraction(a), Fraction(b)
        if op in "/÷" and not y:
            return "Division by zero has no numeric result. Review the question."
        result = x + y if op == "+" else x - y if op in "-−" else x * y if op in "*×" else x / y
    elif shape:
        name, data, task = shape.groups()
        pairs = re.findall(_LENGTH, data)
        if not pairs or len({u for _, u in pairs}) != 1:
            return None
        # Skip composite figures, changes to a dimension, and questions about mistakes.
        rest = re.sub(_LENGTH, "", data)
        allowed = set("a an the of and length lengths width breadth base perpendicular height two slanted other sides side long wide high measuring".split())
        if set(re.findall(r"\w+", rest)) - allowed or re.search(r"[^a-z\s,]", rest):
            return None
        dims = [Fraction(n) for n, _ in pairs]
        unit = pairs[0][1] + ("²" if task == "area" else "")
        if name == "triangle" and len(dims) in (2, 4) and "base" in data and "height" in data:
            if not data.index("base") < data.index("height") or task != "area":
                return None
            base, height = dims[:2]
            result = base * height / 2
            if len(dims) == 4:
                if not re.search(r"(?:slanted|other) side", data):
                    return None
                a, b = dims[2:]
                s = (base + a + b) / 2
                if max(base, a, b) >= s or s * (s - base) * (s - a) * (s - b) != result**2:
                    return "The side lengths and perpendicular height cannot describe the same triangle. Correct the dimensions."
        elif name == "rectangle" and len(dims) == 2 and "height" not in data:
            result = dims[0] * dims[1] if task == "area" else 2 * sum(dims)
        elif name == "square" and len(dims) == 1 and "side" in data:
            result = dims[0]**2 if task == "area" else 4 * dims[0]
        else:
            return None
        if min(dims) <= 0:
            return "Lengths must be positive."
    else:
        return None
    parsed = numeric_value(_unit(key))
    if parsed:
        value, given = parsed
        if given and given != unit:
            if unit and given.rstrip("²") == unit.rstrip("²"):
                return f"Check the answer unit. Expected {unit}."
            return None
        if value != result:
            return f"Check the answer key. The exact result is {result} {unit}.".replace(" .", ".")
    return None


def question_problem(prompt: str, options: List[str], correct: List[int]) -> Optional[str]:
    """Return a blocking, explainable issue. Absence of an issue is not proof of correctness."""
    if len(correct) != 1 or not 0 <= correct[0] < len(options):
        return "Choose exactly one correct answer."
    if any(not o.strip() for o in options) or len({" ".join(o.lower().split()) for o in options}) != len(options):
        return "Give every option a distinct, non-empty answer."
    return (equivalent_options_problem(prompt, [_unit(o) for o in options])
            or _math_problem(prompt, options[correct[0]]))


def validation_issue(question) -> Optional[str]:
    return question_problem(question.prompt, [o.text for o in question.options],
                            [i for i, o in enumerate(question.options) if o.is_correct])
