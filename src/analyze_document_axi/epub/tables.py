"""Tables from `table` markup (design D11): the grid, header rows, column names and the block text.

`TableBuilder` is fed by the content walker (rows, cells, text) and returns a `Built` result: a
`Table` record and its text, or, for a table under 2x2 (or an absurdly large one), one line of
text per row.
"""

from dataclasses import dataclass, field

from analyze_document_axi.contracts import Table, TableCell
from analyze_document_axi.epub.text import squash

MAX_SPAN = 64  # a larger colspan or rowspan is read as this
MAX_CELLS = 50_000  # more cells than this are stored as text rows
MAX_SLOTS = 200_000  # rows x columns above this are stored as text rows


@dataclass
class _Cell:
    header: bool
    colspan: int
    rowspan: int
    parts: list[str] = field(default_factory=list[str])


@dataclass
class _Row:
    cfi: str
    head: bool
    cells: list[_Cell] = field(default_factory=list[_Cell])


@dataclass
class Built:
    table: Table | None  # None: store `rows` as text blocks
    text: str  # the text of the table block
    rows: list[tuple[str, str]]  # (CFI of the row, text of the row) for the text-block fallback


def _span(value: str | None) -> int:
    try:
        return min(max(int(value or "1"), 1), MAX_SPAN)
    except ValueError:
        return 1


class TableBuilder:
    def __init__(self, cfi: str, label: str | None) -> None:
        self.cfi = cfi
        self.label = label
        self.captions: list[int] = []  # indices of the caption blocks inside the table
        self._rows: list[_Row] = []
        self._cell: _Cell | None = None
        self._head = False

    @property
    def in_cell(self) -> bool:
        return self._cell is not None

    def set_head(self, on: bool) -> None:
        self._head = on

    def start_row(self, cfi: str) -> None:
        self._cell = None
        self._rows.append(_Row(cfi, self._head))

    def start_cell(self, *, header: bool, colspan: str | None, rowspan: str | None) -> None:
        if not self._rows:
            self.start_row(self.cfi)
        self._cell = _Cell(header, _span(colspan), _span(rowspan))
        self._rows[-1].cells.append(self._cell)

    def end_cell(self) -> None:
        self._cell = None

    def add(self, text: str) -> None:
        if self._cell is not None:
            self._cell.parts.append(text)

    def build(self) -> Built:
        rows = [row for row in self._rows if row.cells]
        lines = [(row.cfi, " ".join(t for t in (_text(c) for c in row.cells) if t)) for row in rows]
        lines = [(cfi, text) for cfi, text in lines if text]
        if sum(len(row.cells) for row in rows) > MAX_CELLS:
            return Built(None, "", lines)
        placed, cols = _place(rows)
        if len(rows) < 2 or cols < 2 or len(rows) * cols > MAX_SLOTS:
            return Built(None, "", lines)
        header = _header_rows(rows)
        cells: list[TableCell] = []
        slots: list[list[str]] = [[""] * cols for _ in rows]
        names: list[list[str]] = [[] for _ in range(cols)]
        for (r, c, span), cell in placed:
            text = _text(cell)
            slots[r][c] = text
            cells.append({"row": r, "col": c, "span": span, "bbox": [], "text": text})
            if r < header and text:
                for column in range(c, c + span):
                    names[column].append(text)
        table: Table = {
            "rows": len(rows),
            "cols": cols,
            "header_rows": header,
            "columns": [" ".join(parts) for parts in names],
            "col_x": [],
            "cells": cells,
            "source": "markup",
        }
        return Built(table, "\n".join("\t".join(row) for row in slots), lines)


def _text(cell: _Cell) -> str:
    return squash("".join(cell.parts))


def _place(rows: list[_Row]) -> tuple[list[tuple[tuple[int, int, int], _Cell]], int]:
    """Grid position (row, col, span) of every cell, and the number of columns. A cell with a
    rowspan blocks its columns in the rows below; it is stored in its first row only."""
    placed: list[tuple[tuple[int, int, int], _Cell]] = []
    blocked: dict[int, int] = {}  # column -> rows still taken by a cell above
    cols = 0
    for r, row in enumerate(rows):
        below = {c: n - 1 for c, n in blocked.items() if n > 1}
        col = 0
        for cell in row.cells:
            while col in blocked:
                col += 1
            placed.append(((r, col, cell.colspan), cell))
            if cell.rowspan > 1:
                for c in range(col, col + cell.colspan):
                    below[c] = max(below.get(c, 0), cell.rowspan - 1)
            col += cell.colspan
            cols = max(cols, col)
        blocked = below
    return placed, cols


def _header_rows(rows: list[_Row]) -> int:
    """The `thead` rows; else the leading rows made of `th` cells only (never all rows)."""
    heads = sum(1 for row in rows if row.head)
    if heads:
        return heads
    count = 0
    for row in rows:
        if not all(cell.header for cell in row.cells):
            break
        count += 1
    return 0 if count == len(rows) else count
