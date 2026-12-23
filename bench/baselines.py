"""Two simple ways to check a table, which the linker has to beat.

- alone: a number is fine if it can be found anywhere in the results, and an error if it cannot
- labelled: take the stored number whose name fits the row and column labels best, and compare
"""

from __future__ import annotations

from collections.abc import Collection

import numpy as np

from researchos.link.addresses import SCALES, Index
from researchos.link.align import Part, numbers_in
from researchos.link.words import similarity
from researchos.model import Table

Spot = tuple[int, Part]
Answer = tuple[int | None, bool]  # the entry it points to, and whether it calls the number an error


def alone(table: Table, index: Index, only: Collection[Spot] | None = None) -> dict[Spot, Answer]:
    answers: dict[Spot, Answer] = {}
    for place, number in numbers_in(table).items():
        if only is not None and place not in only:
            continue
        near: list[int] = []
        for scale in SCALES:
            window = [(number.value - number.half_unit) / scale, (number.value + number.half_unit) / scale]
            low, high = np.searchsorted(index.sorted_values, window)
            near += index.order[low : min(high, low + 500)].tolist()
        labels = (*table.row_label(place[0]), *table.col_label(place[1][0]))
        best = max(near, key=lambda i: similarity(labels, tuple(v for _, v in index.pairs[i])), default=None)
        answers[place] = (best, best is None)
    return answers


def labelled(table: Table, index: Index, only: Collection[Spot] | None = None) -> dict[Spot, Answer]:
    answers: dict[Spot, Answer] = {}
    names = [tuple(v for _, v in pairs) for pairs in index.pairs[:20_000]]
    for place, number in numbers_in(table).items():
        if only is not None and place not in only:
            continue
        row, col = table.row_label(place[0]), table.col_label(place[1][0])
        fits = [similarity(row, name) + similarity(col, name) for name in names]
        best = int(np.argmax(fits))
        if fits[best] < 1.5:
            continue
        ties = [i for i, fit in enumerate(fits) if fit == fits[best]]
        agree = [i for i in ties if any(number.accepts(float(index.values[i]), s) for s in SCALES)]
        answers[place] = (agree[0] if agree else best, not agree)
    return answers
