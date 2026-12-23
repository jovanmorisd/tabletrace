"""A results folder is read as one tree, and every number in it gets an address."""

import json
from pathlib import Path

import pytest

from researchos.ingest.results import Leaf, read_results


def write(root: Path, files: dict[str, object]) -> Path:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return root


def leaf(leaves: list[Leaf], pointer: str, file: str | None = None) -> Leaf:
    [found] = [x for x in leaves if x.pointer == pointer and file in (None, x.file)]
    return found


def test_nested_json_gives_one_leaf_per_number(tmp_path: Path) -> None:
    results = read_results(write(tmp_path, {"r.json": {"cifar10": {"ours": {"acc": 0.9, "note": "x"}}}}))
    [only] = results.leaves
    assert (only.value, only.file, only.pointer) == (0.9, "r.json", "/cifar10/ours/acc")
    assert only.place == (("file.0", "r"), ("0.0", "cifar10"), ("1.0", "ours"), ("2.0", "acc"))


def test_records_are_told_apart_by_their_settings(tmp_path: Path) -> None:
    rows = [
        {"model": m, "dataset": d, "seed": s, "acc": 0.5 + s / 100}
        for m in ("vit", "cnn") for d in ("a", "b") for s in (0, 1, 2)
    ]  # fmt: skip
    results = read_results(write(tmp_path, {"r.json": rows}))
    found = leaf(results.leaves, "/4/acc")
    assert dict(found.settings) == {"file.0": "r", "model": "vit", "dataset": "b", "seed": "1", "1.0": "acc"}


def test_csv_reads_the_same_as_a_list_of_records(tmp_path: Path) -> None:
    rows = [{"model": "vit", "acc": 0.91}, {"model": "cnn", "acc": 0.85}]
    text = "model,acc\nvit,0.91\ncnn,0.85\n"
    files = {
        "a/r.json": rows,
        "b/r.csv": text,
        "c/r.tsv": text.replace(",", "\t"),
        "d/r.csv": text.replace(",", ";"),
    }
    files["e/r.jsonl"] = "\n".join(json.dumps(row) for row in rows)
    leaves = read_results(write(tmp_path, files)).leaves
    seen = {(x.file.split("/")[0], x.pointer, x.value, x.settings[2:]) for x in leaves}
    for folder in "abcde":
        assert (folder, "/1/acc", 0.85, (("model", "cnn"), ("1.0", "acc"))) in seen


def test_measured_values_are_not_used_as_settings(tmp_path: Path) -> None:
    rows = [{"c": c, "k": k, "false": 30 * (k <= c)} for c in (1, 2, 3) for k in (2, 3, 4)]
    leaves = read_results(write(tmp_path, {"r.json": rows})).leaves
    assert dict(leaf(leaves, "/5/false").settings) == {"file.0": "r", "c": "2", "k": "4", "1.0": "false"}


def test_run_ids_are_ignored_when_settings_tell_runs_apart(tmp_path: Path) -> None:
    rows = "id,model,dataset,acc\n" + "\n".join(
        f"run_{i},{m},{d},0.{i}1"
        for i, (m, d) in enumerate([("vit", "a"), ("vit", "b"), ("cnn", "a"), ("cnn", "b")])
    )
    leaves = read_results(write(tmp_path, {"r.csv": rows})).leaves
    assert dict(leaf(leaves, "/2/acc").settings) == {
        "file.0": "r",
        "model": "cnn",
        "dataset": "a",
        "1.0": "acc",
    }


def test_one_file_per_run(tmp_path: Path) -> None:
    files = {
        f"runs/{m}_{d}/seed{s}/metrics.json": {"acc": 0.5}
        for m in ("vit", "cnn")
        for d in "ab"
        for s in (0, 1)
    }
    leaves = read_results(write(tmp_path, dict(files))).leaves
    found = leaf(leaves, "/acc", "runs/cnn_b/seed1/metrics.json")
    assert found.place[:5] == (
        ("folder0.0", "runs"), ("folder1.0", "cnn"), ("folder1.1", "b"), ("seed", "1"), ("file.0", "metrics"),
    )  # fmt: skip


def test_files_are_told_apart_by_the_settings_inside_them(tmp_path: Path) -> None:
    grid = [("vit", "a"), ("vit", "b"), ("cnn", "a"), ("cnn", "b")]
    files = {f"run{i}.json": {"config": {"model": m, "data": d}, "acc": 0.5} for i, (m, d) in enumerate(grid)}
    leaves = read_results(write(tmp_path, dict(files))).leaves
    assert dict(leaf(leaves, "/acc", "run2.json").settings) == {"model": "cnn", "data": "a", "0.0": "acc"}


def test_text_beside_a_number_is_kept_for_matching_labels(tmp_path: Path) -> None:
    data = {"m1": {"name": "M1 Mini", "wall": {"ms": 3.5}}}
    [only] = read_results(write(tmp_path, {"r.json": data})).leaves
    assert "M1 Mini" in only.words


def test_numbers_written_as_text_are_read(tmp_path: Path) -> None:
    leaves = read_results(write(tmp_path, {"r.csv": 'model,acc\nvit,84.3 ± 0.2\ncnn,"1,234"\n'})).leaves
    assert [(x.pointer, x.value) for x in leaves] == [("/0/acc", 84.3), ("/0/acc±", 0.2), ("/1/acc", 1234.0)]


@pytest.mark.parametrize("content", ["{", "[" * 100_000, "NaN", "", "\x00\x01", '{"a": 1e999}', '{"a": NaN}'])
def test_broken_files_are_reported_not_fatal(tmp_path: Path, content: str) -> None:
    results = read_results(write(tmp_path, {"bad.json": content, "good.json": {"acc": 1.5}}))
    assert [x.value for x in results.leaves] == [1.5]


def test_what_was_skipped_is_reported(tmp_path: Path) -> None:
    results = read_results(
        write(tmp_path, {"bad.json": "{", "package-lock.json": {"a": 1}, "ok.json": {"a": 1}})
    )
    assert [x.file for x in results.leaves] == ["ok.json"]
    assert list(results.skipped) == ["bad.json"]


def test_links_out_of_the_folder_are_not_followed(tmp_path: Path) -> None:
    write(tmp_path, {"secret/r.json": {"key": 42}, "project/ok.json": {"acc": 1}})
    try:
        (tmp_path / "project/link.json").symlink_to(tmp_path / "secret/r.json")
        (tmp_path / "project/folder").symlink_to(tmp_path / "secret", target_is_directory=True)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    assert [x.value for x in read_results(tmp_path / "project").leaves] == [1]


def test_long_logs_are_summarised(tmp_path: Path) -> None:
    lines = [json.dumps({"model": m, "correct": i % 4 != 0}) for m in ("vit", "cnn") for i in range(4000)]
    leaves = read_results(write(tmp_path, {"predictions.jsonl": "\n".join(lines)})).leaves
    means = [x for x in leaves if x.how == "mean" and "model" in dict(x.settings)]
    assert [(dict(x.settings)["model"], x.value, x.rows) for x in means] == [
        ("vit", 0.75, 4000),
        ("cnn", 0.75, 4000),
    ]
    assert len(leaves) < 50
