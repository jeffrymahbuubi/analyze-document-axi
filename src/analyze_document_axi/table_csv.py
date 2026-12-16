"""A stored table as CSV bytes: one record per stored row, one field per column.

Record n, field m is the cell cited as `r<n>c<m>`. Header rows are records like the others and no
header is added. UTF-8 without a byte order mark, comma, `\\r\\n` after every record (the `csv`
module's defaults), so the same table gives the same bytes. A cell that a spreadsheet could read
as a formula gets an apostrophe before it. Imports `contracts` and the standard library only.
"""

import csv
import io
import re
from collections.abc import Sequence

from analyze_document_axi.contracts import Table

# First characters a spreadsheet reads as the start of a formula, then the full-width forms of
# `=`, `+`, `-` and `@` (U+FF1D, U+FF0B, U+FF0D, U+FF20).
FORMULA_STARTS = frozenset("=+-@\t\r\n\uff1d\uff0b\uff0d\uff20")
# A signed run of digits and separators: negative amounts, lone dashes, phone numbers. It holds no
# letter, bracket, `$`, `!` or `|`, so it cannot call a function or name a cell.
_PLAIN_SIGNED = re.compile(r"[+\-][0-9 .,%+\-]*")


def table_grid(table: Table) -> list[list[str]]:
    """The text at each (row, column): a spanning cell in its first column, `""` where no cell
    stands. Two cells in one slot are joined by one space in stored order; a cell outside
    `rows x cols` raises `ValueError`."""
    rows, cols = table["rows"], table["cols"]
    grid: list[list[str]] = [[""] * cols for _ in range(rows)]
    for cell in table["cells"]:
        row, col = cell["row"], cell["col"]
        if not (0 <= row < rows and 0 <= col < cols):
            raise ValueError(f"cell r{row + 1}c{col + 1} lies outside the {rows}x{cols} grid")
        grid[row][col] = f"{grid[row][col]} {cell['text']}" if grid[row][col] else cell["text"]
    return grid


def is_formula_like(text: str) -> bool:
    """True when a spreadsheet could read `text` as a formula (rule C4)."""
    if not text or text[0] not in FORMULA_STARTS:
        return False
    return _PLAIN_SIGNED.fullmatch(text) is None


def grid_csv(grid: Sequence[Sequence[str]], *, guard: bool = True) -> tuple[bytes, int]:
    """The CSV file of `grid` and the number of cells given an apostrophe (0 without `guard`)."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    guarded = 0
    for row in grid:
        fields: list[str] = []
        for text in row:
            if guard and is_formula_like(text):
                text = "'" + text
                guarded += 1
            fields.append(text)
        writer.writerow(fields)
    return buffer.getvalue().encode("utf-8"), guarded


def csv_bytes(table: Table, *, guard: bool = True) -> tuple[bytes, int]:
    """The CSV file of `table` and the number of cells given an apostrophe (0 without `guard`)."""
    return grid_csv(table_grid(table), guard=guard)
