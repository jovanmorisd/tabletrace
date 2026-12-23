"""Run the linker on labelled papers and compare: `uv run python -m bench.tryout LABELS.toml ... [-v]`."""

from __future__ import annotations

import argparse
import time
from math import isclose
from pathlib import Path

from bench.labels import Paper, Place, is_source, load
from researchos.link.align import Link, link_table


def link_paper(paper: Paper) -> dict[Place, Link]:
    return {
        (link.table, link.row, link.col, link.part): link
        for table in paper.tables
        for link in link_table(table, paper.indexes)
    }


def judge(paper: Paper, place: Place, link: Link) -> str:
    """right: the labelled source. copy: another place that stores the very same value. wrong: neither."""
    source = paper.expected.get(place)
    if source is None:
        return "extra"
    if is_source(link.leaf, source):
        return "right"
    values = [x.value for x in paper.results.leaves if is_source(x, source)]
    return "copy" if any(isclose(link.leaf.value, v, rel_tol=2e-6) for v in values) else "wrong"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path, nargs="+")
    parser.add_argument("-v", action="store_true")
    parser.add_argument("--bits", type=float, default=4.0)
    args = parser.parse_args()
    for path in args.labels:
        paper = load(path)
        start = time.perf_counter()
        links = link_paper(paper)
        seconds = time.perf_counter() - start
        count: dict[str, int] = {}
        for place, link in links.items():
            verdict = judge(paper, place, link)
            if not link.agrees:
                verdict = f"mismatch-{verdict}"
            elif link.support < args.bits:
                verdict = f"unsure-{verdict}"
            count[verdict] = count.get(verdict, 0) + 1
            if args.v and verdict not in ("right", "copy"):
                print(
                    f"  {verdict} {place} {link.printed.text} <- {link.leaf.file[-40:]}{link.leaf.pointer}"
                    f" {link.leaf.how}={link.leaf.value:g} x{link.scale:g}"
                    f" [{link.support:.0f}/{link.others:.0f}/{link.block:.0f}]"
                )
        labelled = sum(p in links for p in paper.expected)
        print(f"{path.stem}: {count} | {labelled} of {len(paper.expected)} labelled, {seconds:.1f}s")
        if args.v:
            lost = [p for p in paper.expected if p not in links]
            print("  lost:", lost[:14])


if __name__ == "__main__":
    main()
