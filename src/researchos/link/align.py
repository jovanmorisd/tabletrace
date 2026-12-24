"""Find the runs behind a table by explaining many cells at once.

A single number matches something by accident all the time. A whole block of numbers that keep the same
spacing between their addresses does not. The search works in three steps:

1. Look up every printed number: which stored numbers could it be?
2. Vote: which difference between two columns (or two rows) turns up again and again?
3. Grow: start from the best votes and add rows and columns while they explain more than they cost.

Everything is counted in bits. A match earns more bits the less likely it is by chance, and an address
costs more bits the more addresses there were to choose from. Then the explained cells are taken out and
the search starts again on the rest, because one table may be fed by several files.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from math import log2

import numpy as np
from numpy.typing import NDArray

from researchos.extract.numbers import PrintedNumber
from researchos.ingest.results import Leaf
from researchos.link.addresses import SCALES, Floats, Hashes, Index, Ints, pair_hash
from researchos.link.words import similarity
from researchos.model import Table

Part = tuple[int, str]  # a column, and which number in the cell: "", "1", ... with "±" for a spread
Line = tuple[int, Part | None]  # a row is (r, None), a column is (-1, part)

ERROR_RATE = 0.03  # how often a printed number is wrong; only its order of magnitude matters
LEAST_CHANCE = 1e-5  # no single match counts for more than about 17 bits
UNIT_BITS = 4.0  # units change between columns; between rows that is rare
DERIVED_BITS = 2.0  # what it costs to use an average that is not stored as such
FEW = 150  # cells with more candidates than this confirm a block but never start one
MANY = 3_000  # with more candidates than this, a number says nothing
LABEL_BITS = 5.0  # what full agreement between a label and a name is worth
SAME_BITS = 6.0  # what it costs to say that two rows or columns print the very same numbers
MISSING_BITS = -5.0  # the address holds no number, which is as bad as holding another one
SEEDS = 12  # starting points that are grown in each round
MAX_BLOCKS = 8
ENOUGH_TO_ACCUSE = 4.0  # bits: a mismatch counts when its row and column are 16 times likelier than others
LEAST_BLOCK = 6.0  # bits below which a block may well be an accident
_SCALE_HASH = {scale: 0 if scale == 1.0 else pair_hash("scale", str(scale)) for scale in SCALES}


@dataclass(frozen=True, slots=True)
class Link:
    """What the linker says about one printed number."""

    table: str
    row: int
    col: int
    part: str
    printed: PrintedNumber
    leaf: Leaf
    scale: float
    agrees: bool
    support: float  # bits for this address, over the next best one, using this number too
    others: float  # the same without this number: how sure we are if the number itself were wrong
    block: float  # bits for the whole block of cells it was found with


@dataclass(slots=True)
class _Cell:
    """A printed number and the stored numbers it could be."""

    number: PrintedNumber
    entry: Ints  # positions in the index
    scale: Floats
    hash: Hashes  # their addresses in rising order, with the scale as one more level
    match: float  # bits earned when the predicted address holds this number
    miss: float  # bits lost when it holds another

    def find(self, address: int) -> int | None:
        """Where the address is among the candidates."""
        key = np.uint64(address)
        i = int(np.searchsorted(self.hash, key))
        return i if i < len(self.hash) and self.hash[i] == key else None

    def holds(self, addresses: Hashes) -> NDArray[np.bool_]:
        if not len(self.hash):
            return np.zeros(len(addresses), dtype=np.bool_)
        where = np.minimum(np.searchsorted(self.hash, addresses), len(self.hash) - 1)
        found: NDArray[np.bool_] = self.hash[where] == addresses
        return found


@dataclass(slots=True)
class _Offset:
    """The address change that leads to a row or column, and how well it is established."""

    value: int
    cost: float = 0.0
    label: float = 0.0
    margin: float = 99.0  # bits by which it beats the next best address
    shared: bool = False  # another row or column has the very same address


@dataclass(slots=True)
class _Block:
    base: int
    lines: dict[Line, _Offset]
    score: float
    anchor: tuple[int, Part]


def link_table(table: Table, indexes: Sequence[Index]) -> list[Link]:
    """The best explanation of each number in the table. Numbers without one are left out."""
    searches = [_Search(table, index) for index in indexes if index.leaves]
    found: dict[tuple[int, Part], Link] = {}
    for _ in range(MAX_BLOCKS):
        options = [(block.score, i, block) for i, s in enumerate(searches) if (block := s.best_block())]
        if not options:
            break
        _, i, block = max(options, key=lambda option: option[:2])
        links = searches[i].explain(block)
        for link in links:
            place = (link.row, (link.col, link.part))
            old = found.get(place)
            # A number that breaks a strong pattern may still turn up somewhere else: that is no excuse.
            if not old or (link.agrees and not old.agrees and old.others < ENOUGH_TO_ACCUSE):
                found[place] = link
        explained = [(link.row, (link.col, link.part)) for link in links if link.agrees]
        if not explained:
            break
        for search in searches:
            for place in explained:
                search.cells.pop(place, None)
    return [found[place] for place in sorted(found)]


def numbers_in(table: Table) -> dict[tuple[int, Part], PrintedNumber]:
    """Every printed number of a table that could be a result, by row, column and part."""
    numbers: dict[tuple[int, Part], PrintedNumber] = {}
    for cell in table.body():
        for i, number in enumerate(cell.numbers):
            part = str(i) if i else ""
            numbers[cell.row, (cell.col, part)] = number
            if number.spread:
                numbers[cell.row, (cell.col, part + "±")] = number.spread
    return numbers


class _Search:
    """The search over one table in one address system."""

    def __init__(self, table: Table, index: Index) -> None:
        self.table = table
        self.index = index
        self.cells = {place: self._look_up(number) for place, number in numbers_in(table).items()}
        self.printed = numbers_in(table)

    def _look_up(self, number: PrintedNumber) -> _Cell:
        index, value = self.index, number.value
        reach = number.half_unit * (1 + 1e-6) + 1e-15 * abs(value)
        entries: list[Ints] = []
        for scale in SCALES:
            low, high = np.searchsorted(
                index.sorted_values, [(value - reach) / scale, (value + reach) / scale]
            )
            entries.append(index.order[low:high])
        scales = np.repeat(np.array(list(SCALES)), [len(e) for e in entries])
        shift = np.repeat(np.array(list(_SCALE_HASH.values()), dtype=np.uint64), [len(e) for e in entries])
        entry = np.concatenate(entries)
        # Chance: how many stored numbers of about this size would also have matched?
        around = sorted((value / 1.5, value * 1.5)) if value else (-reach, reach)
        low, high = np.searchsorted(index.sorted_values, around)
        others = max(len(entries[0]) - 1, 0) / (high - low + 1)
        width = 2 * reach / (0.8 * abs(value)) if value else 0.3
        chance = min(max(others, width, LEAST_CHANCE), 0.9)
        address = index.hash[entry] + shift
        order = np.argsort(address, kind="stable")
        return _Cell(
            number,
            entry[order],
            scales[order],
            address[order],
            log2((1 - ERROR_RATE) / chance),
            log2(ERROR_RATE / (1 - chance)),
        )

    # ------------------------------------------------------------ where to start

    def best_block(self) -> _Block | None:
        blocks: list[_Block] = []
        for place, i in self._seeds():
            address = int(self.cells[place].hash[i])
            if not any(self._holds(block, place, address) for block in blocks):
                blocks.append(self._grow(place, i))
        good = [b for b in blocks if b.score >= LEAST_BLOCK]
        return max(good, key=lambda b: b.score) if good else None

    def _seeds(self) -> list[tuple[tuple[int, Part], int]]:
        votes: dict[tuple[tuple[int, Part], int], float] = {}
        for by_row in (True, False):
            for score, place, i in self._votes(by_row):
                key = (place, i)
                votes[key] = max(votes.get(key, 0.0), score)
        best = sorted(votes, key=lambda key: -votes[key])[:SEEDS]
        return list(dict.fromkeys([*best, *self._list_seeds(), *self._file_seeds()]))

    def _votes(self, by_row: bool) -> list[tuple[float, tuple[int, Part], int]]:
        """Differences between two columns that occur in several rows, or the same with rows."""
        lines: dict[Line, dict[Line, tuple[int, Part]]] = defaultdict(dict)
        for (r, part), cell in self.cells.items():
            if 0 < len(cell.entry) <= FEW:
                a, b = (-1, part), (r, None)
                lines[a if by_row else b][b if by_row else a] = (r, part)
        found: list[tuple[float, tuple[int, Part], int]] = []
        pairs = list(combinations(lines, 2))
        if len(pairs) > 300:  # in a wide table, neighbours are enough to start from
            order = list(lines)
            pairs = [(a, b) for i, a in enumerate(order) for b in order[i + 1 : i + 4]]
        for first, second in pairs:
            shared = [k for k in lines[first] if k in lines[second]]
            if len(shared) < 2:
                continue
            steps, weights, starts = [], [], []
            owners: list[Ints] = []
            for k in shared:
                one, two = self.cells[lines[first][k]], self.cells[lines[second][k]]
                step = (two.hash[None, :] - one.hash[:, None]).ravel()
                step, where = np.unique(step, return_index=True)
                steps.append(step)
                weights.append(np.full(len(step), min(one.match, two.match)))
                starts.append(where // len(two.hash))
                owners.append(np.full(len(step), len(owners)))
            step, inverse = np.unique(np.concatenate(steps), return_inverse=True)
            total = np.bincount(inverse, np.concatenate(weights))
            rows = np.bincount(inverse)
            total[rows < 2] = 0
            for s in np.argsort(-total)[:2]:
                if total[s] <= 0:
                    break
                at = int(np.flatnonzero(inverse == s)[0])
                place = lines[first][shared[int(np.concatenate(owners)[at])]]
                found.append((float(total[s]), place, int(np.concatenate(starts)[at])))
        return found

    def _list_seeds(self) -> list[tuple[tuple[int, Part], int]]:
        """For single rows and columns: numbers whose addresses are the same except for one level."""
        keys: list[Hashes] = []
        for cell in self.cells.values():
            rests = self.index.rests(cell.entry) if len(cell.entry) <= MANY else np.zeros((0, 2), np.uint64)
            keys.append(np.unique(rests[:, 1] + cell.hash[rests[:, 0].astype(np.int64)]))
        weights = [
            np.full(len(k), max(c.match - 2, 0.0)) for k, c in zip(keys, self.cells.values(), strict=True)
        ]
        if not sum(map(len, keys)):
            return []
        key, inverse = np.unique(np.concatenate(keys), return_inverse=True)
        total = np.bincount(inverse, np.concatenate(weights))
        total[np.bincount(inverse) < 2] = 0
        seeds: list[tuple[tuple[int, Part], int]] = []
        for k in np.argsort(-total)[:6]:
            if total[k] <= 0:
                break
            for place in sorted(self.cells, key=lambda p: -self.cells[p].match):
                cell = self.cells[place]
                if len(cell.entry) <= MANY:
                    rests = self.index.rests(cell.entry)
                    hit = np.flatnonzero(rests[:, 1] + cell.hash[rests[:, 0].astype(np.int64)] == key[k])
                    if len(hit):
                        seeds.append((place, int(rests[hit[0], 0])))
                        break
        return seeds

    def _file_seeds(self) -> list[tuple[tuple[int, Part], int]]:
        """For tables with a single column of numbers: files that hold many of them."""
        scores: dict[int, float] = defaultdict(float)
        size = np.bincount(self.index.file)
        for cell in self.cells.values():
            files = np.unique(self.index.file[cell.entry[cell.scale == 1.0]])
            for file in files:
                scores[int(file)] += max(0.0, cell.match - log2(size[file]))
        seeds: list[tuple[tuple[int, Part], int]] = []
        for file in sorted(scores, key=lambda f: -scores[f])[:4]:
            inside = {
                place: np.flatnonzero((self.index.file[cell.entry] == file) & (cell.scale == 1.0))
                for place, cell in self.cells.items()
            }
            usable = [place for place, where in inside.items() if 0 < len(where) <= 3]
            for place in sorted(usable, key=lambda p: -self.cells[p].match)[:2]:
                seeds += [(place, int(i)) for i in inside[place]]
        return seeds

    # ------------------------------------------------------------ growing a block

    def _grow(self, anchor: tuple[int, Part], start: int) -> _Block:
        row, part = anchor
        cell = self.cells[anchor]
        block = _Block(int(cell.hash[start]), {(row, None): _Offset(0), (-1, part): _Offset(0)}, 0.0, anchor)
        everything: list[Line] = [
            *((-1, p) for p in dict.fromkeys(p for _, p in self.cells)),
            *((r, None) for r in dict.fromkeys(r for r, _ in self.cells)),
        ]
        fixed = {(row, None), (-1, part)}
        for _ in range(4):
            before = {line: offset.value for line, offset in block.lines.items()}
            waiting = [line for line in everything if line not in block.lines]
            while waiting:  # add the line that fits best, then look again
                fits = {line: fit for line in waiting if (fit := self._fit(block, line))}
                if not fits:
                    break
                ranked = sorted(fits, key=lambda x: -fits[x][0])
                block.lines[ranked[0]] = fits[ranked[0]][1]
                waiting = [line for line in ranked if line not in block.lines]
                if len(block.lines) > 4:  # the block is established, so the rest cannot change the order
                    for line in ranked[1:]:
                        if fit := self._fit(block, line):
                            block.lines[line] = fit[1]
                    break
            for line in [x for x in block.lines if x not in fixed]:
                del block.lines[line]
                if fit := self._fit(block, line):
                    block.lines[line] = fit[1]
            if before == {line: offset.value for line, offset in block.lines.items()}:
                break
        first = SCALES[float(cell.scale[start])] + log2(len(self.index.leaves))
        first += DERIVED_BITS if self.index.leaves[int(cell.entry[start])].how else 0.0
        block.score = (
            sum(self._bits(block, place) for place in self._places(block))
            - sum(offset.cost - offset.label for offset in block.lines.values())
            - first
        )
        return block

    def _holds(self, block: _Block, place: tuple[int, Part], address: int) -> bool:
        lines: tuple[Line, Line] = ((place[0], None), (-1, place[1]))
        return all(x in block.lines for x in lines) and self._address(block, place) == address

    def _places(self, block: _Block) -> list[tuple[int, Part]]:
        rows = [r for r, part in block.lines if part is None]
        parts = [part for _, part in block.lines if part is not None]
        return [(r, part) for r in rows for part in parts if (r, part) in self.cells]

    def _address(self, block: _Block, place: tuple[int, Part]) -> int:
        row, part = place
        return (block.base + block.lines[row, None].value + block.lines[-1, part].value) % 2**64

    def _bits(self, block: _Block, place: tuple[int, Part]) -> float:
        cell, address = self.cells[place], self._address(block, place)
        if cell.find(address) is not None:
            return cell.match
        return cell.miss if self._stored(address) else MISSING_BITS

    def _stored(self, address: int) -> tuple[int, float] | None:
        """The number kept under an address, whatever the scale."""
        for scale, shift in _SCALE_HASH.items():
            if (entry := self.index.first.get((address - shift) % 2**64)) is not None:
                return entry, scale
        return None

    def _fit(self, block: _Block, line: Line) -> tuple[float, _Offset] | None:
        """The best address change for a row or column given the rest of the block."""
        crossing = [other for other in block.lines if (other[1] is None) != (line[1] is None)]
        cells: list[tuple[_Cell, int, Line]] = []
        for other in crossing:
            place = (other[0], line[1]) if line[1] is not None else (line[0], other[1])
            if place in self.cells:
                known = (block.base + block.lines[other].value) % 2**64
                cells.append((self.cells[place], known, other))
        if not cells:
            return None
        few = [c for c in cells if 0 < len(c[0].entry) <= FEW]
        if not few:  # common numbers only: try the least common one, unless it could be anything
            few = sorted((c for c in cells if len(c[0].entry)), key=lambda c: len(c[0].entry))[:1]
            if not few or len(few[0][0].entry) > MANY:
                return None
        offsets = np.unique(np.concatenate([c.hash - np.uint64(known) for c, known, _ in few]))
        gains = np.zeros(len(offsets))
        for cell, known, _ in cells:
            gains += np.where(cell.holds(offsets + np.uint64(known)), cell.match, 0.0)
        taken = {o.value for x, o in block.lines.items() if (x[1] is None) == (line[1] is None) and x != line}
        best: list[tuple[float, _Offset, dict[Line, float]]] = []
        # Many addresses may fit equally well. Those in the file already in use are the cheap ones.
        home = np.array(
            [self.index.file[near[0]] for _, _, o in few if (near := self._neighbour(block, line, o))]
        )
        close = [c.hash[np.isin(self.index.file[c.entry], home)] - np.uint64(known) for c, known, _ in few]
        order = np.argsort(-gains - 6.0 * np.isin(offsets, np.concatenate(close)), kind="stable")
        for k in order[:10]:
            offset = int(offsets[k])
            gain, cost, label = 0.0, 99.0, 0.0
            says: dict[Line, float] = {}  # what the table should print under this address
            for cell, known, other in cells:
                address = (known + offset) % 2**64
                hit = cell.find(address)
                if hit is None:
                    if stored := self._stored(address):
                        says[other] = float(self.index.values[stored[0]]) * stored[1]
                    gain += cell.miss if stored else MISSING_BITS
                    continue
                gain += cell.match
                entry = int(cell.entry[hit])
                says[other] = float(self.index.values[entry]) * float(cell.scale[hit])
                if cost == 99.0 and (near := self._neighbour(block, line, other)):
                    cost = log2(self.index.choices(near[0], entry)) + len(self.index.changed(near[0], entry))
                    if cell.scale[hit] != near[1]:
                        cost += SCALES[float(cell.scale[hit])] + (UNIT_BITS if line[1] is None else 0.0)
                    label = self._label_bits(line, near[0], entry)
            if cost < 99.0:
                shared = offset in taken
                cost += SAME_BITS if shared else 0.0
                best.append((gain - cost + label, _Offset(offset, cost, label, shared=shared), says))
        if not best:
            return None
        best.sort(key=lambda option: -option[0])
        total, winner, said = best[0]
        # The same result stored twice is no rival: it has to say something visibly different.
        size = {other: 2 * cell.number.half_unit for cell, _, other in cells}
        rivals = [
            score
            for score, _, says in best[1:]
            if any(abs(says[other] - said[other]) > size[other] for other in says.keys() & said.keys())
        ]
        winner.margin = total - max(rivals, default=0.0)
        return (total, winner) if total > 0 else None

    def _neighbour(self, block: _Block, line: Line, other: Line) -> tuple[int, float] | None:
        """A stored number on the same row or column that is already part of the block."""
        for known in block.lines:
            if (known[1] is None) == (line[1] is None) and known != line:
                address = (block.base + block.lines[known].value + block.lines[other].value) % 2**64
                if found := self._stored(address):
                    return found
        return None

    def _label_bits(self, line: Line, near: int, entry: int) -> float:
        """Does the name of the new address agree with this label, or rather with another one?"""
        old = set(self.index.pairs[near])
        name = tuple(value for pair in self.index.pairs[entry] if pair not in old for value in pair[1:])
        own = similarity(self._label(line), name)
        if line[1] is None:
            rest: list[Line] = [(r, None) for r in {r for r, _ in self.cells} if r != line[0]]
        else:
            rest = [(-1, p) for p in {p for _, p in self.cells} if p[0] != line[1][0]]
        other = max((similarity(self._label(x), name) for x in rest), default=0.0)
        return LABEL_BITS * (own if own >= other else own - other)

    def _label(self, line: Line) -> tuple[str, ...]:
        return self.table.row_label(line[0]) if line[1] is None else self.table.col_label(line[1][0])

    # ------------------------------------------------------------ what the block says

    def explain(self, block: _Block) -> list[Link]:
        links: list[Link] = []
        places = self._places(block)
        bits = {place: self._bits(block, place) for place in places}
        start = {(block.anchor[0], None), (-1, block.anchor[1])}
        # The number the search began with had no rivals to beat, so it is only as sure as the rest.
        surest = max(
            (offset.margin for line, offset in block.lines.items() if line not in start), default=0.0
        )
        for place in places:
            row, part = place
            address = self._address(block, place)
            cell = self.cells[place]
            hit = cell.find(address)
            if hit is not None:
                entry, scale = int(cell.entry[hit]), float(cell.scale[hit])
            elif any(block.lines[line].shared for line in ((row, None), (-1, part))):
                continue  # a row that repeats another one may still differ from it
            elif stored := self._stored(address):
                entry, scale = stored
            else:
                continue
            support, others = 99.0, 99.0
            for line in ((row, None), (-1, part)):
                offset = block.lines[line]
                mine = [b for p, b in bits.items() if (p[0] == row if line[1] is None else p[1] == part)]
                total = sum(mine) - offset.cost + offset.label
                margin = surest if line in start else offset.margin
                support = min(support, total, margin)
                others = min(others, total - bits[place], margin - max(bits[place], 0.0))
            links.append(
                Link(
                    self.table.name,
                    row,
                    part[0],
                    part[1],
                    cell.number,
                    self.index.leaves[entry],
                    scale,
                    hit is not None,
                    support,
                    others,
                    block.score,
                )
            )
        return links
