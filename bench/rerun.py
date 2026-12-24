"""Do stored links notice what a rerun changed? See docs/plans/2026-12-24-rerun-test.md.

uv run python -m bench.rerun prepare LABELS.toml ... --to FOLDER   make drafts and simulated reruns
uv run python -m bench.rerun links LABELS.toml ... --to FOLDER     check FOLDER/links/<paper>.toml
uv run python -m bench.rerun score LABELS.toml ... --to FOLDER     compare everything on the reruns

Answers of the other contestants: FOLDER/answers/<way>/<rerun>/<paper>.json, a list of cells.
The truth is computed when it is needed, and is never written to FOLDER, where the agents work.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import random
import shutil
import time
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench.damage import LEFT_OUT, damage
from bench.labels import SCALES, Paper, Place, fill, is_source, load, numbers_of
from bench.projects import CACHE, folder
from tabletrace.extract.numbers import PrintedNumber
from tabletrace.ingest.latex import read_paper
from tabletrace.ingest.results import Leaf, read_results
from tabletrace.model import Table

RERUNS = 3
SECRET = CACHE.parent / "rerun_answers"
Address = tuple[str, str]  # file, pointer
Spot = tuple[str, int, int]  # table, row, column


@dataclass(frozen=True, slots=True)
class Stored:
    file: str
    pointer: str
    scale: float


# ---------------------------------------------------------------- simulated reruns


def _decimals(value: float) -> int:
    text = repr(value)
    return len(text.partition(".")[2]) if "e" not in text and "." in text else 12


def _is_long(value: float) -> bool:
    return len(repr(value).replace(".", "").replace("-", "").strip("0")) >= 4


def _is_copy(leaf: Leaf, pointer: str, value: float) -> bool:
    """Does this leaf hold the same result, perhaps rounded or as a percentage?"""
    if leaf.value == value and leaf.pointer.rpartition("/")[2] == pointer.rpartition("/")[2]:
        return True
    return _is_long(leaf.value) and any(
        leaf.value == round(value * scale, _decimals(leaf.value)) for scale in (1, 100, 0.01)
    )


def changes(paper: Paper, seed: str) -> dict[Address, float]:
    """New values for a few stored results and their copies, at least four cells' worth if possible."""
    rng = random.Random(seed)
    leaves = [x for x in paper.results.leaves if not x.how and isinstance(x.value, float)]
    groups: dict[Address, dict[str, Leaf]] = defaultdict(dict)
    for source in paper.expected.values():
        for leaf in leaves:
            if is_source(leaf, source) and leaf.value != int(leaf.value):
                groups[leaf.file, leaf.pointer.rpartition("/")[0]][leaf.pointer] = leaf
    new: dict[Address, float] = {}
    for group in rng.sample(sorted(groups), len(groups)):
        for pointer, leaf in sorted(groups[group].items()):
            if (leaf.file, pointer) in new:
                continue
            size = math.exp(rng.uniform(math.log(0.002), math.log(0.06)))
            value = leaf.value * (1 + rng.choice((-1, 1)) * size)
            for other in leaves:
                if other is leaf or _is_copy(other, pointer, leaf.value):
                    scale = other.value / leaf.value
                    scale = min((1, 100, 0.01), key=lambda s: abs(math.log(abs(scale) / s)))
                    new[other.file, other.pointer] = round(value * scale, _decimals(other.value))
        if len(stale(paper, new)) >= 4:
            break
    return new


def stale(paper: Paper, new: dict[Address, float]) -> set[Spot]:
    """Labelled cells whose printed number no longer matches its source."""
    printed = numbers_of(paper.tables)
    found = set()
    by_pointer: dict[str, list[Leaf]] = defaultdict(list)
    for leaf in paper.results.leaves:
        by_pointer[leaf.pointer].append(leaf)
    for place, source in paper.expected.items():
        number = printed[place]
        held = [
            (leaf, scale)
            for leaf in by_pointer[source.partition("#")[2]]
            if is_source(leaf, source)
            for scale in SCALES
            if number.accepts(leaf.value, scale)
        ]
        if held and not any(number.accepts(new.get((x.file, x.pointer), x.value), s) for x, s in held):
            found.add(place[:3])
    return found


def _write(root: Path, new: dict[Address, float]) -> None:
    files: dict[str, dict[str, float]] = defaultdict(dict)
    for (file, pointer), value in new.items():
        files[file][pointer] = value
    for name, edits in files.items():
        path = root / name
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix == ".json":
            data: Any = json.loads(text)
            for pointer, value in edits.items():
                *parents, last = (p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/"))
                at = data
                for key in parents:
                    at = at[int(key)] if isinstance(at, list) else at[key]
                at[int(last) if isinstance(at, list) else last] = value
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        elif path.suffix == ".csv":
            rows = [row for row in csv.reader(io.StringIO(text)) if any(cell.strip() for cell in row)]
            for pointer, value in edits.items():
                _, row, column = pointer.split("/")
                rows[int(row) + 1][[c.strip() for c in rows[0]].index(column)] = repr(value)
            with path.open("w", encoding="utf-8", newline="") as out:
                csv.writer(out, lineterminator="\n").writerows(rows)
        else:
            raise ValueError(f"cannot change {name}")


def listing(tables: list[Table]) -> str:
    """The tables with the numbers of their rows and columns, so that answers can name a cell."""
    lines = []
    for table in tables:
        lines.append(f"## {table.name}  {table.caption}")
        for r in range(table.height):
            cells = [table.cell(r, c) for c in range(table.width)]
            lines.append(f"row {r}: " + " | ".join(f"{c}={x.text if x else ''}" for c, x in enumerate(cells)))
        lines.append("")
    return "\n".join(lines)


def prepare(labels: Path, to: Path) -> None:
    data, paper = tomllib.loads(labels.read_text(encoding="utf-8")), load(labels)
    SECRET.mkdir(parents=True, exist_ok=True)
    planted = damage(labels, to / "draft")
    shutil.move(to / "draft" / f"{labels.stem}.json", SECRET / f"{labels.stem}.json")
    draft = to / "draft" / labels.stem
    (draft / "tables.txt").write_text(listing(read_paper(draft / data["paper"])), encoding="utf-8")
    outside = {t.name for t in paper.tables if t.span.file != Path(data["paper"]).name}
    print(f"{labels.stem}: {planted} mistakes planted, tables in other files: {sorted(outside) or 'none'}")
    for i in range(1, RERUNS + 1):
        new = changes(paper, f"rerun {i} {labels.stem}")
        root = to / f"rerun{i}" / labels.stem
        shutil.copytree(folder(data["project"]), root, ignore=LEFT_OUT)
        shutil.copy(folder(data["project"]) / data["paper"], root / data["paper"])
        _write(root, new)
        (root / "tables.txt").write_text(listing(paper.tables), encoding="utf-8")
        now = {(x.file, x.pointer): x.value for x in read_results(root).leaves}
        before = {(x.file, x.pointer): x.value for x in paper.results.leaves if not x.how}
        assert all(now.get(a) == new.get(a, v) for a, v in before.items()), "something else changed"
        print(f"  rerun {i}: {len(new)} stored values changed, {len(stale(paper, new))} cells stale")


# ---------------------------------------------------------------- stored links


def confirm(
    printed: dict[Place, PrintedNumber], leaves: list[Leaf], proposed: dict[Place, str]
) -> tuple[dict[Place, Stored], list[Place], list[Place]]:
    """The links that hold, the numbers they contradict (also stored), and the links turned down."""
    by_pointer: dict[str, list[Leaf]] = defaultdict(list)
    for leaf in leaves:
        by_pointer[leaf.pointer].append(leaf)
    found: dict[Place, Leaf] = {}
    refused = []
    for place, source in proposed.items():
        if place not in printed:
            continue
        matches = [x for x in by_pointer[source.partition("#")[2]] if is_source(x, source)]
        if matches:
            found[place] = matches[0]
        else:
            refused.append(place)
    fits = {p: {s for s in SCALES if printed[p].accepts(x.value, s)} for p, x in found.items()}
    stored, wrong = {}, []
    for place, leaf in found.items():
        lines = [
            [p for p in found if p != place and p[:2] == place[:2]],
            [p for p in found if p != place and p[0] == place[0] and p[2:] == place[2:]],
        ]
        usual = []  # the units that a row or column uses throughout
        for line in lines:
            scale, agreeing = max(((s, sum(s in fits[p] for p in line)) for s in SCALES), key=lambda x: x[1])
            if agreeing >= 2 and 2 * agreeing > len(line):
                usual.append((agreeing / len(line), scale))
        fitting = [s for _, s in sorted(usual, reverse=True) if s in fits[place]]
        if fitting or (fits[place] and not usual):
            scale = fitting[0] if fitting else max(fits[place])
        elif usual:
            scale = max(usual)[1]
            wrong.append(place)
        else:
            refused.append(place)
            continue
        stored[place] = Stored(leaf.file, leaf.pointer, scale)
    return stored, wrong, refused


def recheck(
    printed: dict[Place, PrintedNumber], leaves: list[Leaf], stored: dict[Place, Stored]
) -> set[Spot]:
    now = {(x.file, x.pointer): x.value for x in leaves}
    return {
        place[:3]
        for place, link in stored.items()
        if (value := now.get((link.file, link.pointer))) is None
        or not printed[place].accepts(value, link.scale)
    }


def links(labels: Path, to: Path) -> dict[Place, Stored]:
    data, paper = tomllib.loads(labels.read_text(encoding="utf-8")), load(labels)
    draft = numbers_of(read_paper(to / "draft" / labels.stem / data["paper"]))
    proposal = tomllib.loads((to / "links" / f"{labels.stem}.toml").read_text(encoding="utf-8"))
    stored, wrong, refused = confirm(draft, paper.results.leaves, fill(proposal.get("link", [])))
    answers = json.loads((SECRET / f"{labels.stem}.json").read_text(encoding="utf-8"))
    planted = {(a["table"], a["row"], a["col"], a["part"]) for a in answers}
    covered = len(paper.expected.keys() & stored.keys())
    extra = [p for p in stored if p not in paper.expected]
    print(
        f"{labels.stem}: {covered}/{len(paper.expected)} labelled numbers linked, {len(extra)} others, "
        f"{len(refused)} turned down; planted mistakes caught {len(planted & set(wrong))}/{len(planted)}, "
        f"other contradictions {sorted(set(wrong) - planted)}"
    )
    return stored


def score(labels: list[Path], to: Path) -> None:
    ways = ["links", *sorted(p.name for p in (to / "answers").glob("*"))]
    total: dict[str, Counter[str]] = defaultdict(Counter)
    for path in labels:
        paper, stored = load(path), links(path, to)
        printed = numbers_of(paper.tables)
        labelled = {place[:3] for place in paper.expected}
        for i in range(1, RERUNS + 1):
            truth = stale(paper, changes(paper, f"rerun {i} {path.stem}"))
            for way in ways:
                answer = to / "answers" / way / f"rerun{i}" / f"{path.stem}.json"
                if way == "links":
                    began = time.perf_counter()
                    said = recheck(printed, read_results(to / f"rerun{i}" / path.stem).leaves, stored)
                    total[way]["ms"] += round(1000 * (time.perf_counter() - began))
                elif answer.exists():
                    cells = json.loads(answer.read_text(encoding="utf-8"))
                    said = {(c["table"], int(c["row"]), int(c["col"])) for c in cells}
                else:
                    continue
                false, other = (said - truth) & labelled, said - truth - labelled
                total[way].update(
                    reruns=1, stale=len(truth), caught=len(said & truth), false=len(false), other=len(other)
                )
                total[way]["perfect"] += truth <= said and not false
                print(
                    f"  rerun {i} {way:8} caught {len(said & truth)}/{len(truth)} "
                    f"missed {sorted(truth - said)} false {sorted(false)} unlabelled {sorted(other)}"
                )
    for way, sums in total.items():
        print(f"{way}: {dict(sums)}, caught {sums['caught'] / max(1, sums['stale']):.1%}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("prepare", "links", "score"))
    parser.add_argument("labels", type=Path, nargs="+")
    parser.add_argument("--to", type=Path, required=True)
    args = parser.parse_args()
    if args.step == "score":
        score(args.labels, args.to)
        return
    for path in args.labels:
        (prepare if args.step == "prepare" else links)(path, args.to)


if __name__ == "__main__":
    main()
