"""Emit a table found by one of the rules (design T12 of add-table-blocks).

`Found` is a detected table: its fragments, its `Table` record and the text of its marker line.
`emit` builds it from rows and column ranges, `marker` builds the marker line that replaces the
fragments on the page. Pure: no PDF library, no model.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from analyze_document_axi.contracts import Table, TableCell
from analyze_document_axi.pdf.reader import RawLine
from analyze_document_axi.pdf.table_rows import Piece, Row, cell_text


@dataclass
class Found:
    pieces: list[Piece]
    table: Table
    text: str
    rows_with_text: int = 0  # ruled grid: rows that hold text
    differing: bool = False  # ruled grid: some row whose cells hold different numbers of lines


def emit(rows: Sequence[Row], cols: Sequence[Sequence[float]], header: int) -> Found:
    pieces = sorted((p for r in rows for p in r.pieces), key=lambda p: p.index)
    names = [
        " ".join(
            cell_text(cell)
            for row in rows[:header]
            for first, cell in sorted(row.cells.items())
            if first <= c <= cell.last
        )
        for c in range(len(cols))
    ]
    cells: list[TableCell] = []
    lines: list[str] = []
    for number, row in enumerate(rows):
        texts = [""] * len(cols)
        for first, cell in sorted(row.cells.items()):
            texts[first] = cell_text(cell)
            cells.append(
                {
                    "row": number,
                    "col": first,
                    "span": cell.last - first + 1,
                    "bbox": box(cell.pieces),
                    "text": texts[first],
                }
            )
        lines.append("\t".join(texts))
    table: Table = {
        "rows": len(rows),
        "cols": len(cols),
        "header_rows": header,
        "columns": names,
        "col_x": [[round(c[0], 1), round(c[1], 1)] for c in cols],
        "cells": cells,
        "source": "geometry",
    }
    return Found(pieces, table, "\n".join(lines))


def box(pieces: Sequence[Piece]) -> list[float]:
    return [
        round(min(p.x0 for p in pieces), 1),
        round(min(p.y0 for p in pieces), 1),
        round(max(p.x1 for p in pieces), 1),
        round(max(p.y1 for p in pieces), 1),
    ]


def marker(found: Found, group: int) -> RawLine:
    main = max(found.pieces, key=lambda p: sum(1 for ch in p.line.text if not ch.isspace()))
    x0, y0, x1, y1 = box(found.pieces)
    return RawLine(
        text=found.text,
        bbox=(x0, y0, x1, y1),
        font=main.line.font,
        size=main.line.size,
        bold=main.line.bold,
        mono=False,
        group=group,
        rebuilt=False,
    )
