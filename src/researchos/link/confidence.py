"""Decide what to say about a linked number, and when to stay silent and ask the author.

A wrong accusation costs more trust than a missed error, so a number is only called contradicted when
its row and its column are both established by other numbers.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from researchos.link.align import Link

Verdict = Literal["supported", "contradicted", "rounding", "unsure"]

ENOUGH_TO_SUPPORT = 4.0  # bits; at 4 bits the best address is 16 times likelier than the next best
ENOUGH_TO_ACCUSE = 6.0


def verdict(link: Link) -> Verdict:
    if link.agrees:
        return "supported" if link.support >= ENOUGH_TO_SUPPORT else "unsure"
    off_by = abs(link.leaf.value * link.scale - link.printed.value) / (2 * link.printed.half_unit)
    if off_by <= 1.01:  # cut off instead of rounded, or rounded twice
        return "rounding"
    return "contradicted" if link.others >= ENOUGH_TO_ACCUSE else "unsure"


def verdicts(links: Iterable[Link]) -> dict[Verdict, list[Link]]:
    found: dict[Verdict, list[Link]] = {"supported": [], "contradicted": [], "rounding": [], "unsure": []}
    for link in links:
        found[verdict(link)].append(link)
    return found
