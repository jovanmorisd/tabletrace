"""Read a folder of experiment results as one tree of numbers.

Folders, files, JSON keys and CSV rows are all treated the same: as levels on the way to a number.
The levels are the number's address. Each number gets two addresses:

- `place` follows names: runs / vit_cifar10 / seed3 / metrics / acc
- `settings` describes list items and files by what is written in them: model=vit, dataset=cifar10, seed=3

Which one lines up with a printed table differs between projects, so both are kept.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from tabletrace.extract.numbers import read_numbers
from tabletrace.ingest.names import REPEATS, Pairs, split_names
from tabletrace.ingest.settings import Scalar, identify

MAX_FILE = 64_000_000  # bytes
MAX_NUMBERS = 200_000  # in one file
MAX_ROWS = 300_000
MAX_DEPTH = 40
LONG_LOG = 2_000  # records; longer lists are summarised, because no table cell quotes row 1,734
LONG_CURVE = 200  # the same for plain lists of numbers

_FORMATS = {".json", ".jsonl", ".ndjson", ".csv", ".tsv"}
_NOT_RESULTS = {
    "package.json", "package-lock.json", "composer.json", "tsconfig.json", "vocab.json", "tokenizer.json",
    "tokenizer_config.json", "added_tokens.json", "special_tokens_map.json", "manifest.webmanifest",
}  # fmt: skip
_NOT_RESULT_FOLDERS = {"node_modules", "__pycache__", "venv", "site-packages"}
_CONFIG_KEYS = {
    "config", "cfg", "args", "params", "hparams", "hyperparameters", "hyper_parameters", "settings",
    "options",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Leaf:
    """One stored number, or one summary of many rows, with where it is and what it is about."""

    value: float
    file: str
    pointer: str  # a JSON pointer such as /cells/0/acc; for CSV, /row/column
    place: Pairs
    settings: Pairs
    words: str = ""  # text stored beside the number, for matching labels
    how: str = ""  # "mean", "max" and so on when this summarises a long list
    rows: int = 1


@dataclass(slots=True)
class Results:
    leaves: list[Leaf] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)  # file -> why


@dataclass(slots=True)
class _File:
    name: str
    data: Any
    place: Pairs = ()
    settings: Pairs = ()


def read_results(root: Path) -> Results:
    """Every number in the result files under `root`. Links that lead out of the folder are ignored."""
    results = Results()
    files = [_File(name, data) for name, data in _load(root.resolve(), results)]
    _address_files(files)
    for file in files:
        leaves = _Walk(file).leaves()
        if len(leaves) > MAX_NUMBERS:
            results.skipped[file.name] = f"holds more than {MAX_NUMBERS:,} separate numbers"
        else:
            results.leaves += leaves
    return results


# ---------------------------------------------------------------- finding and parsing files


def _load(root: Path, results: Results) -> Iterator[tuple[str, Any]]:
    for path in _find(root):
        name = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > MAX_FILE:
                results.skipped[name] = f"larger than {MAX_FILE // 1_000_000} MB"
                continue
            yield name, _parse(path)
        except RecursionError:
            results.skipped[name] = "nested too deeply"
        except (OSError, ValueError, csv.Error) as error:
            results.skipped[name] = f"could not be read: {str(error)[:80]}"


def _find(root: Path) -> list[Path]:
    found: list[Path] = []
    for folder, subfolders, names in os.walk(root, followlinks=False):
        subfolders[:] = [s for s in subfolders if s not in _NOT_RESULT_FOLDERS and not s.startswith(".")]
        for name in names:
            path = Path(folder) / name
            if path.suffix.lower() in _FORMATS and name.lower() not in _NOT_RESULTS and not path.is_symlink():
                found.append(path)
    return sorted(p for p in found if p.resolve().is_relative_to(root))


def _parse(path: Path) -> Any:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    kind = path.suffix.lower()
    if kind == ".json":
        return json.loads(text)
    if kind in (".jsonl", ".ndjson"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return _parse_table(text, "\t" if kind == ".tsv" else "")


def _parse_table(text: str, separator: str) -> list[dict[str, Scalar]]:
    first = text.lstrip().partition("\n")[0]
    separator = separator or max(",;\t|", key=first.count)
    csv.field_size_limit(10_000_000)
    rows = [
        row for row in csv.reader(io.StringIO(text), delimiter=separator) if any(cell.strip() for cell in row)
    ]
    if len(rows) > MAX_ROWS:
        raise ValueError(f"more than {MAX_ROWS:,} rows")
    if not rows:
        return []
    header = [cell.strip() for cell in rows[0]]
    if all(isinstance(_typed(cell), int | float) for cell in header):  # a file without a header row
        header = [""] * len(header)
    else:
        rows = rows[1:]
    names: list[str] = []
    for i, name in enumerate(header):
        name = name or f"column {i + 1}"
        names.append(name if name not in names else f"{name}.{i + 1}")
    return [{name: _typed(cell) for name, cell in zip(names, row, strict=False)} for row in rows]


def _typed(cell: str) -> Scalar:
    cell = cell.strip()
    if not cell:
        return None
    if cell.lower() in ("true", "false"):
        return cell.lower() == "true"
    try:
        return int(cell)
    except ValueError:
        try:
            return float(cell)
        except ValueError:
            return cell


# ---------------------------------------------------------------- addresses of files


def _address_files(files: list[_File]) -> None:
    """Give every file its two addresses, comparing it with the files and folders around it."""
    split: dict[str, Pairs] = {}
    pools: dict[tuple[int, str], set[str]] = defaultdict(set)  # paths that sit side by side
    for file in files:
        parts = file.name.split("/")
        for depth in range(len(parts)):
            pools[depth, parts[depth - 1] if depth else ""].add("/".join(parts[: depth + 1]))
    is_file = {f.name for f in files}
    for (depth, _), paths in pools.items():
        ordered = sorted(paths)
        for wanted, level in ((False, f"folder{depth}"), (True, "file")):
            members = [p for p in ordered if (p in is_file) == wanted]
            names = [p.rpartition("/")[2] for p in members]
            stems = [n.rpartition(".")[0] if wanted else n for n in names]
            for path, pairs in zip(members, split_names(stems), strict=True):
                split[path] = tuple((f"{level}.{lv}" if lv.isdigit() else lv, v) for lv, v in pairs)
    alike: dict[tuple[Any, ...], list[_File]] = defaultdict(list)
    for file in files:
        parts = file.name.split("/")
        file.place = tuple(pair for i in range(len(parts)) for pair in split["/".join(parts[: i + 1])])
        file.settings = file.place
        if isinstance(file.data, dict):
            alike[len(parts), *sorted(map(str, file.data))].append(file)
    for group in alike.values():
        records = [_scalars(file.data) for file in group]
        if len(group) > 1 and any(records):
            described = identify([{**r, **dict(f.place)} for r, f in zip(records, group, strict=True)])
            for file, pairs in zip(group, described, strict=True):
                file.settings = tuple(
                    (lv.removesuffix(".0") if lv in dict(file.place) else lv, v) for lv, v in pairs
                )


def _scalars(node: Mapping[str, Any]) -> dict[str, Scalar]:
    """The plain values in a JSON object, including those in a nested config."""
    found: dict[str, Scalar] = {}
    for key, value in node.items():
        if isinstance(value, dict) and str(key).lower() in _CONFIG_KEYS:
            found.update({k: v for k, v in _scalars(value).items() if k not in node})
        elif value is None or isinstance(value, str | int | float | bool):
            found[str(key)] = value
    return found


# ---------------------------------------------------------------- numbers inside a file


class _Walk:
    """One pass over a parsed file that turns every number into a leaf."""

    def __init__(self, file: _File) -> None:
        self.file = file
        self.found: list[Leaf] = []
        self.keys: dict[tuple[int, str], dict[str, Pairs]] = {}

    def leaves(self) -> list[Leaf]:
        pools: dict[tuple[int, str], dict[str, None]] = defaultdict(dict)
        self._collect_keys(self.file.data, 0, "", pools)
        for pool, names in pools.items():
            numbered = _is_count(list(names))
            split = [(("#", n),) for n in names] if numbered else split_names(names)
            self.keys[pool] = dict(zip(names, split, strict=True))
        self._visit(self.file.data, 0, "", "", self.file.place, self.file.settings, ())
        return self.found

    def _collect_keys(
        self, node: Any, depth: int, parent: str, pools: dict[tuple[int, str], dict[str, None]]
    ) -> None:
        """Keys under the same parent name are compared with each other, across the whole file."""
        if depth > MAX_DEPTH:
            raise RecursionError
        if isinstance(node, dict):
            for key, child in node.items():
                pools[depth, parent].setdefault(str(key))
                self._collect_keys(child, depth + 1, str(key), pools)
        elif isinstance(node, list):
            for child in node:
                if isinstance(child, dict | list):
                    self._collect_keys(child, depth + 1, parent, pools)

    def _visit(
        self,
        node: Any,
        depth: int,
        parent: str,
        pointer: str,
        place: Pairs,
        settings: Pairs,
        words: tuple[str, ...],
    ) -> None:
        if isinstance(node, dict):
            words = (*words, *(v for v in _scalars(node).values() if isinstance(v, str) and len(v) < 80))
            for key, child in node.items():
                step = tuple(
                    (f"{depth}{'' if lv == '#' else '.'}{lv}" if lv == "#" or lv.isdigit() else lv, v)
                    for lv, v in self.keys[depth, parent][str(key)]
                )
                at = f"{pointer}/{str(key).replace('~', '~0').replace('/', '~1')}"
                self._visit(child, depth + 1, str(key), at, (*place, *step), (*settings, *step), words)
        elif isinstance(node, list):
            self._visit_list(node, depth, parent, pointer, place, settings, words)
        else:
            self._add(node, pointer, place, settings, words)

    def _visit_list(
        self,
        node: list[Any],
        depth: int,
        parent: str,
        pointer: str,
        place: Pairs,
        settings: Pairs,
        words: tuple[str, ...],
    ) -> None:
        records = [_scalars(item) for item in node if isinstance(item, dict)]
        if len(records) == len(node) > LONG_LOG:
            self._summarise(records, depth, pointer, place, settings, words)
            return
        if len(node) > LONG_CURVE and all(isinstance(x, int | float) for x in node):
            self._summary([float(x) for x in node], pointer, place, settings, words)
            return
        told_apart = identify(records) if len(records) == len(node) > 1 else [()] * len(node)
        for i, item in enumerate(node):
            position: Pairs = ((f"{depth}#", str(i)),) if len(node) > 1 else ()
            own = told_apart[i] or position
            self._visit(
                item, depth + 1, parent, f"{pointer}/{i}", (*place, *position), (*settings, *own), words
            )

    def _add(self, value: Any, pointer: str, place: Pairs, settings: Pairs, words: tuple[str, ...]) -> None:
        if isinstance(value, bool) or value is None:
            return
        file = self.file.name
        if isinstance(value, int | float):
            if abs(value) < 1e300:  # leaves out nan and infinity too
                self.found.append(Leaf(float(value), file, pointer, place, settings, " ".join(words)))
        elif isinstance(value, str) and (number := _number_in(value)):
            text = " ".join(words)
            self.found.append(Leaf(number.value, file, pointer, place, settings, text))
            if number.spread:
                mark = (("spread", "yes"),)
                self.found.append(
                    Leaf(number.spread.value, file, f"{pointer}±", (*place, *mark), (*settings, *mark), text)
                )

    def _summarise(
        self,
        records: list[dict[str, Scalar]],
        depth: int,
        pointer: str,
        place: Pairs,
        settings: Pairs,
        words: tuple[str, ...],
    ) -> None:
        """Averages of a long log: over all rows, and for each group of rows that share their settings."""
        few = [{k: v for k, v in record.items() if isinstance(v, str)} for record in records]
        kept = {k for k in few[0] if len({r.get(k) for r in few}) <= min(50, len(records) // 20)}
        described = identify(
            [{k: v for k, v in r.items() if k in kept} for r in few], enough=len(records) // 20
        )
        columns: dict[str, list[float]] = {
            name: [float(v) if isinstance(v := r.get(name), int | float) else math.nan for r in records]
            for name in dict.fromkeys(k for r in records[:50] for k in r)
            if any(isinstance(r.get(name), int | float) for r in records[:50])
        }
        everything: list[Pairs] = [()] * len(records)
        groupings = [everything, described] if any(described) else [everything]
        for grouping in groupings:
            members: dict[Pairs, list[int]] = defaultdict(list)
            for i, pairs in enumerate(grouping):
                members[pairs].append(i)
            for pairs, rows in members.items():
                for name, column in columns.items():
                    step = ((f"{depth + 1}.0", name),)
                    self._summary(
                        [column[i] for i in rows if not math.isnan(column[i])],
                        f"{pointer}/*/{name}",
                        (*place, *pairs, *step),
                        (*settings, *pairs, *step),
                        words,
                    )
                counted = (*settings, *pairs)
                self.found.append(
                    Leaf(
                        len(rows),
                        self.file.name,
                        f"{pointer}/*",
                        counted,
                        counted,
                        " ".join(words),
                        "count",
                        len(rows),
                    )
                )

    def _summary(
        self, values: Sequence[float], pointer: str, place: Pairs, settings: Pairs, words: tuple[str, ...]
    ) -> None:
        if not values:
            return
        array = np.asarray(values)
        for how, value in summaries(array).items():
            if abs(value) < 1e300:
                self.found.append(
                    Leaf(value, self.file.name, pointer, place, settings, " ".join(words), how, len(values))
                )


def summaries(values: np.ndarray[Any, np.dtype[np.float64]]) -> dict[str, float]:
    """The ways a paper usually condenses several runs into one number."""
    spread = float(values.std(ddof=1)) if len(values) > 1 else math.nan
    return {
        "mean": float(values.mean()),
        "median": float(np.median(values)),
        "max": float(values.max()),
        "min": float(values.min()),
        "last": float(values[-1]),
        "std": spread,
        "std0": float(values.std()),
        "sem": spread / math.sqrt(len(values)),
    }


def _number_in(text: str) -> Any:
    """The number a piece of text consists of, such as "84.3 ± 0.2" or "1,234"."""
    if len(text) > 40 or not any(ch.isdigit() for ch in text):
        return None
    numbers = read_numbers(text)
    if len(numbers) != 1:
        return None
    number = numbers[0]
    end = number.spread.end if number.spread else number.interval[1].end if number.interval else number.end
    rest = text[: number.start] + text[end:]
    return None if any(ch.isalnum() for ch in rest) else number


def _is_count(names: list[str]) -> bool:
    """Are the keys just 0, 1, 2, ... or 1, 2, 3, ...?"""
    return (
        len(names) > 1
        and all(n.isdigit() for n in names)
        and [int(n) for n in names] == list(range(int(names[0]), int(names[0]) + len(names)))
    )


__all__ = ["REPEATS", "Leaf", "Results", "read_results", "summaries"]
