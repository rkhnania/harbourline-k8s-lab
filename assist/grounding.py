"""Is every figure and code in the answer one that was really looked up?

The AI is told to use only looked-up facts. This checks that it did, in code,
before a person sees the answer. Every number and every code (item, location,
order, load) in the text must appear in the facts of this question, in the
earlier answers it was shown, or in the question itself. A sum the AI did in its
head, a location that does not exist, a rounded figure: all fail.

It cannot tell that a TRUE figure was put in a WRONG sentence. The table drawn
from the facts beside the answer, and the question test, are for that.
"""
import json
import re

CODE = re.compile(r"\b[A-Z]{1,6}[0-9]*(?:-[A-Z0-9]+)+\b")
NUMBER = re.compile(r"(?<![\w.,-])\d[\d,]*(?:\.\d+)?(?![\w-])")


def _number(text):
    return f"{float(text.replace(',', '')):g}"


def _read(text):
    codes = set(CODE.findall(text))
    rest = CODE.sub(" ", text)
    return codes, {_number(n) for n in NUMBER.findall(rest) if n.strip(",")}


def _facts(value):
    """Codes and numbers in looked-up facts, wherever they are nested."""
    if isinstance(value, bool) or value is None:
        return set(), set()
    if isinstance(value, (int, float)):
        return set(), {f"{abs(float(value)):g}"}  # "7 short" for -7
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        codes, numbers = set(), set()
        for v in value:
            c, n = _facts(v)
            codes |= c
            numbers |= n
        return codes, numbers
    return _read(str(value))


def unsupported(answer, facts, *texts):
    """What the answer states that nothing supports, as a sorted list."""
    codes, numbers = _facts(facts)
    for t in texts:
        c, n = _read(t)
        codes |= c
        numbers |= n
    said_codes, said_numbers = _read(answer)
    return sorted(said_codes - codes) + sorted(said_numbers - numbers, key=float)


def compact(facts, limit=1500):
    """Facts as short text, to remember with the answer for follow-ups."""
    text = json.dumps(facts, separators=(",", ":"), default=str)
    return text if len(text) <= limit else text[:limit] + "..."
