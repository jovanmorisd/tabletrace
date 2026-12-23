"""Plant realistic mistakes in tables that are known to be right.

- typo: one digit changed, or two neighbouring digits swapped
- neighbour: the number of the row above or below, a common copy-and-paste slip
- swap: two numbers in a row exchanged
- drift: the result changed by a few percent since the table was written, so the number is out of date
"""

from __future__ import annotations

import copy
import random
from dataclasses import replace

from researchos.extract.numbers import PrintedNumber, read_number
from researchos.link.align import Part, numbers_in
from researchos.model import Table

KINDS = ("typo", "neighbour", "swap", "drift")
Spot = tuple[int, Part]


def plant(
    table: Table, known: list[Spot], rng: random.Random, share: float = 0.08
) -> tuple[Table, dict[Spot, str]]:
    """A copy of the table with mistakes in about `share` of its known numbers, at least one."""
    numbers = numbers_in(table)
    changed: dict[Spot, PrintedNumber] = {}
    kinds: dict[Spot, str] = {}
    wanted = max(1, round(share * len(known)))
    for spot in rng.sample(known, len(known)):
        if len(kinds) >= wanted:
            break
        kind = rng.choice(KINDS)
        if spot in changed or not (made := _mistake(kind, spot, numbers, known, rng)):
            continue
        if any(place in changed for place in made):
            continue
        changed |= made
        kinds |= dict.fromkeys(made, kind)
    return _with(table, changed), kinds


def _mistake(
    kind: str, spot: Spot, numbers: dict[Spot, PrintedNumber], known: list[Spot], rng: random.Random
) -> dict[Spot, PrintedNumber] | None:
    old = numbers[spot]
    row, part = spot
    if kind == "typo":
        return _written(spot, old, _mistyped(old.text, rng))
    if kind == "drift":
        value = old.value * (1 + rng.choice((-1, 1)) * rng.uniform(0.01, 0.06))
        return _written(spot, old, f"{value:.{max(old.decimals, 0)}f}")
    if kind == "neighbour":
        others = [s for s in known if s[1] == part and abs(s[0] - row) == 1]
    else:
        others = [s for s in known if s[0] == row and s[1] != part]
    others = [s for s in others if abs(numbers[s].value - old.value) > 2.1 * old.half_unit]
    if not others:
        return None
    other = rng.choice(others)
    if kind == "neighbour":
        return {spot: _moved(numbers[other], old)}
    return {spot: _moved(numbers[other], old), other: _moved(old, numbers[other])}


def _mistyped(text: str, rng: random.Random) -> str:
    digits = [i for i, ch in enumerate(text) if ch.isdigit()]
    i = rng.choice(digits)
    if rng.random() < 0.3 and i + 1 in digits and text[i] != text[i + 1]:
        return text[:i] + text[i + 1] + text[i] + text[i + 2 :]
    return text[:i] + rng.choice([d for d in "0123456789" if d != text[i]]) + text[i + 1 :]


def _written(spot: Spot, old: PrintedNumber, text: str) -> dict[Spot, PrintedNumber] | None:
    new = read_number(text)
    if not new or abs(new.value - old.value) <= 2.1 * old.half_unit:
        return None  # not a visible mistake
    return {spot: _moved(new, old)}


def _moved(new: PrintedNumber, old: PrintedNumber) -> PrintedNumber:
    return replace(new, start=old.start, end=old.end, spread=old.spread, interval=old.interval)


def _with(table: Table, changed: dict[Spot, PrintedNumber]) -> Table:
    result = copy.copy(table)
    result.grid = [list(row) for row in table.grid]
    for (row, (col, part)), number in changed.items():
        cell = result.grid[row][col]
        assert cell
        i = int(part.rstrip("±") or 0)
        numbers = list(cell.numbers)
        numbers[i] = (
            replace(numbers[i], spread=number)
            if part.endswith("±")
            else replace(number, spread=numbers[i].spread)
        )
        result.grid[row][col] = replace(cell, numbers=tuple(numbers))
    return result
