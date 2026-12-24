"""Plant mistakes in the LaTeX of a paper itself, so that another tool can be given the same task.

uv run python -m bench.damage LABELS.toml ... --to FOLDER

Writes FOLDER/<paper>/ with the project's text files and a damaged paper, and FOLDER/<paper>.json with
the answers. The original history and other LaTeX files are left out, since they hold the right numbers.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import tomllib
from pathlib import Path

from bench.labels import load
from bench.plant import plant
from bench.projects import folder
from tabletrace.link.align import numbers_in

LEFT_OUT = shutil.ignore_patterns(
    ".git", ".fetched", ".claude", "CLAUDE.md", "AGENTS.md", "*.tex", "*.ltx", "*.pdf"
)


def damage(labels: Path, to: Path) -> int:
    data = tomllib.loads(labels.read_text(encoding="utf-8"))
    root, paper = folder(data["project"]), load(labels)
    rng = random.Random(f"damage {labels.stem}")
    source = (root / data["paper"]).read_text(encoding="utf-8")  # positions count one per line ending
    edits: dict[int, tuple[int, str]] = {}
    answers = []
    for table in paper.tables:
        numbers = numbers_in(table)
        known = [
            (row, (col, part))
            for row, (col, part) in numbers
            if (table.name, row, col, part) in paper.expected and part[-1:] != "±"
        ]
        if not known or table.span.file != Path(data["paper"]).name:
            continue
        damaged, mistakes = plant(table, known, rng)
        new = numbers_in(damaged)
        for spot, kind in mistakes.items():
            cell = table.cell(spot[0], spot[1][0])
            assert cell
            start, end = cell.span.start, cell.span.end
            before, after = numbers[spot].text.strip("%×+- "), new[spot].text.strip("%×+- ")
            if source[start:end].count(before) != 1 or start in edits:
                continue  # the number is written in a way that a plain replacement would spoil
            at = source.index(before, start, end)
            edits[at] = (at + len(before), after)
            answers.append(
                {"table": table.name, "row": spot[0], "col": spot[1][0], "part": spot[1][1], "kind": kind}
                | {"right": before, "wrong": after}
            )
    for at in sorted(edits, reverse=True):
        end, text = edits[at]
        source = source[:at] + text + source[end:]
    target = to / labels.stem
    shutil.copytree(root, target, ignore=LEFT_OUT)
    out = target / data["paper"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(source, encoding="utf-8", newline="\n")
    (to / f"{labels.stem}.json").write_text(json.dumps(answers, indent=1), encoding="utf-8")
    return len(answers)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path, nargs="+")
    parser.add_argument("--to", type=Path, required=True)
    args = parser.parse_args()
    for labels in args.labels:
        print(labels.stem, damage(labels, args.to), "mistakes")


if __name__ == "__main__":
    main()
