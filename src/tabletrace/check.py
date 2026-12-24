"""Check one paper against one folder of results: read both, link the tables, and say what was found."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from tabletrace.extract.numbers import PrintedNumber
from tabletrace.ingest.latex import read_paper
from tabletrace.ingest.results import Leaf, Results, read_results
from tabletrace.link.addresses import SYSTEMS, Index
from tabletrace.link.align import ENOUGH_TO_ACCUSE, Link, link_table, numbers_in
from tabletrace.link.confidence import verdict
from tabletrace.model import Table

Status = Literal["match", "wrong", "rounding", "unsure", "not found"]

LABELS: dict[Status, str] = {  # in the order they matter to the author
    "wrong": "Don't match",
    "rounding": "Rounding",
    "unsure": "Unsure",
    "not found": "Not found",
    "match": "Match",
}

MAX_RUNS = 60  # more runs than this are not drawn one by one

_SUMMARY = {
    "mean": "mean", "median": "median", "max": "highest", "min": "lowest", "last": "last",
    "std": "standard deviation", "std0": "standard deviation, divided by n", "sem": "standard error",
}  # fmt: skip


class CannotCheck(Exception):
    """The paper or the results can't be used. The message is for the person running the check."""


@dataclass(frozen=True, slots=True)
class Finding:
    """One printed number and what the results say about it."""

    table: int  # position in Check.tables
    row: int
    col: int
    part: str
    printed: PrintedNumber
    status: Status
    file: str
    line: int
    link: Link | None = None
    runs: tuple[Leaf, ...] = ()  # the stored numbers behind an average, when each one is known

    @property
    def value(self) -> float | None:
        """The stored value in the unit the paper uses."""
        return self.link.leaf.value * self.link.scale if self.link else None

    @property
    def stored(self) -> str | None:
        """The stored value, rounded the way the paper rounds."""
        return None if self.value is None else self._as_printed(self.value)

    @property
    def source(self) -> str:
        """What kind of number was stored: "mean of 5 values", or nothing for a plain one."""
        leaf = self.link.leaf if self.link else None
        if not leaf or not leaf.how:
            return ""
        return (
            f"{leaf.rows:,} rows" if leaf.how == "count" else f"{_SUMMARY[leaf.how]} of {leaf.rows:,} values"
        )

    @property
    def sentence(self) -> str:
        printed, about = self.printed.text.strip(), f" ({self.source})" if self.source else ""
        if self.value is None:
            return (
                "No stored number explains this one. It may come from another paper, or its file is missing."
            )
        exact = f"{self.value:.7g}{about}"
        if self.status == "match":
            return f"The results give {exact}."
        if self.status == "wrong":
            return f"The paper prints {printed}. The results give {self.stored}{about}."
        if self.status == "rounding":
            return f"The results give {exact}, which rounds to {self.stored}. The paper prints {printed}."
        if self.link and self.link.agrees:
            return f"The results hold {exact}, but too little around it confirms that this is the source."
        return f"The likely source holds {exact}, but too little around it confirms that."

    @property
    def reason(self) -> str:
        """A likely cause of a wrong average: one of its runs was printed instead."""
        if self.status != "wrong" or not self.runs or not self.link:
            return ""
        values = [run.value for run in self.runs]
        same = [v for v in values if self.printed.accepts(v, self.link.scale)]
        if not same:
            return ""
        which = "the highest" if max(values) in same else "the lowest" if min(values) in same else "a"
        return f"{self.printed.text.strip()} is {which} single run."

    def _as_printed(self, value: float) -> str:
        return f"{round(value, self.printed.decimals):,.{max(self.printed.decimals, 0)}f}"


@dataclass(slots=True)
class Check:
    paper: str
    results: str
    tables: list[Table]
    findings: list[Finding]
    files: int  # result files that were read
    skipped: dict[str, str] = field(default_factory=dict)  # result file -> why

    @property
    def counts(self) -> Counter[Status]:
        return Counter(finding.status for finding in self.findings)

    def names(self, finding: Finding) -> tuple[str, str]:
        """The labels of a finding's row and column."""
        table = self.tables[finding.table]
        return " ".join(table.row_label(finding.row)), " ".join(table.col_label(finding.col))


def check(paper: Path, results: Path) -> Check:
    main = find_paper(paper)
    if not results.is_dir():
        raise CannotCheck(f"{results} is not a folder. Give the folder that holds the result files.")
    tables = [table for table in read_paper(main) if numbers_in(table)]
    if not tables:
        raise CannotCheck(f"{main} has no tables with numbers.")
    stored = read_results(results)
    if not stored.leaves:
        why = "".join(f"\n  {name}: {reason}" for name, reason in list(stored.skipped.items())[:5])
        raise CannotCheck(f"{results} has no numbers in JSON, JSONL, CSV or TSV files.{why}")
    indexes = [Index(stored.leaves, system) for system in SYSTEMS]
    members = _Members(stored)
    text = {
        file: (main.resolve().parent / file).read_text("utf-8", errors="replace")
        for file in {cell.span.file for table in tables for cell in table.body()}
    }
    findings: list[Finding] = []
    for number, table in enumerate(tables):
        links = {(x.row, (x.col, x.part)): x for x in link_table(table, indexes)}
        for (row, (col, part)), printed in numbers_in(table).items():
            link = links.get((row, (col, part)))
            cell = table.cell(row, col)
            assert cell  # numbers_in only returns numbers of existing cells
            findings.append(
                Finding(
                    number,
                    row,
                    col,
                    part,
                    printed,
                    _status(link),
                    cell.span.file,
                    text[cell.span.file].count("\n", 0, cell.span.start) + 1,
                    link,
                    members.of(link.leaf) if link else (),
                )
            )
    return Check(main.name, results.name, tables, findings, len(members.files), stored.skipped)


def find_paper(path: Path) -> Path:
    """The main file of a paper, given that file or the folder it is in."""
    if path.is_file():
        return path
    if not path.is_dir():
        raise CannotCheck(f"{path} does not exist.")
    found = [
        file
        for file in sorted(path.rglob("*.tex"))
        if not any(part.startswith(".") for part in file.relative_to(path).parts) and _is_main(file)
    ]
    if not found:
        raise CannotCheck(rf"{path} holds no paper: no .tex file with \begin{{document}}.")
    top = min(len(file.parts) for file in found)  # figures in subfolders are often documents too
    found = [file for file in found if len(file.parts) == top]
    if len(found) > 1:
        names = ", ".join(file.relative_to(path).as_posix() for file in found[:10])
        raise CannotCheck(f"{path} holds more than one paper. Give one of these files: {names}")
    return found[0]


def _is_main(file: Path) -> bool:
    try:
        return r"\begin{document}" in file.read_text("utf-8", errors="replace")
    except OSError:
        return False


def _status(link: Link | None) -> Status:
    if link is None:
        return "not found"
    said = verdict(link)
    if said == "supported":
        return "match"
    if said == "contradicted":
        return "wrong"
    # A remark about rounding is an accusation too, so it needs the same evidence.
    return "rounding" if said == "rounding" and link.others >= ENOUGH_TO_ACCUSE else "unsure"


class _Members:
    """Finds the single runs behind an average."""

    def __init__(self, results: Results) -> None:
        self.files: dict[str, list[Leaf]] = defaultdict(list)
        for leaf in results.leaves:
            self.files[leaf.file].append(leaf)
        self.known: dict[tuple[str, str], list[Leaf]] = {}  # an average's file and pointer -> what they cover

    def of(self, average: Leaf) -> tuple[Leaf, ...]:
        if not average.how or average.rows > MAX_RUNS:
            return ()
        found = [
            leaf
            for leaf in self._covered(average.file, average.pointer)
            if {*average.place} <= {*leaf.place} or {*average.place} <= {*leaf.settings}
        ]
        return tuple(found) if len(found) == average.rows else ()  # otherwise some of them are not its runs

    def _covered(self, file: str, pointer: str) -> list[Leaf]:
        """Stored numbers whose address fits a pattern such as runs/*/acc."""
        if (file, pointer) not in self.known:
            self.known[file, pointer] = [
                leaf
                for name, leaves in self.files.items()
                if _fits(name, file)
                for leaf in leaves
                if not leaf.how and _fits(leaf.pointer, pointer)
            ]
        return self.known[file, pointer]


def _fits(path: str, pattern: str) -> bool:
    here, wanted = path.split("/"), pattern.split("/")
    return len(here) == len(wanted) and all(w in ("*", h) for h, w in zip(here, wanted, strict=True))


def problems(findings: Sequence[Finding]) -> list[Finding]:
    """What the author should look at, worst first."""
    return [f for status in ("wrong", "rounding") for f in findings if f.status == status]
