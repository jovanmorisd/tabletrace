"""Read printed numbers, and the range of true values each one stands for.

A paper that prints 84.3 says the true value was between 84.25 and 84.35. Every check in this
project rests on that range, so it is worked out here and nowhere else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

_POWER_OF_SUFFIX = {"k": 3, "K": 3, "M": 6, "B": 9, "G": 9, "T": 12, "million": 6, "billion": 9}
_FOOTNOTE_MARKS = " \t\n*†‡§¶∗⋆★^_"

_NUMBER = re.compile(
    r"""
    (?<![\w./^])(?<!\d,)(?<!\w[-−])(?<![^\W\d]–)   # not the tail of a word, version, fraction or 1,234
    (?P<sign>[-+−–])?
    (?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)
    (?:\s?(?:[eE]|[×x]\s?10\^?)\{?(?P<power>[-+−–]?\d+)\}?)?
    (?P<suffix>\s?%|\s(?:million|billion)\b|[kKMBGT]\b|[x×](?!\s?\d))?
    (?!\w|\.\d|/\d)
    """,
    re.VERBOSE,
)


@dataclass(frozen=True, slots=True)
class PrintedNumber:
    """A number as printed, with its precision and any spread or interval printed beside it."""

    value: float
    decimals: int  # digits after the point; negative for rounded large numbers, so 1.5M has -5
    text: str
    start: int = 0  # where the number sits in the text it was read from
    end: int = 0
    signed: bool = False
    spread: PrintedNumber | None = None  # the 0.2 in "84.3 ± 0.2"
    interval: tuple[PrintedNumber, PrintedNumber] | None = None  # "[0.58, 0.66]"

    @property
    def half_unit(self) -> float:
        """Half a unit in the last printed place, the largest error that rounding can cause."""
        return 0.5 * 10.0**-self.decimals

    def accepts(self, true_value: float, scale: float = 1.0) -> bool:
        """Could this number be `true_value * scale` after rounding? Ties are accepted both ways."""
        slack = 1e-6 * self.half_unit + 1e-15 * abs(self.value)
        return abs(true_value * scale - self.value) <= self.half_unit + slack


def read_number(text: str) -> PrintedNumber | None:
    """The number in `text` if the text is one plain number and nothing else."""
    core = text.strip(_FOOTNOTE_MARKS)
    numbers = read_numbers(core)
    if len(numbers) != 1:
        return None
    number = numbers[0]
    if number.spread or number.interval or (number.start, number.end) != (0, len(core)):
        return None
    return number


def read_numbers(text: str) -> list[PrintedNumber]:
    """Every number in `text`, with spreads and intervals attached to the number they describe."""
    text = re.sub(r"\+\s?/\s?[-−–]", "±", text)
    found = [_build(match) for match in _NUMBER.finditer(text)]
    result: list[PrintedNumber] = []
    i = 0
    while i < len(found):
        number = found[i]
        second = found[i + 1] if i + 1 < len(found) else None
        third = found[i + 2] if i + 2 < len(found) else None
        if second and _is_spread(text, number, second):
            number, i = replace(number, spread=second), i + 1
        elif second and third and _is_interval(text, number, second, third):
            number, i = replace(number, interval=(second, third)), i + 2
        result.append(number)
        i += 1
    return result


def _build(match: re.Match[str]) -> PrintedNumber:
    digits = match["digits"].replace(",", "")
    decimals = len(digits.partition(".")[2])
    power = int(_plain_minus(match["power"])) if match["power"] else 0
    power += _POWER_OF_SUFFIX.get((match["suffix"] or "").strip(), 0)
    negative = _plain_minus(match["sign"] or "") == "-"
    return PrintedNumber(
        value=float(f"{'-' if negative else ''}{digits}e{power}"),
        decimals=decimals - power,
        text=match[0],
        start=match.start(),
        end=match.end(),
        signed=bool(match["sign"]),
    )


def _plain_minus(text: str) -> str:
    return text.replace("−", "-").replace("–", "-")


def _is_spread(text: str, number: PrintedNumber, second: PrintedNumber) -> bool:
    gap = text[number.end : second.start].replace(" ", "")
    if gap in ("±", "(±"):
        return True
    # "84.3 (0.2)" is a spread. "84.3 (+1.2)" is a change and "84.3 (91.0)" is a second result.
    closes = text[second.end :].lstrip().startswith(")")
    return gap == "(" and closes and not second.signed and second.value <= 0.35 * abs(number.value)


def _is_interval(text: str, number: PrintedNumber, low: PrintedNumber, high: PrintedNumber) -> bool:
    opens = text[number.end : low.start].replace(" ", "")
    middle = text[low.end : high.start].strip()
    closes = text[high.end :].lstrip()[:1]
    return opens in ("[", "(") and middle in (",", ";", "–", "-") and closes in ("]", ")")
