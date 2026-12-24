"""Score the linker on labelled papers, as they are and with planted mistakes, beside the baselines.

uv run python -m bench.score bench/real/dev/*.toml [--rounds N] [--json FILE]
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from bench.baselines import alone, labelled
from bench.labels import Paper, Place, is_source, load
from bench.plant import plant
from bench.tryout import judge
from tabletrace.link.align import link_table, numbers_in
from tabletrace.link.confidence import verdict


def score(path: Path, rounds: int, baselines: bool = True) -> Counter[str]:
    paper = load(path)
    count: Counter[str] = Counter(papers=1, labelled=len(paper.expected))
    rng = random.Random(path.stem)
    methods = {"alone": alone, "labelled": labelled} if baselines else {}
    for table in paper.tables:
        links = link_table(table, paper.indexes)
        judged = [((table.name, x.row, x.col, x.part), x, verdict(x)) for x in links]
        for place, link, said in judged:
            if said == "supported":
                count[f"linked {judge(paper, place, link)}"] += 1
            elif said == "contradicted":
                count["accused"] += 1  # the labels hold, so every accusation is false
            elif said == "unsure" and place in paper.expected:
                count["unsure labelled"] += 1
        for name, method in methods.items():
            for (row, (col, part)), (entry, error) in method(table, paper.indexes[0]).items():
                place = (table.name, row, col, part)
                count[f"{name} accused"] += error
                if entry is not None and not error and place in paper.expected:
                    count[f"{name} right"] += _same(paper, place, paper.indexes[0].leaves[entry].value)
                    count[f"{name} linked"] += 1
        known = [
            (row, (col, part))
            for row, (col, part) in numbers_in(table)
            if (table.name, row, col, part) in paper.expected and part[-1:] != "±"
        ]
        for _ in range(rounds if known else 0):
            damaged, mistakes = plant(table, known, rng)
            found = {(x.row, (x.col, x.part)): x for x in link_table(damaged, paper.indexes)}
            rows = {(place[0], x.agrees) for place, x in found.items() if verdict(x) == "supported"}
            others = {n: m(damaged, paper.indexes[0], mistakes) for n, m in methods.items()}
            for spot, kind in mistakes.items():
                caught = spot in found and verdict(found[spot]) == "contradicted"
                count["planted"] += 1
                count["caught"] += caught
                count[f"planted {kind}"] += 1
                count[f"caught {kind}"] += caught
                if sum(1 for p in found if p[0] == spot[0] and p != spot and (p[0], True) in rows) >= 2:
                    count["planted in linked rows"] += 1
                    count["caught in linked rows"] += caught
                for name, answers in others.items():
                    count[f"{name} caught"] += spot in answers and answers[spot][1]
            count["planted accused"] += sum(
                verdict(x) == "contradicted" and spot not in mistakes for spot, x in found.items()
            )
            count["planted tables"] += 1
    return count


def _same(paper: Paper, place: Place, value: float) -> bool:
    return any(is_source(x, paper.expected[place]) and x.value == value for x in paper.results.leaves)


def report(total: Counter[str]) -> str:
    def share(part: float, whole: float) -> str:
        return f"{part / whole:6.1%} ({part:.0f} of {whole:.0f})" if whole else "   n/a"

    in_rows = share(total["caught in linked rows"], total["planted in linked rows"])
    right = total["linked right"] + total["linked copy"]
    wrong = total["linked wrong"] + total["linked extra"]
    lines = [
        f"{total['papers']} papers, {total['labelled']} numbers with a known source",
        f"links that are right        {share(right, right + wrong)}",
        f"  of these, a verbatim copy {share(total['linked copy'], right)}",
        f"numbers linked by itself    {share(right, total['labelled'])}",
        f"false accusations per paper {total['accused'] / max(total['papers'], 1):.2f}",
        f"planted mistakes caught     {share(total['caught'], total['planted'])}",
        f"  in linked rows            {in_rows}",
        *(
            f"  {kind:<25} {share(total[f'caught {kind}'], total[f'planted {kind}'])}"
            for kind in ("typo", "neighbour", "swap", "drift")
        ),
        f"false accusations, planted  {share(total['planted accused'], total['planted tables'])} per table",
    ]
    for name in ("alone", "labelled") if total["alone linked"] else ():
        lines.append(
            f"baseline {name}: right {share(total[f'{name} right'], total[f'{name} linked'])},"
            f" caught {share(total[f'{name} caught'], total['planted'])},"
            f" false accusations per paper {total[f'{name} accused'] / max(total['papers'], 1):.1f}"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path, nargs="+")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--baselines", action="store_true", help="score them as well, which is slow")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    with ProcessPoolExecutor(4) as pool:
        work = partial(score, rounds=args.rounds, baselines=args.baselines)
        counts = list(pool.map(work, args.labels))
    for path, count in zip(args.labels, counts, strict=True):
        print(
            f"{path.stem:<18} linked {count['linked right'] + count['linked copy']}/{count['labelled']}"
            f" wrong {count['linked wrong'] + count['linked extra']} accused {count['accused']}"
            f" caught {count['caught']}/{count['planted']} accused after planting {count['planted accused']}"
        )
    total: Counter[str] = sum(counts, Counter())
    print("\n" + report(total))
    if args.json:
        args.json.write_text(json.dumps(total, indent=1, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
