"""A table is linked as a whole: rows and columns are the settings of an experiment."""

import json
import random
from pathlib import Path

import pytest

from researchos.ingest.latex import read_tables
from researchos.ingest.results import read_results
from researchos.link.addresses import SYSTEMS, Index
from researchos.link.align import Link, link_table
from researchos.link.confidence import verdicts
from researchos.link.words import similarity

METHODS = ("resnet", "vit", "mixer", "convnext", "swin")
DATASETS = ("cifar10", "cifar100", "svhn", "food101")


def runs(seeds: int = 0) -> dict[str, dict[str, object]]:
    rng = random.Random(7)
    size = seeds or 1
    scores = {
        m: {d: [round(rng.uniform(0.5, 0.99), 5) for _ in range(size)] for d in DATASETS} for m in METHODS
    }
    return {
        m: {d: {"acc": {f"seed{i}": x for i, x in enumerate(s)} if seeds else s[0]} for d, s in row.items()}
        for m, row in scores.items()
    }


def printed(value: float) -> str:
    return f"{100 * value:.1f}"


def link(tmp_path: Path, stored: object, rows: list[list[str]]) -> list[Link]:
    (tmp_path / "results.json").write_text(json.dumps(stored), encoding="utf-8")
    body = " \\\\\n".join(" & ".join(row) for row in rows)
    [table] = read_tables(
        f"\\begin{{table}}\\begin{{tabular}}{{{'l' * len(rows[0])}}}\n{body}\n\\end{{tabular}}\\end{{table}}"
    )
    leaves = read_results(tmp_path).leaves
    return link_table(table, [Index(leaves, system) for system in SYSTEMS])


def grid(stored: dict[str, dict[str, object]]) -> list[list[str]]:
    cells = [[m, *(printed(stored[m][d]["acc"]) for d in DATASETS)] for m in METHODS]  # type: ignore[index]
    return [["Method", *DATASETS], *cells]


@pytest.mark.parametrize("turned", [False, True])
def test_every_number_finds_its_run_in_either_direction(tmp_path: Path, turned: bool) -> None:
    rows = grid(runs())
    links = link(tmp_path, runs(), [list(r) for r in zip(*rows, strict=True)] if turned else rows)
    found = {(x.row, x.col): x.leaf.pointer for x in verdicts(links)["supported"]}
    assert len(found) == len(METHODS) * len(DATASETS)
    for (row, col), pointer in found.items():
        method, dataset = (col, row) if turned else (row, col)
        assert pointer == f"/{METHODS[method - 1]}/{DATASETS[dataset - 1]}/acc"
    assert {x.scale for x in links} == {100.0}


def test_the_mean_over_seeds_is_found(tmp_path: Path) -> None:
    stored = runs(seeds=3)
    means = {m: {d: sum(x["acc"].values()) / 3 for d, x in r.items()} for m, r in stored.items()}  # type: ignore[attr-defined,index]
    rows = [["Method", *DATASETS], *([m, *(printed(means[m][d]) for d in DATASETS)] for m in METHODS)]
    supported = verdicts(link(tmp_path, stored, rows))["supported"]
    assert len(supported) == 20
    assert {x.leaf.how for x in supported} == {"mean"}


@pytest.mark.parametrize("wrong", ["12.3", "71.7"])
def test_a_wrong_number_is_contradicted_and_nothing_else_is(tmp_path: Path, wrong: str) -> None:
    rows = grid(runs())
    rows[2][3] = wrong
    [bad] = verdicts(link(tmp_path, runs(), rows))["contradicted"]
    assert (bad.row, bad.col, bad.leaf.pointer) == (2, 3, "/vit/svhn/acc")


def test_two_swapped_numbers_are_both_contradicted(tmp_path: Path) -> None:
    rows = grid(runs())
    rows[3][1], rows[3][2] = rows[3][2], rows[3][1]
    bad = verdicts(link(tmp_path, runs(), rows))["contradicted"]
    assert {(x.row, x.col) for x in bad} == {(3, 1), (3, 2)}


def test_a_number_cut_off_instead_of_rounded_is_no_error(tmp_path: Path) -> None:
    stored = runs()
    stored["vit"]["svhn"] = {"acc": 0.71789}
    rows = grid(stored)
    rows[2][3] = "71.7"
    said = verdicts(link(tmp_path, stored, rows))
    assert [(x.row, x.col) for x in said["rounding"]] == [(2, 3)]
    assert not said["contradicted"]


def test_unrelated_numbers_are_left_alone(tmp_path: Path) -> None:
    rng = random.Random(3)
    rows = [["Method", *DATASETS], *([m, *(f"{rng.uniform(50, 99):.1f}" for _ in DATASETS)] for m in METHODS)]
    said = verdicts(link(tmp_path, runs(), rows))
    assert not said["contradicted"]
    assert len(said["supported"]) <= 1


def test_labels_are_compared_by_their_words() -> None:
    assert similarity(("CIFAR-100",), ("cifar100",)) > similarity(("CIFAR-100",), ("cifar10",))
    assert similarity(("Ours",), ("resnet",)) == 0
