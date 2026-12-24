"""Decide which rows and columns of a table hold labels, and which hold results."""

from __future__ import annotations

import re

from tabletrace.model import Cell, Table

# What authors write where a result is missing. Such cells say nothing about whether a row is a header.
_PLACEHOLDER = re.compile(r"[-–—/.*†‡ ]+|n\.?/?a\.?|nan|oom|err(?:or)?|fail(?:ed)?|tbd|\?+", re.IGNORECASE)
_STARTS_WITH_DIGIT = re.compile(r"[^\w=]*\d")


def text_of(cell: Cell | None) -> str:
    return cell.text if cell else ""


def find_headers(table: Table, ruled: list[bool]) -> None:
    """Fill in the header rows, header columns and section headings of a freshly read grid.

    `ruled[r]` says whether a full-width line was drawn above row r.
    """
    table.header_rows = _header_rows(table, ruled)
    table.header_cols = _header_cols(table)
    table.sections = _sections(table) or None
    _repeat_group_labels(table)


def panel_starts(table: Table, ruled: list[bool]) -> list[int]:
    """Rows where a stacked table starts again with a header of its own. Always includes row 0."""
    starts = [0]
    seen_values = False
    for r in range(1, table.height - 1):
        if _is_numeric(table, r):
            seen_values = True
        elif seen_values:
            title = _heading(table, r)
            header = r + 1 if title else r
            follows = header + 1
            fenced = ruled[r] and follows < table.height and ruled[follows]
            if (title or fenced) and _names_columns(table, header) and follows < table.height:
                starts.append(r)
                seen_values = False
    return starts


def _names_columns(table: Table, row: int) -> bool:
    """Does the row hold several labels and no values, as a header does?"""
    cells = [c for c in table.grid[row][1:] if c and c.text and not _PLACEHOLDER.fullmatch(c.text)]
    return len({c.text for c in cells}) >= 2 and not any(_is_value(c) for c in cells)


def _header_rows(table: Table, ruled: list[bool]) -> int:
    height = table.height
    first_rule = next((r for r in range(1, height) if ruled[r]), None)
    first_numeric = next((r for r in range(height) if _is_numeric(table, r)), None)
    if first_numeric is None:
        rows = first_rule or 1
    elif first_numeric == 0:  # a header of plain counts, such as "Labels & 100 & 500", needs a line below it
        rows = first_rule if first_rule is not None and first_rule <= 2 else 0
    else:
        rows = min(first_rule, first_numeric) if first_rule else first_numeric
    while 0 < rows < height - 1 and not _is_numeric(table, rows) and not _heading(table, rows):
        rows += 1
    return min(rows, height)


def _header_cols(table: Table) -> int:
    columns = 0
    while columns < table.width - 1:
        cells = [
            table.cell(r, columns)
            for r in range(table.header_rows, table.height)
            if text_of(table.cell(r, columns)) and not _heading(table, r)
        ]
        values = sum(1 for cell in cells if cell and _is_value(cell))
        if columns > 0 and 2 * values >= len(cells):
            break
        columns += 1
    return max(columns, 1)


def _sections(table: Table) -> dict[int, str]:
    """For each row, the full-width heading above it, if there is one."""
    sections: dict[int, str] = {}
    current = ""
    for r in range(table.header_rows, table.height):
        if title := _heading(table, r):
            current = title
        elif current:
            sections[r] = current
    return sections


def _repeat_group_labels(table: Table) -> None:
    """A blank group label means "same as above", so copy the label down."""
    for r in range(table.header_rows + 1, table.height):
        row, above = table.grid[r], table.grid[r - 1]
        if _heading(table, r):
            continue
        for c in range(min(table.header_cols - 1, len(row), len(above))):
            if not text_of(row[c]):
                row[c] = above[c]


def _is_numeric(table: Table, row: int) -> bool:
    """Are at least half of the filled cells after the first column values?"""
    cells = [c for c in table.grid[row][1:] if c and c.text and not _PLACEHOLDER.fullmatch(c.text)]
    return bool(cells) and 2 * sum(1 for c in cells if _is_value(c)) >= len(cells)


def _heading(table: Table, row: int) -> str:
    """The text of a row that holds one label and nothing else, such as a section title."""
    if table.width < 2:
        return ""
    cells = table.grid[row]
    filled = [c for i, c in enumerate(cells) if c and c.text and c not in cells[:i]]
    alone = len(filled) == 1 and not (filled[0].numbers and filled[0].col > 0)
    return filled[0].text if alone else ""


def _is_value(cell: Cell) -> bool:
    """Is the cell a value like '84.3 ms' or '≈3×', rather than a label like 'ResNet 50' or 'k=5'?"""
    letters, digits = sum(ch.isalpha() for ch in cell.text), sum(ch.isdigit() for ch in cell.text)
    return bool(cell.numbers) and _STARTS_WITH_DIGIT.match(cell.text) is not None and letters <= 4 + digits
