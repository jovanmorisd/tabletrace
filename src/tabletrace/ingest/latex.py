"""Read the tables in a LaTeX paper as grids, without running LaTeX.

Each table body is walked character by character, and every cell remembers where it sits in its source
file so it can be highlighted later. Positions count characters of the text as Python reads it, with
line endings normalised.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

from tabletrace.extract.numbers import read_numbers
from tabletrace.ingest.headers import find_headers, panel_starts, text_of
from tabletrace.ingest.tex import (
    MAX_SOURCE,
    ROW_END,
    TABULAR_ARGS,
    Macro,
    Source,
    arguments,
    closing,
    definitions,
    expand,
    hide_comments,
    plain_text,
    splice,
)
from tabletrace.model import Cell, Span, Table

MAX_WIDTH = 200

_FLOATS = {
    "table", "table*", "wraptable", "sidewaystable", "sidewaystable*", "figure", "figure*", "margintable",
}  # fmt: skip
_ENVIRONMENT = re.compile(r"\\(begin|end)\s*\{([A-Za-z]+\*?)\}")
_FULL_RULE = (
    r"toprule|midrule|bottomrule|hline|firsthline|lasthline|hdashline|Xhline|specialrule|heavyrule|tophline"
)
_RULES_WITHOUT_ARGUMENTS = ("toprule", "midrule", "bottomrule", "hline")
_ROW_START = re.compile(
    rf"\s*\\(?:(?P<full>{_FULL_RULE})|cmidrule|cline|cdashline|addlinespace|morecmidrules|rowcolor|noalign|"
    r"arrayrulecolor|rowfont|endhead|endfoot|endlastfoot|endfirsthead|centering|small|footnotesize|scriptsize|"
    r"tiny|normalsize|rowstyle|SetRow|SetHline|hhline)(?![A-Za-z])"
)
_BOLD = re.compile(r"\\(?:textbf|mathbf|bm|boldsymbol|bfseries|bf|pmb)(?![A-Za-z])")


def read_paper(main: Path, root: Path | None = None) -> list[Table]:
    """Tables in a paper, following included files. Files outside `root` are never opened."""
    root = (root or main.parent).resolve()
    source = Source()
    splice(main.resolve(), main.resolve().parent, root, source, ())
    return _tables(source.finish())


def read_tables(text: str, file: str = "main.tex") -> list[Table]:
    """Tables in one piece of LaTeX."""
    source = Source()
    source.add(hide_comments(text[:MAX_SOURCE]), file, 0)
    return _tables(source.finish())


@dataclass(slots=True)
class _Environment:
    name: str
    start: int
    body: int
    end: int  # where \end begins
    parent: _Environment | None


def _environments(text: str) -> list[_Environment]:
    found: list[_Environment] = []
    stack: list[_Environment] = []
    for match in _ENVIRONMENT.finditer(text):
        name = match[2]
        if match[1] == "begin":
            stack.append(_Environment(name, match.start(), match.end(), -1, stack[-1] if stack else None))
        elif any(e.name == name for e in stack):
            while stack:
                closed = stack.pop()
                if closed.name == name:
                    closed.end = match.start()
                    found.append(closed)
                    break
    return sorted(found, key=lambda e: e.start)


def _ancestors(env: _Environment) -> Iterator[_Environment]:
    while env.parent:
        env = env.parent
        yield env


def _tables(source: Source) -> list[Table]:
    text = source.text
    macros = definitions(text)
    environments = _environments(text)
    grids = [
        e for e in environments
        if e.name in TABULAR_ARGS and not any(a.name in TABULAR_ARGS and a.end >= 0 for a in _ancestors(e))
    ]  # fmt: skip
    groups: dict[int, list[Table]] = {}  # tables that share one float share its caption and label
    for number, env in enumerate(grids, 1):
        parsed = arguments(text, env.body, TABULAR_ARGS[env.name])
        if parsed is None or parsed[1] > env.end:
            continue
        holder = next((a for a in _ancestors(env) if a.name in _FLOATS and a.end >= 0), env)
        caption, label = _caption_and_label(text, holder, macros)
        span = source.span(env.start, env.end)
        for table in _read_panels(source, parsed[1], env.end, macros):
            table.name, table.caption, table.span = label or f"{span.file}#{number}", caption, span
            groups.setdefault(holder.start, []).append(table)
    for group in groups.values():
        for i, table in enumerate(group, 1):
            table.name += f"#{i}" if len(group) > 1 else ""
    return [table for group in groups.values() for table in group]


def _caption_and_label(text: str, holder: _Environment, macros: dict[str, Macro]) -> tuple[str, str]:
    inside = text[holder.start : holder.end]
    caption = ""
    if match := re.search(r"\\caption(of)?\*?(?![A-Za-z])", inside):
        parsed = arguments(inside, match.end(), "mom" if match[1] else "om")
        if parsed and (last := parsed[0][-1]):
            caption = plain_text(expand(inside[last[0] : last[1]], macros))
    label = re.search(r"\\label\s*\{([^{}]+)\}", inside)
    return caption, label[1].strip() if label else ""


def _read_panels(source: Source, start: int, end: int, macros: dict[str, Macro]) -> list[Table]:
    """The tables in one tabular. Usually one, but panels with their own headers are stacked in it."""
    grid, ruled = _read_grid(source, start, end, macros)
    whole = Table(name="", caption="", span=Span("", 0, 0), grid=grid)
    tables: list[Table] = []
    starts = panel_starts(whole, ruled)
    for first, last in pairwise([*starts, whole.height]):
        rows = [[c and replace(c, row=max(c.row - first, 0)) for c in row] for row in grid[first:last]]
        table = Table(name="", caption="", span=Span("", 0, 0), grid=rows)
        find_headers(table, ruled[first:last])
        tables.append(table)
    return tables


def _read_grid(
    source: Source, start: int, end: int, macros: dict[str, Macro]
) -> tuple[list[list[Cell | None]], list[bool]]:
    """Every cell in order, and for each row whether a full-width line was drawn above it."""
    text = _hide_repeated_headers(source.text[start:end])
    grid: list[list[Cell | None]] = []
    ruled: list[bool] = []
    open_spans: dict[int, tuple[int, Cell]] = {}  # column -> rows still covered by a \multirow, and its cell
    rule = False
    for raw_cells in _split_rows(text):
        first_start, first_end = raw_cells[0]
        first_start, has_rule = _skip_rules(text, first_start, first_end)
        rule = rule or has_rule
        raw_cells[0] = (first_start, first_end)
        if len(raw_cells) == 1 and not text[first_start:first_end].strip():
            continue
        r = len(grid)
        row: list[Cell | None] = []
        for a, b in raw_cells:
            c = len(row)
            if c >= MAX_WIDTH:
                break
            cell, up = _read_cell(source, text, start, a, b, r, c, macros)
            if not cell.text and c in open_spans and open_spans[c][0] > 0:
                cell = open_spans[c][1]
                open_spans[c] = (open_spans[c][0] - 1, cell)
            elif cell.row_span > 1:
                if up:
                    for above in range(max(0, r - cell.row_span + 1), r):
                        if c < len(grid[above]) and not (grid[above][c] and text_of(grid[above][c])):
                            grid[above][c] = cell
                else:
                    open_spans[c] = (cell.row_span - 1, cell)
            else:
                open_spans.pop(c, None)
            row += [cell] * min(cell.col_span, MAX_WIDTH - c)
        grid.append(row)
        ruled.append(rule)
        rule = False
    return grid, ruled


def _hide_repeated_headers(body: str) -> str:
    """A longtable repeats its header for later pages. Keep the first copy only."""

    def blank(match: re.Match[str]) -> str:
        return " " * len(match[0])

    if r"\endfirsthead" in body:
        body = re.sub(r"\\endfirsthead.*?\\endhead", blank, body, count=1, flags=re.DOTALL)
    body = re.sub(
        r"\\endhead.*?\\end(?:last)?foot(?![A-Za-z])(?:.*\\endlastfoot)?", blank, body, flags=re.DOTALL
    )
    for match in re.finditer(r"\\(caption|label)\*?(?![A-Za-z])", body):
        parsed = arguments(body, match.end(), "om")
        if parsed:
            stop = parsed[1]
            tail = ROW_END.match(body, stop) if match[1] == "caption" else None
            stop = tail.end() if tail else stop
            body = body[: match.start()] + " " * (stop - match.start()) + body[stop:]
    return body


def _split_rows(text: str) -> Iterator[list[tuple[int, int]]]:
    """Cell ranges for each row. Separators inside braces or nested environments do not count."""
    cells: list[tuple[int, int]] = []
    start, i, depth, nested = 0, 0, 0, 0
    while i < len(text):
        char = text[i]
        if char == "\\":
            if (env := _ENVIRONMENT.match(text, i)) is not None:
                nested = max(0, nested + (1 if env[1] == "begin" else -1))
                i = env.end()
            elif depth == 0 and nested == 0 and (end := ROW_END.match(text, i)) is not None:
                cells.append((start, i))
                yield cells
                cells, start, i = [], end.end(), end.end()
            else:
                i += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char == "&" and depth == 0 and nested == 0:
            cells.append((start, i))
            start = i + 1
        i += 1
    if text[start:].strip() or cells:
        cells.append((start, len(text)))
        yield cells


def _skip_rules(text: str, start: int, end: int) -> tuple[int, bool]:
    """Move past the lines and spacing commands that open a row, noting any full-width line."""
    full = False
    while match := _ROW_START.match(text, start, end):
        full = full or match["full"] is not None
        start = match.end()
        while start < end:  # arguments such as (lr){2-3}, [2pt] or {gray!20}
            i = start
            while i < end and text[i] == " ":
                i += 1
            pair = {"{": "{}", "[": "[]", "(": "()"}.get(text[i : i + 1])
            stop = closing(text, i, pair) if pair else None
            belongs_to_cell = pair == "{}" and match["full"] in _RULES_WITHOUT_ARGUMENTS
            if stop is None or stop > end or belongs_to_cell:
                break
            start = stop
    return start, full


def _read_cell(
    source: Source,
    text: str,
    offset: int,
    start: int,
    end: int,
    row: int,
    col: int,
    macros: dict[str, Macro],
) -> tuple[Cell, bool]:
    raw = text[start:end]
    start += len(raw) - len(raw.lstrip())
    end -= len(raw) - len(raw.rstrip())
    content = expand(text[start : max(start, end)], macros)
    col_span, row_span, upward = 1, 1, False
    if (match := re.search(r"\\multicolumn(?![A-Za-z])", content)) and (
        parsed := arguments(content, match.end(), "mmm")
    ):
        count, _, inner = (content[r[0] : r[1]] if r else "" for r in parsed[0])
        col_span = min(max(int(count) if count.strip().isdigit() else 1, 1), MAX_WIDTH)
        content = content[: match.start()] + inner + content[parsed[1] :]
    if (match := re.search(r"\\multirow(?:cell)?(?![A-Za-z])", content)) and (
        parsed := arguments(content, match.end(), "omomom")
    ):
        count = content[slice(*(parsed[0][1] or (0, 0)))].strip()
        inner = content[slice(*(parsed[0][5] or (0, 0)))]
        rows = int(count) if re.fullmatch(r"-?\d{1,4}", count) else 1
        row_span, upward = max(abs(rows), 1), rows < 0
        content = content[: match.start()] + inner + content[parsed[1] :]
    words = plain_text(content)
    cell = Cell(
        row=row,
        col=col,
        text=words,
        span=source.span(offset + start, offset + max(start, end)),
        numbers=tuple(read_numbers(words)),
        bold=bool(_BOLD.search(content)),
        row_span=row_span,
        col_span=col_span,
    )
    return cell, upward
