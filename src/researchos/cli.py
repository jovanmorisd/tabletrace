"""The command: `researchos check PAPER RESULTS`."""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Sequence
from pathlib import Path

from researchos.check import LABELS, CannotCheck, Check, check, problems
from researchos.report import render


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="researchos",
        description="Checks the numbers in a LaTeX paper against the experiment results behind them.",
    )
    command = parser.add_subparsers(required=True).add_parser(
        "check",
        help="check the tables of one paper",
        description="Exit code 0: nothing contradicts the results. 1: a number doesn't match. 2: no check.",
    )
    command.add_argument("paper", type=Path, help="the .tex file, or the folder it is in")
    command.add_argument("results", type=Path, help="the folder with JSON, JSONL, CSV or TSV results")
    command.add_argument(
        "--report",
        type=Path,
        default=Path("researchos-report.html"),
        help="where to write the report (default: %(default)s)",
    )
    args = parser.parse_args(arguments)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")  # some Windows consoles can't show every character
    try:
        found = check(args.paper, args.results)
        args.report.write_text(render(found), encoding="utf-8", newline="\n")
    except (CannotCheck, OSError) as error:
        print(f"researchos: {error}", file=sys.stderr)
        return 2
    print(summary(found))
    print(f"\nReport: {args.report}")
    return 1 if found.counts["wrong"] else 0


def summary(found: Check) -> str:
    lines = []
    for finding in problems(found.findings):
        place = ", ".join(filter(None, found.names(finding)))
        lines.append(f"{finding.file}:{finding.line}  {place}")
        lines.append(f"    {finding.sentence} {finding.reason}".rstrip())
    if lines:
        lines.append("")
    counts = found.counts
    parts = [f"{counts[status]} {label.lower()}" for status, label in LABELS.items() if counts[status]]
    lines.append(f"{len(found.findings)} numbers in {len(found.tables)} tables: {', '.join(parts)}")
    if found.skipped:
        lines.append(f"{len(found.skipped)} result files could not be used. The report lists them.")
    # Names come from other people's files, so nothing in them may steer the terminal.
    return "\n".join("".join(ch for ch in line if ch.isprintable()) for line in lines)
