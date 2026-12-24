"""Hand-written labels: which stored number each table cell came from.

A label file gives a pattern per block of a table, filled in with a word per row and per column. Cells
that no pattern covers are labelled as having no source in the project. Check labels against the data:

uv run python -m bench.labels bench/real/dev/*.toml
"""

from __future__ import annotations

import argparse
import os
import pickle
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import blake2b
from pathlib import Path
from typing import Any

from bench.projects import CACHE, folder
from tabletrace.extract.numbers import PrintedNumber
from tabletrace.ingest.latex import read_paper
from tabletrace.ingest.results import Leaf, Results, read_results
from tabletrace.link.addresses import SYSTEMS, Index
from tabletrace.link.align import numbers_in
from tabletrace.model import Table

SOURCE = Path(__file__).parents[1] / "src/tabletrace"
SCALES = (1.0, 100.0, 0.01, 1000.0, 0.001, 1e-6)

Place = tuple[str, int, int, str]  # table, row, column, and which number: "" first, "1" second, "±" spread


@dataclass(slots=True)
class Paper:
    name: str
    tables: list[Table]
    results: Results
    indexes: list[Index]
    expected: dict[Place, str]  # file#pointer, where the file may contain *


def _stored(root: Path) -> tuple[Results, list[Index]]:
    """A project's numbers, kept on disk until the code that reads them changes."""
    code = [
        *(SOURCE / "ingest").glob("*.py"),
        *(SOURCE / "extract").glob("*.py"),
        SOURCE / "link/addresses.py",
    ]
    version = blake2b(b"".join(f.read_bytes() for f in sorted(code)), digest_size=6).hexdigest()
    cached = CACHE.parent / "indexes" / f"{root.name}.{version}.pickle"
    if not cached.exists():
        results = read_results(root)
        indexes = [Index(results.leaves, system) for system in SYSTEMS]
        cached.parent.mkdir(exist_ok=True)
        part = cached.with_suffix(f".{os.getpid()}")
        part.write_bytes(pickle.dumps((results, indexes)))
        try:
            part.replace(cached)
        except PermissionError:  # another process is reading the same file, which it wrote first
            part.unlink()
    found: tuple[Results, list[Index]] = pickle.loads(cached.read_bytes())  # our own file, in our own cache
    return found


def fill(links: list[dict[str, Any]]) -> dict[Place, str]:
    """The source of every cell that the patterns cover."""
    expected: dict[Place, str] = {}
    for link in links:
        filled: list[tuple[str, str, dict[str, Any]]] = [
            (r, c, {"row": row, "col": col})
            for r, row in link.get("rows", {}).items()
            for c, col in link.get("cols", {}).items()
        ]
        for key, word in link.get("cells", {}).items():
            r, _, c = key.partition(",")
            filled.append((r, c, {"cell": word}))
        for r, c, words in filled:
            column, _, part = c.replace("±", ".±").partition(".")
            place = (link["table"], int(r), int(column), part.replace(".", ""))
            if place in expected:
                raise ValueError(f"{place} is labelled twice")
            expected[place] = link["source"].format(**words).rstrip("/")
    return expected


def numbers_of(tables: list[Table]) -> dict[Place, PrintedNumber]:
    return {(t.name, r, c, part): number for t in tables for (r, (c, part)), number in numbers_in(t).items()}


def load(path: Path) -> Paper:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    root = folder(data["project"])
    tables = read_paper(root / data["paper"])
    printed = numbers_of(tables)
    # Blocks may cover a dash or a word, which is no number to link.
    expected = {place: source for place, source in fill(data.get("link", [])).items() if place in printed}
    return Paper(path.stem, tables, *_stored(root), expected)


def is_source(leaf: Leaf, source: str) -> bool:
    file, _, pointer = source.partition("#")
    return leaf.pointer == pointer and fnmatchcase(leaf.file, file)


def check(paper: Paper) -> tuple[int, list[str]]:
    """The number of labels that hold, and a line about each one that does not."""
    problems: list[str] = []
    by_pointer: dict[str, list[Leaf]] = {}
    for leaf in paper.results.leaves:
        by_pointer.setdefault(leaf.pointer, []).append(leaf)
    printed = numbers_of(paper.tables)
    good = 0
    for place, source in paper.expected.items():
        number = printed[place]
        leaves = [x for x in by_pointer.get(source.partition("#")[2], []) if is_source(x, source)]
        if not leaves:
            problems.append(f"{place} {number.text}: no such number, {source}")
        elif not any(number.accepts(x.value, scale) for x in leaves for scale in SCALES):
            problems.append(f"{place} {number.text}: stored as {[x.value for x in leaves]}, {source}")
        else:
            good += 1
    return good, problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path, nargs="+")
    for path in parser.parse_args().labels:
        good, problems = check(load(path))
        print(f"{path.stem}: {good} labels hold, {len(problems)} do not")
        print("".join(f"  {line}\n" for line in problems), end="")


if __name__ == "__main__":
    main()
