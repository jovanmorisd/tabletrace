"""The whole tool on the sample paper: it must find the planted problems and nothing else."""

import json
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tabletrace.check import CannotCheck, Check, check, find_paper
from tabletrace.cli import main
from tabletrace.report import render

DEMO = Path(__file__).parents[1] / "examples/demo"


@pytest.fixture(scope="module")
def demo() -> Check:
    return check(DEMO / "paper", DEMO / "results")


def problems(found: Check) -> dict[str, tuple[str, str | None]]:
    return {f.printed.text: (f.status, f.stored) for f in found.findings if f.status in ("wrong", "rounding")}


def test_finds_the_planted_problems_and_nothing_else(demo: Check) -> None:
    assert problems(demo) == {
        "83.3": ("wrong", "82.8"),
        "8.2": ("wrong", "8.7"),
        "78.2": ("wrong", "87.2"),
        "94.4": ("rounding", "94.5"),
    }
    # The row copied from another paper has no source. Three of its numbers equal a stored one by accident.
    copied = [(f.printed.text, f.status) for f in demo.findings if f.row == 1 and f.table == 0]
    assert copied == [("93.4", "unsure"), ("79.7", "not found"), ("95.8", "unsure"), ("86.3", "unsure")]
    assert len(demo.findings) == 24 + 15 + 12


def test_explains_a_wrong_average_that_equals_one_run(demo: Check) -> None:
    [finding] = [f for f in demo.findings if f.printed.text == "83.3"]
    assert finding.line == 22
    assert len(finding.runs) == 5
    assert finding.reason == "83.3 is the highest single run."
    assert "mean of 5" in finding.sentence


def test_command_prints_the_place_and_fails(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    report = tmp_path / "out.html"
    assert main(["check", str(DEMO / "paper"), str(DEMO / "results"), "--report", str(report)]) == 1
    printed = capsys.readouterr().out
    assert "main.tex:22" in printed
    assert "3 don't match" in printed
    assert report.read_text(encoding="utf-8").startswith("<!doctype html>")


def test_command_succeeds_when_nothing_is_wrong(tmp_path: Path) -> None:
    shutil.copytree(DEMO, tmp_path / "demo")
    paper = tmp_path / "demo/paper/main.tex"
    text = paper.read_text(encoding="utf-8")
    for wrong, right in (("83.3", "82.8"), ("8.2}", "8.7}"), ("78.2", "87.2")):
        text = text.replace(wrong, right)
    paper.write_text(text, encoding="utf-8")
    done = main(["check", str(paper), str(tmp_path / "demo/results"), "--report", str(tmp_path / "r.html")])
    assert done == 0


def test_unusable_input_is_explained(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    report = tmp_path / "r.html"
    for paper, results in ((empty, DEMO / "results"), (DEMO / "paper", empty), (tmp_path / "no", empty)):
        assert main(["check", str(paper), str(results), "--report", str(report)]) == 2
        assert capsys.readouterr().err.startswith("tabletrace: ")
    assert not report.exists()


def test_a_folder_with_two_papers_asks_which_one(tmp_path: Path) -> None:
    for name in ("a.tex", "b.tex"):
        (tmp_path / name).write_text(
            r"\documentclass{article}\begin{document}\end{document}", encoding="utf-8"
        )
    with pytest.raises(CannotCheck, match=r"a\.tex, b\.tex"):
        find_paper(tmp_path)
    assert find_paper(tmp_path / "a.tex").name == "a.tex"


def test_a_figure_in_a_subfolder_is_not_a_second_paper(tmp_path: Path) -> None:
    (tmp_path / "figures").mkdir()
    for name in ("main.tex", "figures/plot.tex"):
        (tmp_path / name).write_text(r"\begin{document}\end{document}", encoding="utf-8")
    assert find_paper(tmp_path).name == "main.tex"


class _Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.seen: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.seen.append((tag, dict(attrs)))


def test_report_escapes_everything_from_the_paper_and_the_results(tmp_path: Path) -> None:
    evil = "<img src=x onerror=alert(1)>"
    (tmp_path / "results").mkdir()
    stored = {f"{evil}{m}": {d: m * 7.13 + n * 1.37 for n, d in enumerate("abcd")} for m in range(1, 6)}
    (tmp_path / "results/r.json").write_text(json.dumps(stored), encoding="utf-8")
    rows = "".join(
        f"{k} & " + " & ".join(f"{v:.2f}" for v in r.values()) + "\\\\\n" for k, r in stored.items()
    )
    (tmp_path / "main.tex").write_text(
        rf"\documentclass{{article}}\begin{{document}}\begin{{table}}\caption{{{evil}}}"
        rf"\begin{{tabular}}{{lcccc}} x & a & b & c & d \\ \midrule {rows}\end{{tabular}}\end{{table}}"
        r"\end{document}",
        encoding="utf-8",
    )
    found = check(tmp_path, tmp_path / "results")
    assert any(f.status == "match" for f in found.findings)
    page = render(found)
    tags = _Tags()
    tags.feed(page)
    assert "img" not in {tag for tag, _ in tags.seen}
    assert not any(name.startswith("on") for _, attrs in tags.seen for name in attrs)


def test_published_sample_is_what_the_code_produces(demo: Check) -> None:
    published = (DEMO.parents[1] / "docs/sample-report.html").read_text(encoding="utf-8")
    assert published == render(demo), (
        "run: tabletrace check examples/demo/paper examples/demo/results --report docs/sample-report.html"
    )


def test_demo_page_shows_what_the_check_found(demo: Check) -> None:
    page = _Tags()
    page.feed((DEMO.parents[1] / "docs/index.html").read_text(encoding="utf-8"))
    shown = [a for _, a in page.seen if "data-stored" in a]
    expected = [
        {
            "status": f.status,
            "stored": "" if f.value is None else f"{f.value:.6g}",
            "runs": " ".join(f"{run.value * f.link.scale:.6g}" for run in f.runs) if f.link else "",
            "name": ", ".join(demo.names(f)),
            "why": " ".join(filter(None, [f.sentence, f.reason])),
        }
        for f in demo.findings
        if f.table == 0
    ]
    assert [{key: a[f"data-{key}"] for key in expected[0]} for a in shown] == expected


def test_report_is_one_file_that_asks_for_nothing(demo: Check) -> None:
    page = render(demo)
    assert "default-src 'none'" in page
    assert not re.findall(r"""(?:src|href)=["'](?!#)[^"']*|url\(|@import""", page)


def test_every_marked_number_leads_to_its_evidence(demo: Check) -> None:
    tags = _Tags()
    tags.feed(render(demo))
    ids = [attrs["id"] for _, attrs in tags.seen if "id" in attrs]
    assert len(ids) == len(set(ids))
    buttons = [
        attrs["aria-controls"] for tag, attrs in tags.seen if tag == "button" and "aria-controls" in attrs
    ]
    assert len(set(buttons)) == len(demo.findings)
    assert set(buttons) <= set(ids)
