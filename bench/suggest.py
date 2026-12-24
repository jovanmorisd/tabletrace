"""Help a person write labels: which files hold the numbers of a table, and where.

It looks each number up on its own and knows nothing about the linker, so labels stay independent of it.

uv run python -m bench.suggest PAPER.tex RESULTS [--only TABLE] [--file TEXT] [--files N]
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from tabletrace.ingest.latex import read_paper
from tabletrace.ingest.results import Leaf, read_results

SCALES = (1.0, 100.0, 0.01, 1000.0, 0.001)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--only", default="")
    parser.add_argument("--file", default="", help="only look in files whose name contains this")
    parser.add_argument("--files", type=int, default=2)
    parser.add_argument("--wide", type=int, default=150)
    args = parser.parse_args()
    leaves = [x for x in read_results(args.results).leaves if args.file in x.file]
    values = np.array([x.value for x in leaves])
    for table in read_paper(args.paper):
        if args.only not in table.name:
            continue
        hits: dict[tuple[int, int, str], list[Leaf]] = defaultdict(list)
        for cell, number in ((x, n) for x in table.body() for n in x.numbers if n.value):
            if len(number.text.strip("-+0.")) < 2:
                continue
            slack = number.half_unit * (1 + 1e-6)
            near = np.any([np.abs(values * scale - number.value) <= slack for scale in SCALES], axis=0)
            hits[cell.row, cell.col, number.text] = [leaves[i] for i in np.flatnonzero(near)]
        found = Counter(file for xs in hits.values() for file in {x.file for x in xs})
        some = sum(map(bool, hits.values()))
        print(f"\n[{table.name}] {table.height}x{table.width}: {some} of {len(hits)} numbers found")
        for file, count in found.most_common(args.files):
            print(f"  {count} in {file}")
            for (r, c, text), xs in sorted(hits.items()):
                where = [
                    f"{x.pointer}{' ' + x.how if x.how else ''}={x.value:g}" for x in xs if x.file == file
                ]
                if where:
                    label = f"{' '.join(table.row_label(r))[-22:]} / {' '.join(table.col_label(c))[-18:]}"
                    print(f"    {r},{c} {label}: {text} <- {'; '.join(where[:2])}"[: args.wide])


if __name__ == "__main__":
    main()
