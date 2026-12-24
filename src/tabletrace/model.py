"""The shared vocabulary: where something is in the source, and what a table looks like."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from tabletrace.extract.numbers import PrintedNumber


@dataclass(frozen=True, slots=True)
class Span:
    """A stretch of characters in one source file. Never adjusted, so it can be highlighted later."""

    file: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Cell:
    """One table cell. A merged cell fills several grid places with this same object."""

    row: int
    col: int
    text: str
    span: Span
    numbers: tuple[PrintedNumber, ...] = ()
    bold: bool = False
    row_span: int = 1
    col_span: int = 1


@dataclass(slots=True)
class Table:
    """A table as a grid, with the leading rows and columns that hold labels marked as headers."""

    name: str
    caption: str
    span: Span
    grid: list[list[Cell | None]]
    header_rows: int = 1
    header_cols: int = 1
    sections: dict[int, str] | None = None  # row index -> text of the full-width heading above it

    @property
    def height(self) -> int:
        return len(self.grid)

    @property
    def width(self) -> int:
        return max((len(row) for row in self.grid), default=0)

    def cell(self, row: int, col: int) -> Cell | None:
        return self.grid[row][col] if col < len(self.grid[row]) else None

    def row_label(self, row: int) -> tuple[str, ...]:
        """The words that name a row, outermost first."""
        section = (self.sections or {}).get(row)
        cells = [self.cell(row, col) for col in range(self.header_cols)]
        return tuple(filter(None, [section, *_texts(cells)]))

    def col_label(self, col: int) -> tuple[str, ...]:
        """The words that name a column, outermost first."""
        return tuple(_texts([self.cell(row, col) for row in range(self.header_rows)]))

    def body(self) -> Iterator[Cell]:
        """Cells that can hold results: everything outside the header rows and columns."""
        for row in range(self.header_rows, self.height):
            for col in range(self.header_cols, self.width):
                cell = self.cell(row, col)
                if cell and (cell.row, cell.col) == (row, col):
                    yield cell


def _texts(cells: list[Cell | None]) -> list[str]:
    texts: list[str] = []
    for i, cell in enumerate(cells):
        if cell and cell.text and cell not in cells[:i]:
            texts.append(cell.text)
    return texts
