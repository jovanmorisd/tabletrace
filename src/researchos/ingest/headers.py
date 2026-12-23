"""Decide which rows and columns of a table hold labels, and which hold results."""

from __future__ import annotations

import re

from researchos.model import Cell, Table

# What authors write where a result is missing. Such cells say nothing about whether a row is a header.
_PLACEHOLDER = re.compile(r"[-–—/.*†‡ ]+|n\.?/?a\.?|nan|oom|err(?:or)?|fail(?:ed)?|tbd|\?+", re.IGNORECASE)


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
        values = sum(1 for cell in cells if cell and cell.numbers and not _is_wordy(cell))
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
    return bool(cells) and 2 * sum(1 for c in cells if c.numbers and not _is_wordy(c)) >= len(cells)


def _heading(table: Table, row: int) -> str:
    """The text of a row that holds one label and nothing else, such as a section title."""
    if table.width < 2:
        return ""
    cells = table.grid[row]
    filled = [c for i, c in enumerate(cells) if c and c.text and c not in cells[:i]]
    alone = len(filled) == 1 and not (filled[0].numbers and filled[0].col > 0)
    return filled[0].text if alone else ""


def _is_wordy(cell: Cell) -> bool:
    """Is the cell mostly words, like 'ResNet 50', rather than a value like '84.3 ms'?"""
    return sum(ch.isalpha() for ch in cell.text) > 4 + sum(ch.isdigit() for ch in cell.text)
