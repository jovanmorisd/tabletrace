"""Find the few settings that tell a list of records apart.

A row of a results file may hold twenty fields: a run id, the model, the dataset, the seed, the GPU,
and a dozen measurements. To say which row a table cell came from we want the shortest description,
such as model=vit, dataset=cifar10, seed=3. In database terms, this looks for a small key.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from tabletrace.ingest.names import REPEATS, Pairs, split_names, strip_ids

Scalar = str | int | float | bool | None

MAX_TEXT = 120  # longer text is prose, not a setting
_ID_NAME = re.compile(
    r"(?:^|[_\- ])(?:id|uuid|guid|hash|sha\d*|time|timestamp|date|created|updated|url|unnamed.*)$", re.I
)


@dataclass(slots=True)
class _Column:
    pairs: list[Pairs]  # what the column says about each record
    codes: NDArray[np.int64]  # the same as whole numbers
    distinct: int


def identify(records: Sequence[Mapping[str, Scalar]], enough: int | None = None) -> list[Pairs]:
    """For each record, the settings that tell it apart. Empty when nothing does.

    Records that share all their settings get equal answers: they are repetitions of one experiment.
    `enough` stops early once that many groups exist.
    """
    count = len(records)
    enough = enough or count
    repeated, unique, sweep = _columns(records)
    chosen: list[_Column] = []
    groups, found = np.zeros(count, dtype=np.int64), 1
    for column, is_number in repeated:
        refined, size = _refine(groups, column)
        # A real setting multiplies the groups. A measurement that happens to repeat does not.
        if size > found and (not is_number or 2 * size >= found * column.distinct):
            chosen, groups, found = [*chosen, column], refined, size
        if found >= enough:
            break
    if found < min(enough, count) and (unique or (sweep and not chosen)):
        chosen = [*chosen, unique or sweep]  # type: ignore[list-item]
        found = _count(chosen, count)
    for column in list(chosen):  # drop whatever the others make unnecessary
        others = [c for c in chosen if c is not column]
        if others and _count(others, count) == found:
            chosen = others
    return [tuple(pair for column in chosen for pair in column.pairs[i]) for i in range(count)]


def _columns(
    records: Sequence[Mapping[str, Scalar]],
) -> tuple[list[tuple[_Column, bool]], _Column | None, _Column | None]:
    """Columns that repeat, the first text column that never does, and the first steadily rising number."""
    names = dict.fromkeys(name for record in records for name in record)
    text: list[tuple[_Column, bool]] = []
    numbers: list[tuple[_Column, bool]] = []
    unique: _Column | None = None
    sweep: _Column | None = None
    for name in names:
        values = [record.get(name) for record in records]
        present = [v for v in values if v is not None]
        if len(present) < 0.5 * len(values) or _ID_NAME.search(name):
            continue
        if all(isinstance(v, bool | str) for v in present):
            words = ["" if v is None else str(v) for v in values]
            if max(map(len, words)) > MAX_TEXT or not any(map(strip_ids, words)):
                continue
            column = _column([_named(name, pairs) for pairs in split_names(words)])
            if 2 <= column.distinct < len(records):
                text.append((column, False))
            elif column.distinct == len(records) > 1 and not unique and not _is_numbering(words):
                unique = column
        elif all(isinstance(v, int | float) and not isinstance(v, bool) for v in present):
            column = _column([((name, "" if v is None else f"{v:g}"),) for v in values])
            known = name.lower() in REPEATS
            if 2 <= column.distinct < len(records) and (known or all(float(v).is_integer() for v in present)):
                numbers.append((column, True))
            elif sweep is None and len(present) == len(values) > 1 and _rises(present):
                sweep = column
    return [*text, *numbers], unique, sweep


def _named(name: str, pairs: Pairs) -> Pairs:
    """Name the parts of a text field: `model` if whole, `run.0` and `run.1` if split."""
    parts = sum(1 for level, _ in pairs if level.isdigit())
    return tuple(((name if parts == 1 else f"{name}.{lv}") if lv.isdigit() else lv, v) for lv, v in pairs)


def _column(pairs: list[Pairs]) -> _Column:
    codes: dict[Pairs, int] = {}
    numbered = np.fromiter((codes.setdefault(p, len(codes)) for p in pairs), dtype=np.int64, count=len(pairs))
    return _Column(pairs, numbered, len(codes))


def _refine(groups: NDArray[np.int64], column: _Column) -> tuple[NDArray[np.int64], int]:
    values, refined = np.unique(groups * column.distinct + column.codes, return_inverse=True)
    return refined.astype(np.int64), len(values)


def _count(columns: Sequence[_Column], records: int) -> int:
    groups, found = np.zeros(records, dtype=np.int64), 1
    for column in columns:
        groups, found = _refine(groups, column)
    return found


def _is_numbering(words: Sequence[str]) -> bool:
    """Do the values differ only in their digits, as run_1, run_2 and run_3 do?"""
    return len({re.sub(r"\d+", "", strip_ids(word)) for word in words}) <= 0.5 * len(words)


def _rises(values: Sequence[Scalar]) -> bool:
    numbers = [float(v) for v in values if v is not None]
    return all(a < b for a, b in itertools.pairwise(numbers)) and len(numbers) > 1
