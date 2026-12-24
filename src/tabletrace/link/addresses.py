"""Give every stored number an address that can be added and subtracted.

Moving one column to the right in a results table changes the address of the number behind it in the
same way in every row: metric=bleu becomes metric=f1. So the address of a cell is a row part plus a
column part. Each (level, value) pair gets a fixed random 64-bit number and an address is the sum of its
pairs, modulo 2**64. "The same change in every row" then becomes "the same difference in every row",
which can be found by sorting instead of by trying out queries.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from functools import cached_property, lru_cache
from hashlib import blake2b

import numpy as np
from numpy.typing import NDArray

from tabletrace.ingest.names import REPEATS, Pairs
from tabletrace.ingest.results import Leaf, summaries

Hashes = NDArray[np.uint64]
Floats = NDArray[np.float64]
Ints = NDArray[np.int64]

# A paper may print 0.843 as 84.3, or 1234 ms as 1.234 s. The number is how many bits that costs.
SCALES = {1.0: 0.0, 100.0: 1.0, 0.01: 6.0, 0.001: 4.0, 1000.0: 4.0, 1e-6: 6.0}

SYSTEMS = ("place", "settings")  # the two ways of describing a stored number, see ingest/results.py
MAX_REPEATS = 1_000  # repetitions of one experiment that are averaged
# shortcut: no averages in files larger than this, because they hold raw data such as map outlines.
# Raise it if real projects keep all their runs in one huge file.
MAX_AVERAGED = 20_000


@lru_cache(maxsize=500_000)
def pair_hash(level: str, value: str) -> int:
    return int.from_bytes(blake2b(f"{level}\0{value}".encode(), digest_size=8).digest(), "big")


class Index:
    """The stored numbers of one project under one address system."""

    def __init__(self, leaves: Sequence[Leaf], system: str) -> None:
        pairs: list[Pairs] = [getattr(leaf, system) for leaf in leaves]
        self.leaves = [*leaves]
        self.pairs = [
            (*p, ("how", leaf.how)) if leaf.how else p for p, leaf in zip(pairs, leaves, strict=True)
        ]
        for leaf, own in _averages(leaves, pairs):
            self.leaves.append(leaf)
            self.pairs.append(own)
        files: dict[str, int] = {}
        file = np.array([files.setdefault(x.file, len(files)) for x in self.leaves], dtype=np.int64)
        order = np.argsort(file, kind="stable")  # one file after the other, so a file is a slice
        self.leaves = [self.leaves[i] for i in order]
        self.pairs = [self.pairs[i] for i in order]
        self.file: Ints = file[order]
        self.values: Floats = np.array([x.value for x in self.leaves], dtype=np.float64)
        levels: dict[str, int] = {}
        flat = [(levels.setdefault(lv, len(levels)), pair_hash(lv, v)) for own in self.pairs for lv, v in own]
        self.levels = levels
        self._level: Ints = np.array([lv for lv, _ in flat], dtype=np.int64)
        self._hash: Hashes = np.array([h for _, h in flat], dtype=np.uint64)
        self._owner: Ints = np.repeat(np.arange(len(self.pairs)), [len(p) for p in self.pairs])
        self.hash: Hashes = np.zeros(len(self.pairs), dtype=np.uint64)
        np.add.at(self.hash, self._owner, self._hash)
        self._fan: dict[tuple[frozenset[str], int], Hashes] = {}

    @cached_property
    def order(self) -> Ints:
        return np.argsort(self.values, kind="stable")

    @cached_property
    def sorted_values(self) -> Floats:
        return self.values[self.order]

    @cached_property
    def first(self) -> dict[int, int]:
        """Address -> a number stored there. There can be more when an experiment was run again."""
        return dict(zip(self.hash.tolist()[::-1], range(len(self.hash) - 1, -1, -1), strict=True))

    def rests(self, entries: Ints) -> Hashes:
        """For each entry and each of its levels: (position in `entries`, minus the hash of that level)."""
        starts = np.searchsorted(self._owner, entries, "left")
        counts = np.searchsorted(self._owner, entries, "right") - starts
        position = np.repeat(np.arange(len(entries)), counts)
        flat = (
            np.arange(counts.sum())
            - np.repeat(np.cumsum(counts) - counts, counts)
            + np.repeat(starts, counts)
        )
        return np.stack([position.astype(np.uint64), np.uint64(0) - self._hash[flat]], axis=1)

    def changed(self, a: int, b: int) -> frozenset[str]:
        """The levels in which two addresses differ."""
        return frozenset(lv for lv, _ in set(self.pairs[a]) ^ set(self.pairs[b]))

    def choices(self, a: int, b: int) -> int:
        """How many numbers can be reached from `a` by changing only the levels that lead to `b`."""
        changed = self.changed(a, b)
        if not changed:
            return 1
        file = int(self.file[a]) if self.file[a] == self.file[b] else -1
        if file < 0 and len(changed) > 4:
            return len(self.pairs)  # another file and much else besides: this could reach anything
        key = (changed, file)
        if key not in self._fan:
            low, high = np.searchsorted(self.file, [file, file + 1]) if file >= 0 else (0, len(self.pairs))
            start, end = np.searchsorted(self._owner, [low, high])
            wanted = np.zeros(len(self.levels), dtype=bool)
            wanted[[self.levels[lv] for lv in changed]] = True
            drop = start + np.flatnonzero(wanted[self._level[start:end]])
            rest = self.hash[low:high].copy()
            np.subtract.at(rest, self._owner[drop] - low, self._hash[drop])
            self._fan[key] = np.sort(rest)
        rest_of_a = np.uint64(self.hash_of([(lv, v) for lv, v in self.pairs[a] if lv not in changed]))
        low = np.searchsorted(self._fan[key], rest_of_a, "left")
        high = np.searchsorted(self._fan[key], rest_of_a, "right")
        return max(int(high - low), 1)

    @staticmethod
    def hash_of(pairs: Sequence[tuple[str, str]]) -> int:
        return sum(pair_hash(lv, v) for lv, v in pairs) % 2**64


def _averages(leaves: Sequence[Leaf], pairs: Sequence[Pairs]) -> list[tuple[Leaf, Pairs]]:
    """Averages, best values and spreads over seeds, folds and plain lists, which papers print."""
    size = Counter(leaf.file for leaf in leaves)
    groups: dict[Pairs, list[int]] = defaultdict(list)
    for i, own in enumerate(pairs):
        if leaves[i].how or size[leaves[i].file] > MAX_AVERAGED:
            continue
        repeats = [lv for lv, _ in own if lv in REPEATS or lv.endswith("#")]
        for level in repeats:
            groups[tuple(p for p in own if p[0] != level)].append(i)
        if len(repeats) > 1:
            groups[tuple(p for p in own if p[0] not in repeats)].append(i)
    found: list[tuple[Leaf, Pairs]] = []
    for rest, members in groups.items():
        if not 2 <= len(members) <= MAX_REPEATS:
            continue
        first, last = leaves[members[0]], leaves[members[-1]]
        file, pointer = _common(first.file, last.file), _common(first.pointer, last.pointer)
        for how, value in summaries(np.array([leaves[i].value for i in members])).items():
            if how != "last" and np.isfinite(value):
                leaf = Leaf(value, file, pointer, rest, rest, first.words, how, len(members))
                found.append((leaf, (*rest, ("how", how))))
    return found


def _common(a: str, b: str) -> str:
    """Two paths as one pattern: runs/seed0/acc and runs/seed1/acc become runs/*/acc."""
    left, right = a.split("/"), b.split("/")
    if len(left) != len(right):
        return a
    return "/".join(x if x == y else "*" for x, y in zip(left, right, strict=True))
