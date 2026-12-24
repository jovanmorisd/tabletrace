"""Print a paper's tables as the reader sees them, to check the reader and to write labels.

uv run python -m bench.show <paper.tex> [project folder] [--rows N] [--only NAME]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tabletrace.ingest.latex import read_paper
from tabletrace.model import Table


def render(table: Table, rows: int) -> str:
    lines = [
        f"[{table.name}] {table.height}x{table.width}, headers {table.header_rows}x{table.header_cols}, "
        f"{table.span.file} | {table.caption[:110]}"
    ]
    sections = table.sections or {}
    for r in range(min(table.height, rows)):
        cells = [table.cell(r, c) for c in range(table.width)]
        shown = [f"{c.text[:26]}{'*' if c.bold else ''}" if c else "" for c in cells]
        mark = "H" if r < table.header_rows else ("  " + sections[r][:12] + ">" if r in sections else " ")
        lines.append(f"  {r:2d}{mark} " + " | ".join(shown))
    if table.height > rows:
        lines.append(f"  … {table.height - rows} more rows")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("paper", type=Path)
    parser.add_argument("root", type=Path, nargs="?")
    parser.add_argument("--rows", type=int, default=8)
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    for table in read_paper(args.paper, args.root):
        if args.only in table.name:
            print(render(table, args.rows))


if __name__ == "__main__":
    main()
